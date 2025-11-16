import json
import subprocess
import os
import sys
import pm4py
import logging
import pandas as pd  # Ensure pandas is imported for CSV handling
import random  # For simulating random LLM responses
sys.path.append(os.path.join(os.path.dirname(__file__), 'clustering'))  # Ensure 'clustering' is in the path

def map_to_subcluster(event):
    """
    Replace the hardcoded mapping with dynamic querying via LLM.
    """
    return query_ollama(event)

## This mapping is used for fallback_category(). If missing, we fall back to 'Other'.
CATEGORY_MAPPING_PATH = "data/mappings/category_mapping.json"

def load_category_mapping():
    """Loads category mappings from a JSON configuration file."""
    if not os.path.exists(CATEGORY_MAPPING_PATH):
        print(f"⚠️ Warning: Category mapping file '{CATEGORY_MAPPING_PATH}' (expected to support fallback keyword matching) not found. Continuing without fallback keywords.")
        return {}

    try:
        with open(CATEGORY_MAPPING_PATH, "r") as f:
            data = json.load(f)
            return data if isinstance(data, dict) else {}
    except json.JSONDecodeError:
        print(f"❌ Error: Failed to parse '{CATEGORY_MAPPING_PATH}'.")
        return {}

CATEGORY_MAPPING = load_category_mapping()

# Load existing cluster map
MAP_PATH = os.path.join(os.path.dirname(__file__), "uploads", "event_cluster_map.json")

def load_cluster_map():
    """Loads the event cluster map from a JSON file."""
    if not os.path.exists(MAP_PATH):
        print(f"⚠️ Warning: Cluster map file '{MAP_PATH}' not found. Creating a new one.")
        return {}

    try:
        with open(MAP_PATH, "r") as f:
            data = json.load(f)
            return data if isinstance(data, dict) else {}
    except json.JSONDecodeError:
        print(f"❌ Error: Failed to parse '{MAP_PATH}'. Resetting.")
        return {}

def save_cluster_map(cluster_map):
    """Saves the updated cluster map to a JSON file."""
    try:
        with open(MAP_PATH, "w") as f:
            json.dump(cluster_map, f, indent=4)
        print(f"✅ Cluster map successfully updated in '{MAP_PATH}'")
    except Exception as e:
        print(f"❌ Error: Failed to save cluster map: {e}")

def check_ollama():
    """Check if Ollama is installed and running."""
    try:
        subprocess.run(["ollama", "list"], capture_output=True, text=True, check=True)
    except (subprocess.CalledProcessError, FileNotFoundError):
        print("❌ Error: Ollama is not available. Ensure it is installed and running.")
        return False
    return True

def query_ollama(event_name):
    """Query Ollama's LLM to suggest a concise cluster for the event."""
    if not check_ollama():
        return "Other"

    prompt = f"""
    You are an expert in business process analysis and process mining.

    Classify the following event into one of these specific process categories:
    - Start: Includes events like 'synthetic start', or anything that signifies process initiation (e.g., 'start', 'begin', 'commence', 'initiate').
    - End: Includes events like 'synthetic end', or anything that signifies process termination (e.g., 'end', 'finish', 'complete', 'terminate').
    - Submission: For explicit document or request submissions (e.g. 'submitted by employee').
    - Handling: For intermediate tasks like editing, saving, notifying, or routing.
    - Approval: Indicates acceptance or authorization.
    - Rejection: Indicates denial or refusal.
    - Request: Represents demand initiation (e.g., 'ask for payment', 'send reminder').

    Respond with one of these EXACT values only:
    Start, End, Submission, Handling, Approval, Rejection, Request

    Event: "{event_name}"
    Category:
    """

    try:
        result = subprocess.run(
            ["ollama", "run", "mistral", prompt],
            capture_output=True,
            text=True,
            check=True
        )
        response = result.stdout.strip()

        print(f"🧐 Raw Ollama Response: {response}")

        print(f"🎯 Normalized LLM category: {response.lower().strip().capitalize()}")
        response = response.lower().strip().capitalize()
        allowed_categories = ["Approval", "Rejection", "Submission", "Handling", "Request", "Start", "End"]

        if response in allowed_categories:
            return response
        else:
            print(f"⚠️ Ollama returned unclear category for '{event_name}': '{response}'. Falling back...")
            return fallback_category(event_name)
    except subprocess.CalledProcessError as e:
        print(f"❌ Error querying Ollama: {e}")
        return "Other"

def fallback_category(event_name):
    """Fallback categorization based on event name keywords."""
    for category, keywords in CATEGORY_MAPPING.items():
        if any(keyword in event_name.lower() for keyword in keywords):
            return category
    return "Other"

def auto_classify(events):
    """Classify new events using Ollama and update the cluster map."""
    cluster_map = load_cluster_map()
    cluster_map = {k.lower().strip(): v for k, v in cluster_map.items()}
    new_mappings = {}

    for event in events:
        normalized = event.lower().strip()
        standardized_name = normalized

        if (
            normalized not in cluster_map
            or cluster_map[normalized] in ["Other", "Uncategorized"]
            or (
                cluster_map[normalized] in ["Submission", "Handling"]
                and any(kw in normalized for kw in ["start", "end", "begin", "commence", "finish", "terminate"])
            )
        ):
            print(f"🤖 Asking Ollama to categorize: {event}")
            category = query_ollama(event)
        else:
            category = cluster_map.get(normalized)

        if category in ["Approval", "Rejection", "Submission", "Handling", "Request", "Start", "End"]:
            new_mappings[normalized] = category
        
        elif category not in ["Other", "Uncategorized"]:
            new_mappings[normalized] = category

    print(f"\n📝 New Mappings Before Saving: {new_mappings}")

    if new_mappings:
        cluster_map.update(new_mappings)
        save_cluster_map(cluster_map)
        print("\n📂 Updated 'event_cluster_map.json' with new mappings!")

        from collections import Counter
        counter = Counter(cluster_map.values())
        print("\n📊 Cluster distribution after update:")
        for category, count in counter.items():
            print(f"  {category}: {count}")
    else:
        print("\n✅ No new mappings were added.")

def extract_unknown_events(log_path, cluster_map):
    """Extracts event names from a processed CSV or XES log file that are not yet categorized."""
    try:
        if log_path.endswith(".csv"):
            log_df = pd.read_csv(log_path)
            if 'concept:name' not in log_df.columns:
                print(f"❌ Error: 'concept:name' column not found in CSV log file.")
                return []
            event_names = set(log_df['concept:name'].str.lower().str.strip().unique())
            return [event for event in event_names if event not in cluster_map or cluster_map[event] in ["Other", "Uncategorized"]]
        
        elif log_path.endswith(".xes"):
            log = pm4py.read_xes(log_path)
            event_names = {event["concept:name"].lower().strip() for trace in log for event in trace if "concept:name" in event}
            return [event for event in event_names if event not in cluster_map or cluster_map[event] in ["Other", "Uncategorized"]]
        
        else:
            print(f"❌ Error: Unsupported file format '{log_path}'. Only .csv and .xes are supported.")
            return []
    except Exception as e:
        print(f"❌ Error extracting events from '{log_path}': {e}")
        return []

if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("⚙️ Usage: python3 -m scripts.clustering.auto_cluster <processed_log_file>")
        sys.exit(1)

    processed_log = sys.argv[1]
    print("\n🚀 Extracting unknown events from:", processed_log)

    with open(MAP_PATH, "w") as f:
        json.dump({}, f)
    print(f"🧹 Cleared existing cluster map at '{MAP_PATH}'")

    cluster_map = load_cluster_map()
    new_events = extract_unknown_events(processed_log, cluster_map)

    print("\n🔍 Unmapped events to classify (sample):")
    for e in new_events[:10]:
        print(f" - {e}")

    if new_events:
        auto_classify(new_events)
    else:
        print("\n✅ No new events found for categorization.")

    print("\n✅ Done!")