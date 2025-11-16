import sys
import os
import json
import pandas as pd
import pm4py  # <-- Add this missing import
sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from auto_cluster import auto_classify  # Ensure relative import works

# -----------------------------------
# Load event clustering map from JSON
# -----------------------------------
def load_cluster_map(map_path):
    try:
        with open(map_path, 'r') as f:
            cluster_map = json.load(f)
            return {k.lower().strip(): v for k, v in cluster_map.items() if isinstance(k, str)}  # Ensure consistent lowercase mapping and valid keys
    except FileNotFoundError:
        print(f"⚠️ Warning: Cluster map file '{map_path}' not found. Creating a new one.")
        os.makedirs(os.path.dirname(map_path), exist_ok=True)
        with open(map_path, 'w') as f:
            json.dump({}, f)
        return {}
    except json.JSONDecodeError:
        print(f"❌ Error: Clustering map file '{map_path}' is corrupt. Please provide a valid JSON file.")
        sys.exit(1)

# -----------------------------------
# Check for unmapped events
# -----------------------------------
def check_unmapped_events(log, cluster_map):
    event_names = set(log['concept:name'].str.lower().str.strip().unique())
    mapped_events = set(cluster_map.keys())
    unmapped = event_names - mapped_events

    if unmapped:
        print("\n⚠️ Warning: Unmapped events found! Attempting auto-classification...")
        auto_classify(list(unmapped))  # Corrected function call
        print(f"🧠 Auto-classified these unmapped events: {sorted(unmapped)}")
        
        print("\n🔍 Sample unmapped events (up to 10):")
        for event in list(unmapped)[:10]:
            print(f" - {event}")
            
        cluster_map.update(load_cluster_map(os.path.join(os.path.dirname(__file__), "uploads", "event_cluster_map.json")))  # Reload updated cluster map
        return False
    return True

# -----------------------------------
# Main clustering function
# -----------------------------------
def cluster_events(input_filename, cluster_map, custom_output_path=None):
    input_path = os.path.abspath(input_filename)

    # Verify input file existence
    if not os.path.exists(input_path):
        print(f"❌ Error: Input file '{input_path}' does not exist. Exiting.")
        sys.exit(1)

    # Load event log
    try:
        if input_filename.endswith('.csv'):
            log = pd.read_csv(input_path)
        elif input_filename.endswith('.xes'):
            log = pm4py.convert_to_dataframe(pm4py.read_xes(input_path))
        else:
            print("❌ Unsupported file format. Please use CSV or XES.")
            sys.exit(1)
    except Exception as e:
        print(f"❌ Error loading file: {e}")
        sys.exit(1)

    # Ensure proper case_id assignment
    if "case:concept:name" in log.columns:
        log["case_id"] = log["case:concept:name"].astype(str)
        print("🆔 Using 'case:concept:name' as case_id.")
    else:
        log["case_id"] = "UNKNOWN"
        print("⚠️ 'case:concept:name' column not found. Defaulting to 'UNKNOWN'.")

    # Check for event name columns and assign 'concept:name'
    if "concept:name" in log.columns:
        log["concept:name"] = log["concept:name"].astype(str).str.lower().str.strip()
    else:
        print("❌ Error: 'concept:name' column not found. Exiting.")
        sys.exit(1)

    log["event_cluster"] = log["concept:name"].map(cluster_map)

    # Check for unmapped events
    if not check_unmapped_events(log, cluster_map):
        print("✅ Proceeding since all unmapped events were auto-classified.")
        cluster_map = load_cluster_map(os.path.join(os.path.dirname(__file__), "uploads", "event_cluster_map.json"))
        log["event_cluster"] = log["concept:name"].map(cluster_map)
    
    # Map events to clusters
    clustered = log[log["event_cluster"].notna()].copy().reset_index(drop=True)

    if clustered.empty:
        print("\n⚠️ Warning: No events matched the clustering map. Please check the clustering map and event names.")
        sys.exit(1)

    # Sort the DataFrame by case_id and time:timestamp
    clustered["case_id"] = clustered["case_id"].astype(str)

    if custom_output_path is None:
        base_name = os.path.splitext(os.path.basename(input_filename))[0]
        custom_output_path = os.path.join(os.path.dirname(__file__), "uploads", f"{base_name}_clustered.csv")

    # Save clustered log
    clustered.to_csv(custom_output_path, index=False)
    
    print(f"\n✅ Clustered log saved as '{custom_output_path}'")
    print(f"📊 Number of clustered events: {len(clustered)}")
    
    case_counts = clustered['case_id'].value_counts()
    cluster_counts = clustered['event_cluster'].value_counts()
    
    print("\n📊 Clustered event distribution per case:")
    print(case_counts)
    
    print("\n📊 Clustered event distribution per cluster:")
    print(cluster_counts)
    
    print("\n🧭 Sample clustered events:")
    print(clustered.head(10))

    # Export to XES if concept:name and case_id exist
    if 'concept:name' in clustered.columns and 'case_id' in clustered.columns:
        try:
            from pm4py.objects.log.util import dataframe_utils
            from pm4py.objects.conversion.log import converter as log_converter
            clustered_df = clustered.copy()
            clustered_df["case_id"] = clustered_df["case_id"].astype(str)
            clustered_df = dataframe_utils.convert_timestamp_columns_in_df(clustered_df)
            parameters = {log_converter.Variants.TO_EVENT_LOG.value.Parameters.CASE_ID_KEY: "case_id"}
            event_log = log_converter.apply(clustered_df, variant=log_converter.Variants.TO_EVENT_LOG, parameters=parameters)
            xes_path = os.path.splitext(custom_output_path)[0] + ".xes"
            pm4py.write_xes(event_log, xes_path)
            print(f"📂 Also exported clustered XES log to: {xes_path}")
        except Exception as e:
            print(f"⚠️ Failed to export XES log: {e}")

# -----------------------------------
# Command line entry point
# -----------------------------------
if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage: python3 clustering.py <cleaned_file.xes or cleaned_file.csv> [mapping_file.json] [output_file_path]")
        sys.exit(1)
    
    map_file = sys.argv[2] if len(sys.argv) > 2 else os.path.join(os.path.dirname(__file__), "uploads", "event_cluster_map.json")
    cluster_map = load_cluster_map(map_file)
    input_file = sys.argv[1]
    output_file = sys.argv[3] if len(sys.argv) > 3 else None
    cluster_events(input_file, cluster_map, output_file)