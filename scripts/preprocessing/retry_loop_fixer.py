import re
import pandas as pd
from collections import defaultdict
from tqdm import tqdm
import argparse
import os
import json
import subprocess
from pm4py.objects.log.util import dataframe_utils
from pm4py.objects.conversion.log import converter as log_converter
from pm4py.objects.log.exporter.xes import exporter as xes_exporter

def query_ollama_for_retry_clustering(retry_loops, batch_size=10):
    print("🤖 Querying LLM to semantically cluster retry loops...")

    cluster_map = {}
    for i in tqdm(range(0, len(retry_loops), batch_size), desc="📨 Sending batches to LLM"):
        batch = retry_loops[i:i+batch_size]
        prompt = (
            "You are a process mining expert. Below are retry loop patterns, each a 3-step sequence "
            "where the first and third activity are the same. These indicate a retry.\n"
            "Assign a **clear, unique, and descriptive** label to each pattern that explains the purpose and context of the retry. "
            "Incorporate relevant details such as rejection reasons, roles involved (e.g., 'by Supervisor'), and the overall intent.\n\n"
            "**Return your output as a valid JSON dictionary.**\n"
            "**Each key must be a string made by joining the 3-step pattern with ' | ', such as 'Submit | Review | Submit'.**\n"
            "**Each value must be a descriptive string in double quotes. Avoid repeating the same label across different patterns unless truly identical in meaning.**\n\n"
            "Example:\n"
            "{\n"
            "  \"Submit Request | Reject by Supervisor | Submit Request\": \"Resubmission After Supervisor Rejection\",\n"
            "  \"Send Form | Cancel by Admin | Send Form\": \"Retry After Administrative Cancellation\"\n"
            "}\n\n"
            "Retry loop patterns:\n"
        )
        for entry in batch:
            prompt += f"- Pattern: {entry['pattern']}\n"

        command = ["ollama", "run", "mistral", prompt]
        result = subprocess.run(command, capture_output=True, text=True)

        try:
            response = result.stdout
            print("📝 Raw LLM Response:\n", response)

            response = response.strip()
            start_idx = response.find('{')
            end_idx = response.rfind('}') + 1
            if start_idx == -1 or end_idx == -1:
                raise ValueError("⚠️ No valid JSON object found in LLM response.")
            json_block = response[start_idx:end_idx]
            cluster_map.update(json.loads(json_block))
        except Exception as e:
            print("⚠️ Failed to parse LLM output for batch:", e)
            print("⚠️ LLM raw response (first 200 chars):", result.stdout[:200])

    return cluster_map

def detect_retry_loops(df, case_col="case:concept:name", activity_col="concept:name"):
    retry_patterns = []
    grouped = df.groupby(case_col)

    for case_id, group in tqdm(grouped, desc="🔁 Scanning for Retry Loops"):
        trace = group[activity_col].tolist()
        for i in range(len(trace) - 2):
            if trace[i] == trace[i + 2] and trace[i] != trace[i + 1]:
                retry_patterns.append({
                    "case_id": case_id,
                    "pattern": trace[i:i+3],
                    "position": i
                })

    return retry_patterns

# def detect_flexible_orderings(df, case_col="case:concept:name", activity_col="concept:name"):
#     flexible_pairs = []
#     grouped = df.groupby(case_col)

#     for case_id, group in tqdm(grouped, desc="🔄 Scanning for Flexible Orderings"):
#         trace = group[activity_col].tolist()
#         for i in range(len(trace) - 1):
#             if trace[i] != trace[i + 1]:
#                 flexible_pairs.append({
#                     "case_id": case_id,
#                     "pair": (trace[i], trace[i + 1]),
#                     "position": i
#                 })

#     return flexible_pairs

# def query_ollama_for_flexible_labels(flexible_pairs, batch_size=10):
#     import re
#     print("🤖 Querying LLM to label flexible orderings...")

#     cluster_map = {}
#     for i in tqdm(range(0, len(flexible_pairs), batch_size), desc="📨 Sending batches to LLM"):
#         batch = flexible_pairs[i:i+batch_size]
#         prompt = (
#             "You are a process mining expert. Below are flexible ordering patterns observed in event logs. "
#             "Each pattern is a 2-step sequence where the order may vary across traces. "
#             "Your task is to assign a **descriptive label** to each pair that captures the intent behind the combined activity "
#             "(e.g., 'Review and Submit Package' or 'Check and Confirm'). Return a JSON dictionary. Each key should be a string in the format: 'Activity A | Activity B'. Each value should be a descriptive label.\n\n"
#         )
#         prompt += "Examples of flexible order patterns:\n"
#         for entry in batch:
#             prompt += f"- Pair: {entry['pair']}\n"

#         command = ["ollama", "run", "mistral", prompt]
#         result = subprocess.run(command, capture_output=True, text=True)

#         try:
#             response = result.stdout
#             print("📝 Raw LLM Response:\n", response)

#             # Attempt to extract JSON block from markdown or inline formats
#             response = response.strip()
#             match = re.search(r"\{.*\}", response, re.DOTALL)
#             if not match:
#                 print("❌ Could not extract JSON structure from LLM response.")
#                 print("⚠️ Full response:", response[:300])
#                 with open(f"logs/llm_failed_batch_{i}.txt", "w") as f:
#                     f.write(response)
#                 continue

#             json_str = match.group(0)

#             try:
#                 cluster_map.update(json.loads(json_str))
#                 print(f"🧠 LLM Output for batch:\n{json.dumps(json.loads(json_str), indent=2)}")
#             except Exception as parse_error:
#                 print("❌ Still failed to parse after cleanup:", parse_error)
#                 print("⚠️ Final attempted JSON (first 300 chars):", json_str[:300])
#                 with open(f"logs/llm_failed_batch_{i}.txt", "w") as f:
#                     f.write(response)
#                 continue
#         except Exception as e:
#             print("⚠️ Failed to parse LLM output for batch:", e)
#             print("⚠️ LLM raw response (first 200 chars):", result.stdout[:200])

#     return cluster_map

def main():
    parser = argparse.ArgumentParser(description="Detect and fix retry loops")
    parser.add_argument("input_path", help="Path to the input CSV or XES file")
    parser.add_argument("output_path", nargs="?", help="Optional output XES path")
    args = parser.parse_args()

    input_path = args.input_path
    output_path = args.output_path
    print("📂 Loading input file...")
    print(f"📄 Input file: {input_path}")

    if input_path.endswith(".xes"):
        from pm4py.objects.log.importer.xes import importer as xes_importer
        log = xes_importer.apply(input_path)
        df = log_converter.apply(log, variant=log_converter.Variants.TO_DATA_FRAME)
    elif input_path.endswith(".csv"):
        df = pd.read_csv(input_path)
    else:
        raise ValueError("Unsupported file format. Please provide a .csv or .xes file.")

    print("🔍 Detecting retry loops...")
    retry_loops = detect_retry_loops(df)

    # print("🔍 Detecting flexible orderings...")
    # flexible_orderings = detect_flexible_orderings(df)
    # print(f"🔄 Detected flexible pairs: {len(flexible_orderings)}")

    print("🧠 Clustering retry patterns using LLM...")
    clustered_labels = query_ollama_for_retry_clustering(retry_loops)

    # print("🧠 Clustering flexible orderings using LLM...")
    # flexible_labels = query_ollama_for_flexible_labels(flexible_orderings)

    updated_cases = defaultdict(list)
    new_rows = []
    
    for entry in tqdm(retry_loops, desc="🔄 Replacing retry patterns"):
        case_id = entry["case_id"]
        position = entry["position"]
        pattern_key = " | ".join(entry["pattern"])
        cluster_label = clustered_labels.get(pattern_key, "Retry Loop")
        
        # Use earliest timestamp among the 3-loop events
        timestamps = df.loc[
            (df['case:concept:name'] == case_id) &
            (df['concept:name'].isin(entry["pattern"]))
        ]['time:timestamp']
        
        replacement_timestamp = timestamps.min()

        # Create new event row
        new_event = {
            'case:concept:name': case_id,
            'concept:name': cluster_label,
            'time:timestamp': replacement_timestamp
        }
        new_rows.append(new_event)

        # Update the updated_cases with the retry loop replacements
        updated_cases[case_id].append((entry["pattern"], cluster_label))

        # Remove the original 3 events from the DataFrame
        df = df.drop(df[(df['case:concept:name'] == case_id) & (df['concept:name'].isin(entry["pattern"]))].index)

    # Append new events to the DataFrame
    new_df = pd.DataFrame(new_rows)
    df = pd.concat([df, new_df], ignore_index=True)

    # print("🔁 Replacing flexible ordering patterns...")
    # new_flexible_rows = []
    # for entry in tqdm(flexible_orderings, desc="🔄 Replacing flexible orderings"):
    #     case_id = entry["case_id"]
    #     position = entry["position"]
    #     key = " | ".join(entry["pair"])  # Use stringified version for uniqueness
    #     cluster_label = flexible_labels.get(key)
    #     if not cluster_label:
    #         continue

    #     # Compute average timestamp for these two activities
    #     timestamps = df.loc[
    #         (df['case:concept:name'] == case_id) &
    #         (df['concept:name'].isin(entry["pair"]))
    #     ]['time:timestamp']
    #     avg_timestamp = timestamps.mean()

    #     # Create new unified event row
    #     new_event = {
    #         'case:concept:name': case_id,
    #         'concept:name': cluster_label,
    #         'time:timestamp': avg_timestamp
    #     }
    #     new_flexible_rows.append(new_event)

    #     # Drop the original two events
    #     df = df.drop(df[
    #         (df['case:concept:name'] == case_id) &
    #         (df['concept:name'].isin(entry["pair"]))
    #     ].index)

    # # Add the new labeled flexible ordering events to the DataFrame
    # new_flex_df = pd.DataFrame(new_flexible_rows)
    # df = pd.concat([df, new_flex_df], ignore_index=True)

    print("🔁 Retry Loop Updates:")
    for case_id, updates in updated_cases.items():
        print(f"Trace {case_id}:")
        for pattern, label in updates:
            print(f" - Pattern {pattern} labeled as '{label}'")

    print("💾 Exporting labeled retry patterns to JSON...")
    output_json = "reports/retry_patterns_for_llm.json"
    with open(output_json, "w") as f:
        json.dump(retry_loops, f, indent=4)
    print(f"✅ Detected {len(retry_loops)} retry loop instances saved to {output_json}")

    print("📤 Saving fixed CSV and XES files...")
    if output_path:
        output_xes = output_path
        output_csv = os.path.splitext(output_path)[0] + ".csv"
        os.makedirs(os.path.dirname(output_xes) or ".", exist_ok=True)
    else:
        base, _ = os.path.splitext(input_path)
        output_csv = base + "_fixed.csv"
        output_xes = base + "_fixed.xes"

    log_df = dataframe_utils.convert_timestamp_columns_in_df(df)
    event_log = log_converter.apply(log_df)
    xes_exporter.apply(event_log, output_xes)
    from pm4py.objects.log.importer.xes import importer as xes_importer
    final_log = xes_importer.apply(output_xes)
    final_df = log_converter.apply(final_log, variant=log_converter.Variants.TO_DATA_FRAME)
    final_df.to_csv(output_csv, index=False)
    print(f"✅ Cleaned data exported to: {output_csv} and {output_xes}")

if __name__ == "__main__":
    main()
