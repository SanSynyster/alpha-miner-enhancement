"""
Subcluster Mapper Module

This module uses Ollama (LLM) to dynamically assign subcluster labels to each unique event in the event log.
The results are written directly into the main clustered CSV file.
"""

# --- Subcluster Mapping Logic using LLM ---
import pandas as pd
import subprocess
import json
import math
import sys
import re
import os
from datetime import datetime
import time

def query_ollama(prompt, model="mistral", system_prompt=None, expect_json=True):
    if system_prompt:
        print("📘 System Prompt:")
        print(system_prompt)
        prompt = f"[System]\n{system_prompt}\n\n[User]\n{prompt}"

    print("\n📤 Prompt sent to LLM:\n", prompt)

    try:
        max_retries = 3
        retry_delays = [2, 5, 10]
        output = ""
        for attempt in range(max_retries):
            result = subprocess.run(
                ["ollama", "run", model],
                input=prompt.encode(),
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                timeout=120
            )
            output = result.stdout.decode("utf-8").strip()
            if output:
                break
            print(f"⚠️ LLM returned empty response on attempt {attempt + 1}. Retrying...")
            if attempt < len(retry_delays):
                time.sleep(retry_delays[attempt])
            else:
                time.sleep(retry_delays[-1])
        else:
            print("❌ LLM failed after 3 attempts.")
            output = ""

        if not output.strip():
            print("❌ LLM returned an empty response.")
            return {}

        if not expect_json:
            return output.strip()

        print("🟢 Full model response:")
        print(output)

        # Find the first balanced JSON object in the output
        def extract_first_json(text):
            depth = 0
            start = None
            for i, char in enumerate(text):
                if char == '{':
                    if depth == 0:
                        start = i
                    depth += 1
                elif char == '}':
                    depth -= 1
                    if depth == 0 and start is not None:
                        return text[start:i+1]
            return None

        json_text = extract_first_json(output)
        if not json_text:
            print("⚠️ Could not extract JSON from response.")
            return {}
        json_text = json_text.replace("'", '"')
        json_text = json_text.replace('“', '"').replace('”', '"')
        json_text = re.sub(r'(?<![\\])\\(?!["\\/bfnrtu])', r"\\\\", json_text)  # escape illegal backslashes
        json_text = re.sub(r'([a-zA-Z0-9_]+):', r'"\1":', json_text)  # ensure keys are quoted
        json_text = re.sub(r',\s*}', '}', json_text)  # trailing comma fix
        
        # Fix malformed entries like ""srm": text" to "srm: text"
        json_text = re.sub(r'""([^"]+)"\s*:\s*([^"]+)"', r'"\1: \2"', json_text)
        json_text = re.sub(r'\[""\s*([^"]+):\s*([^"]+)"\]', r'["\1: \2"]', json_text)
        json_text = re.sub(r'\[""\s*([^"]+)"\]', r'["\1"]', json_text)
        json_text = re.sub(r'\["([^"]+)"\s*,\s*""([^"]+):\s*([^"]+)"\]', r'["\1", "\2: \3"]', json_text)
        
        # Strip markdown code blocks and comments
        json_text = re.sub(r"```json|```", "", json_text)
        json_text = re.sub(r"//.*?$", "", json_text, flags=re.MULTILINE)
        
        parsed = json.loads(json_text)
    except Exception as e:
        print(f"❌ JSON extraction failed: {e}")
        print("⚠️ Failed JSON string:")
        print(json_text)
        print("🔵 Raw model output preserved for manual inspection.")
        return {}

    # Optionally add a banned word check for vague subcluster names like 'Other', 'Unclassified'
    banned = {"Other", "Unclassified", "Misc", "General"}

    if isinstance(parsed, dict):
        # Flatten dict of lists
        subcluster_map = {}
        for cluster_name, events in parsed.items():
            if cluster_name in banned:
                continue
            if isinstance(events, list):
                for event in events:
                    if isinstance(event, str):
                        subcluster_map[event] = cluster_name
                    elif isinstance(event, dict):
                        for k in event.keys():
                            subcluster_map[k] = cluster_name
        return subcluster_map
    return {}
    
def llm_preprocess_events(event_log, file_path):
    required_columns = {
        "clustered_event": ["event_cluster", "clustered_event"],
        "concept:name": ["concept:name"],
        "case_id": ["case_id", "case:concept:name"],
        "time:timestamp": ["time:timestamp"]
    }

    for target_col, possible_names in required_columns.items():
        if target_col not in event_log.columns:
            for alt in possible_names:
                if alt in event_log.columns:
                    event_log.rename(columns={alt: target_col}, inplace=True)
                    break

    # Normalize concept names to avoid mapping mismatches
    original_columns = event_log.columns.tolist()
    event_log["concept:name"] = event_log["concept:name"].astype(str).str.strip()
    
    
    upload_dir = os.path.join(os.path.dirname(__file__), "uploads")
    os.makedirs(upload_dir, exist_ok=True)
    print("\n🧠 Generating subclusters via Ollama...")

    unique_event_pairs = event_log[["concept:name", "clustered_event"]].drop_duplicates()
    # Add synthetic start/end to unique_event_pairs if not already included
    for ev in ["event start", "event end"]:
        if ev not in unique_event_pairs["concept:name"].values:
            unique_event_pairs = pd.concat([
                unique_event_pairs,
                pd.DataFrame([{"concept:name": ev, "clustered_event": ev}])
            ], ignore_index=True)
    # Ensure 'event start' and 'event end' are treated as their own clusters
    if "event start" not in unique_event_pairs["clustered_event"].values:
        unique_event_pairs = pd.concat([
            unique_event_pairs,
            pd.DataFrame([{"concept:name": "event start", "clustered_event": "event start"}])
        ], ignore_index=True)

    if "event end" not in unique_event_pairs["clustered_event"].values:
        unique_event_pairs = pd.concat([
            unique_event_pairs,
            pd.DataFrame([{"concept:name": "event end", "clustered_event": "event end"}])
        ], ignore_index=True)
    mapping = {}

    # Prepare regrouping log
    regrouped_log = []

    for cluster in unique_event_pairs["clustered_event"].unique():
        cluster_events = unique_event_pairs[unique_event_pairs["clustered_event"] == cluster]["concept:name"].tolist()
        # Normalize cluster_events for mapping
        normalized_cluster_events = [e.strip().lower() for e in cluster_events]
        # If any of the concept names are exactly "event start", "event end", "synthetic start", or "synthetic end", skip this cluster
        if any(ev.lower().strip() in ["event start", "event end", "synthetic start", "synthetic end"] for ev in cluster_events):
            print(f"⏭️ Skipping regrouping for cluster '{cluster}' because it includes reserved start/end event types.")
            continue

        # If cluster has ≤ 2 events, skip LLM call and assign each event to a subcluster named after its label
        if len(cluster_events) <= 2:
            print(f"⏭️ Skipping LLM regrouping for cluster '{cluster}' with {len(cluster_events)} events (≤ 2). Assigning each event to its own subcluster.")
            updated_batch_result = {}
            for event in cluster_events:
                # Subcluster: "Cluster - event name"
                subcluster_name = f"{cluster} - {event}"
                updated_batch_result[event] = subcluster_name
            mapping.update({k.strip().lower(): v for k, v in updated_batch_result.items()})
            event_log["Subcluster"] = event_log["concept:name"].str.strip().str.lower().map(lambda x: mapping.get(x, "Other"))
            event_log["Justification"] = event_log["concept:name"].map(lambda x: "")
            regrouped_log.append(f"\n[Cluster: {cluster} → direct mapping to subclusters:]\n")
            for event, sub in updated_batch_result.items():
                regrouped_log.append(f"  - {event} => {sub}")
            print(f"✅ Direct subcluster mapping for cluster '{cluster}'.")
            continue

        print(f"🔍 Querying model to regroup cluster '{cluster}' with {len(cluster_events)} events...")
        prompt = (
            f"You are analyzing a list of business process events. These events belong to the same high-level cluster: \"{cluster}\".\n\n"
            "Your task is to regroup these events into subclusters using the following strict rules:\n"
            "1. First group by **approval vs rejection** ONLY.\n"
            "2. Then, optionally group by role or responsibility (e.g., budget owner, supervisor).\n"
            "3. Subcluster names must be one of the following formats:\n"
            "   - 'Approval - Role'\n"
            "   - 'Rejection - Role'\n"
            "4. You MUST NOT invent abstract names like 'Disengagement', 'Resolution', or 'Termination'.\n"
            "5. Your output must be a valid JSON object. No explanations, markdown, formatting, or extra commentary.\n\n"
            "Example response:\n"
            "{\n"
            "  \"Approval - Budget Owner\": [\"approve by budget owner\"],\n"
            "  \"Rejection - Budget Owner\": [\"reject by budget owner\"]\n"
            "}\n\n"
            f"Here are the events in the \"{cluster}\" cluster:\n" +
            "\n".join(f"- {label}" for label in cluster_events) +
            "\n\n"
            "Respond ONLY with the JSON. No explanation."
        )
        batch_result = query_ollama(prompt)

        # If LLM failed after retries (empty mapping), log cluster for reprocessing
        if not batch_result:
            print(f"❌ No subclusters returned for cluster '{cluster}'. Logging for reprocessing.")
            failed_clusters_path = os.path.join(upload_dir, "failed_clusters.txt")
            os.makedirs(os.path.dirname(failed_clusters_path), exist_ok=True)
            with open(failed_clusters_path, "a") as f:
                f.write(f"{cluster}\n")
            regrouped_log.append(f"\n[Cluster: {cluster} → ⚠️ No subclusters returned. Logged for reprocessing.]\n")
            continue

        print("🔍 Mapping returned by LLM:")
        for event, sub in {k.strip(): v for k, v in batch_result.items() if k.strip().lower() in normalized_cluster_events}.items():
            print(f"   {event} => {sub}")

        if len(set(batch_result.values())) != 5:
            print(f"⚠️ Warning: LLM did not return exactly 5 subclusters for cluster '{cluster}'. Returned {len(set(batch_result.values()))}.")
        
        # Resolve subcluster name conflicts across clusters
        updated_batch_result = {}
        for event, sub in batch_result.items():
            if sub in mapping.values():
                # Check if same subcluster was used in a different cluster
                previous_cluster = None
                for k, v in mapping.items():
                        if v == sub:
                            match = unique_event_pairs.loc[unique_event_pairs["concept:name"] == k, "clustered_event"]
                            previous_cluster = match.values[0] if not match.empty else None
                            break
                if previous_cluster and previous_cluster != cluster:
                    # Conflict detected, rename subcluster
                    new_sub = f"{cluster} - {sub}" if not sub.startswith(cluster) else sub
                    print(f"⚠️ Renaming subcluster '{sub}' to '{new_sub}' to avoid cross-cluster conflict.")
                    sub = new_sub
            updated_batch_result[event] = sub

        mapping.update(updated_batch_result)

        # Before applying mapping to event_log["Subcluster"], normalize keys and mapping source
        mapping = {k.strip().lower(): v for k, v in mapping.items()}
        event_log["Subcluster"] = event_log["concept:name"].str.strip().str.lower().map(lambda x: mapping.get(x, "Other"))
        event_log["Justification"] = event_log["concept:name"].map(lambda x: "")

        regrouped_log.append(f"\n[Cluster: {cluster} → regrouped into subclusters:]\n")
        if batch_result:
            for event, sub in updated_batch_result.items():
                regrouped_log.append(f"  - {event} => {sub}")
        else:
            regrouped_log.append("  ⚠️ No subclusters returned.")
        print(f"✅ LLM returned regrouping for cluster '{cluster}'.")
        print("🔍 Mapping returned by LLM:")
        for event, sub in updated_batch_result.items():
            print(f"   {event} => {sub}")
        print(f"📊 Regrouped cluster '{cluster}' with {len(cluster_events)} events into {len(set(updated_batch_result.values()))} subclusters.")

    # Save regrouping log
    base_name = os.path.splitext(os.path.basename(file_path))[0].replace("_cleaned_clustered", "").replace("_clustered", "")
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    regrouping_log_filename = os.path.join(upload_dir, f"{base_name}_ollama_regrouped_subclusters_{timestamp}.txt")
    with open(regrouping_log_filename, "w") as f:
        f.write("\n".join(regrouped_log))
    print(f"📂 Regrouping mappings saved to: {regrouping_log_filename}")

    # Save two-column CSV for event → subcluster comparison
    subcluster_mapping_df = pd.DataFrame([
        {
            "original_event_name": event,
            "assigned_subcluster": subcluster,
            "justification": ""
        }
        for event, subcluster in mapping.items()
    ])
    subcluster_mapping_filename = os.path.join(upload_dir, f"{base_name}_subcluster_mapping_{timestamp}.csv")
    subcluster_mapping_df.to_csv(subcluster_mapping_filename, index=False)
    print(f"📂 Subcluster mapping CSV saved to: {subcluster_mapping_filename}")

    # Apply to event log (overwrite Subcluster column using LLM-generated subclusters)
    event_log["Subcluster"] = event_log["concept:name"].str.strip().str.lower().map(lambda x: mapping.get(x, "Other"))

    # Assign "Start" or "End" to synthetic and event start/end events
    event_log.loc[event_log["concept:name"].str.lower().isin(["synthetic start", "event start"]), "Subcluster"] = "Start"
    event_log.loc[event_log["concept:name"].str.lower().isin(["synthetic end", "event end"]), "Subcluster"] = "End"

    # Update concept:name to reflect Subcluster after all assignments
    event_log["concept:name"] = event_log["Subcluster"]
    
    # Log unmatched events
    unmatched_events = event_log[event_log["Subcluster"] == "Other"]["concept:name"].value_counts()
    print("\n🔍 Top unmatched events (mapped to 'Other'):")
    print(unmatched_events.head(20))
    print(f"🔢 Total unmatched events assigned to 'Other': {unmatched_events.sum()}")

    # Save unmatched 'Other' events into the audit CSV file
    unmatched_list = event_log[event_log["Subcluster"] == "Other"]["concept:name"].drop_duplicates().tolist()
    audit_path = os.path.join(upload_dir, "uncategorized_event_audit.csv")
    pd.DataFrame({
        "Unmapped Event Name": unmatched_list,
        "Category Assigned": ["Other"] * len(unmatched_list)
    }).to_csv(audit_path, index=False)
    print(f"📝 Audit of uncategorized events saved to: {audit_path}")

    # Apply known resolutions from audit file
    try:
        audit_csv_path = os.path.join(upload_dir, "other_resolution_audit_latest.csv")
        if os.path.exists(audit_csv_path):
            known_resolutions = pd.read_csv(audit_csv_path)
            known_resolutions["Original Event"] = known_resolutions["Original Event"].astype(str).str.strip()
            known_res_map = dict(zip(known_resolutions["Original Event"], known_resolutions["Suggested Subcluster"]))
            event_log["Subcluster"] = event_log.apply(
                lambda row: known_res_map.get(row["concept:name"], row["Subcluster"])
                if row["Subcluster"] == "Other" else row["Subcluster"], axis=1
            )
            print(f"✅ Applied {len(known_res_map)} known subcluster resolutions from audit file.")
    except Exception as e:
        print(f"⚠️ Failed to apply known audit resolutions: {e}")

    print("✅ Subcluster column successfully overwritten with new LLM regroupings.")
    print("📋 Sample of new Subcluster values:")
    print(event_log[['concept:name', 'Subcluster']].drop_duplicates().head(10))

    # Mapping from subcluster name → clustered_event using concept:name as key
    sub_to_main = {}
    for concept_name, subcluster in mapping.items():
        match = unique_event_pairs.loc[unique_event_pairs["concept:name"].str.strip().str.lower() == concept_name, "clustered_event"]
        if not match.empty:
            sub_to_main[subcluster] = match.values[0]

    event_log["event_cluster"] = event_log.apply(
        lambda row: sub_to_main.get(row["Subcluster"], row["clustered_event"]), axis=1
    )

    print("✅ Subclusters assigned using Ollama LLM!")

    # (Intermediate CSV write removed to preserve original structure)

    # Optional: Post-process "Other" events with dynamic refinement script
    event_log = resolve_other_events_inline(event_log)
    # Ensure updated subclusters are also reflected in event_cluster
    updated_sub_to_main = {}
    for _, row in event_log[["Subcluster", "clustered_event"]].drop_duplicates().iterrows():
        if row["Subcluster"] not in ["Other", "Start", "End"]:
            updated_sub_to_main[row["Subcluster"]] = row["clustered_event"]
    event_log["event_cluster"] = event_log.apply(
        lambda row: updated_sub_to_main.get(row["Subcluster"], row["event_cluster"]),
        axis=1
    )
    # After resolving, update 'concept:name' only once with the final subcluster mapping
    event_log["concept:name"] = event_log["Subcluster"]
    # Remove duplicated columns if any before saving
    event_log = event_log.loc[:, ~event_log.columns.duplicated()]
    # Reorder columns to preserve original structure: original columns plus any new ones
    new_cols = [col for col in event_log.columns if col not in original_columns]
    final_cols = original_columns + new_cols
    event_log = event_log[final_cols]
    output_path = os.path.join(upload_dir, os.path.basename(file_path).replace(".csv", "_subclustered.csv"))
    event_log.to_csv(output_path, index=False)

    # Convert final CSV to XES
    try:
        from pm4py.objects.log.util import dataframe_utils
        from pm4py.objects.conversion.log import converter as log_converter
        from pm4py.objects.log.exporter.xes import exporter as xes_exporter

        export_df = pd.read_csv(output_path)

        # Rename columns to PM4Py format
        export_df = export_df.rename(columns={
            "case_id": "case:concept:name",
            "time:timestamp": "time:timestamp",
            "concept:name": "concept:name"
        })

        for col in ["case:concept:name", "time:timestamp", "concept:name"]:
            if col not in export_df.columns:
                raise ValueError(f"Missing required column for XES export: {col}")

        export_df["time:timestamp"] = pd.to_datetime(export_df["time:timestamp"], errors='coerce')
        export_df["case:concept:name"] = export_df["case:concept:name"].astype(str)

        xes_export_path = output_path.replace(".csv", ".xes")
        print(f"⏳ Converting final CSV to XES: {xes_export_path}")
        event_log_obj = log_converter.apply(export_df, variant=log_converter.Variants.TO_EVENT_LOG, parameters={"case_id_key": "case:concept:name"})
        xes_exporter.apply(event_log_obj, xes_export_path)
        print(f"✅ Final XES exported to: {xes_export_path}")
    except Exception as e:
        print(f"❌ Failed to export final XES file: {e}")

    print(f"📂 Overwritten clustered CSV with resolved 'Other' subclusters saved with original structure: {output_path}")
    print(f"✅ Final unmatched events in 'Other': {event_log[event_log['Subcluster'] == 'Other'].nunique()['concept:name']}")

    return event_log

def resolve_other_events_inline(df):
    from tqdm import tqdm

    # Step 1: Rename for consistency
    upload_dir = os.path.join(os.path.dirname(__file__), "uploads")
    audit_df = pd.read_csv(os.path.join(upload_dir, "uncategorized_event_audit.csv"))
    
    # Step 2: Merge with the current event log to get cluster info
    unique_others = df[["concept:name"]].drop_duplicates()
    unique_others = pd.merge(unique_others, df[["concept:name", "clustered_event"]].drop_duplicates(), on="concept:name", how="left")

    print(f"🔍 Found {len(unique_others)} 'Other' events to resolve.")

    clusters = df["clustered_event"].unique()
    cluster_to_subs = {
        cluster: df[(df["clustered_event"] == cluster) & (df["Subcluster"] != "Other")]["Subcluster"].unique().tolist()
        for cluster in clusters
    }

    os.makedirs(upload_dir, exist_ok=True)
    audit_log = []
    updates = {}

    for idx, row in tqdm(unique_others.iterrows(), total=len(unique_others), desc="🔁 Resolving 'Other' events"):
        event = str(row["concept:name"])
        if any(term in event.lower() for term in ["event start", "event end", "start", "begin", "end", "finish", "terminate"]):
            print(f"⏭️ Skipping resolution for '{event}' because it's a start/end synonym.")
            continue
        cluster = row["clustered_event"]
        known_subs = cluster_to_subs.get(cluster, [])

        system_prompt = f"You are a helpful process analyst. The following event belongs to the '{cluster}' cluster."
        user_prompt = (
            f"Can you assign this event: '{event}' to one of the existing subclusters: {known_subs}?\n"
            f"If it fits well, respond ONLY with the best subcluster name from the list.\n"
            f"If it does NOT fit, suggest a new, semantically distinct subcluster name that would better suit this event.\n"
            f"Respond with only the subcluster name. Do not add explanations or formatting."
        )

        response = query_ollama(user_prompt, model="mistral", system_prompt=system_prompt, expect_json=False)
        if isinstance(response, str):
            suggested = response.strip().strip('"').strip()
        elif isinstance(response, dict):
            # Try to extract from dict if possible
            suggested = list(response.keys())[0] if response else "Other"
        else:
            suggested = "Other"
        justification = ""

        if not suggested:
            suggested = "Other"
            justification = "LLM returned empty or invalid response."

        if suggested in known_subs:
            updates[event] = suggested
            print(f"🔁 Assigned previously unmatched event '{event}' to subcluster '{suggested}' (cluster: '{cluster}')")
        else:
            if suggested not in cluster_to_subs[cluster]:
                cluster_to_subs[cluster].append(suggested)
            updates[event] = suggested
            print(f"🔁 Assigned previously unmatched event '{event}' to subcluster '{suggested}' (cluster: '{cluster}')")
            justification = f"LLM suggested new subcluster: {suggested}"

        audit_log.append({
            "Original Event": event,
            "Suggested Subcluster": suggested,
            "Source Cluster": cluster,
            "Justification": justification
        })

    audit_df = pd.DataFrame(audit_log)
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    audit_path = os.path.join(upload_dir, f"other_resolution_audit_{timestamp}.csv")
    audit_df.to_csv(audit_path, index=False)
    print(f"📂 'Other' resolution audit saved to: {audit_path}")

    df["Subcluster"] = df.apply(
        lambda row: updates.get(row["concept:name"], row["Subcluster"]) if row["Subcluster"] == "Other" else row["Subcluster"],
        axis=1
    )
    # Additional fix: Reassign some remaining "Other" events to Start/End if applicable
    for i, row in df[df["Subcluster"] == "Other"].iterrows():
        name = row["concept:name"].lower()
        if any(x in name for x in ["start", "begin", "initiate"]):
            df.at[i, "Subcluster"] = "Start"
            audit_log.append({
                "Original Event": row["concept:name"],
                "Suggested Subcluster": "Start",
                "Source Cluster": row["clustered_event"],
                "Justification": "Matched by keyword to 'Start'"
            })
        elif any(x in name for x in ["end", "finish", "terminate"]):
            df.at[i, "Subcluster"] = "End"
            audit_log.append({
                "Original Event": row["concept:name"],
                "Suggested Subcluster": "End",
                "Source Cluster": row["clustered_event"],
                "Justification": "Matched by keyword to 'End'"
            })

    # Re-evaluate unmatched after additional Start/End matching
    unmatched_events_final = df[df["Subcluster"] == "Other"]["concept:name"].value_counts()
    print(f"✅ Final unmatched events in 'Other': {unmatched_events_final.sum()}")
    return df

if __name__ == "__main__":
    if len(sys.argv) != 2:
        print("Usage: python subcluster_mapper.py path/to/clustered.csv")
        sys.exit(1)

    file_path = sys.argv[1]
    print(f"📄 Loading clustered CSV: {file_path}")
    df = pd.read_csv(file_path)
    llm_preprocess_events(df, file_path)

