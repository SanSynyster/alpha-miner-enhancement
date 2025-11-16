import os
import sys
import json
import pandas as pd
from tqdm import tqdm
from pm4py.objects.log.importer.xes import importer as xes_importer
from pm4py.objects.log.exporter.xes import exporter as xes_exporter
from pm4py.objects.conversion.log import converter as log_converter
from pm4py.objects.log.util import dataframe_utils
from collections import Counter, defaultdict
import difflib
import subprocess
import re

def detect_flexible_ordering(log):
    flexible_pairs = []
    for trace in tqdm(log, desc="🔄 Scanning for Flexible Orderings"):
        seen = set()
        excluded_keywords = {"Synthetic Start", "Synthetic End", "Start", "End", "start", "end"}
        filtered_trace = [
            event for event in trace 
            if (name := event.get("concept:name", "").strip()) not in excluded_keywords and name.lower() not in {k.lower() for k in excluded_keywords}
            and event.get("lifecycle:transition", "").lower() not in {"start", "end"}
        ]
        for i in range(len(filtered_trace)):
            for j in range(i + 1, len(filtered_trace)):
                pair = (filtered_trace[i]['concept:name'], filtered_trace[j]['concept:name'])
                if (pair[1], pair[0]) in seen:
                    flexible_pairs.append(tuple(sorted(pair)))
                seen.add(pair)
    return flexible_pairs

def cluster_flexible_orderings(pairs, threshold=1):
    counter = Counter(set(pairs))
    filtered = {pair: count for pair, count in counter.items() if count >= threshold}

    groups = []
    used = set()
    pair_labels = {}

    for pair in filtered:
        if pair in used:
            continue
        group = [pair]
        used.add(pair)
        for other in filtered:
            if other not in used:
                ratio = difflib.SequenceMatcher(None, " ".join(pair), " ".join(other)).ratio()
                if ratio > 0.8:
                    group.append(other)
                    used.add(other)
        groups.append(group)
    return groups

def extract_json_block(text):
    # Remove markdown and comments
    text = re.sub(r"```json|```", "", text)
    text = "\n".join(line for line in text.splitlines() if not line.strip().startswith("//"))
    # Remove trailing commas in JSON objects or arrays
    text = re.sub(r",\s*([\]}])", r"\1", text)
    # Try to locate JSON array start
    match = re.search(r"(\[\s*{.*}\s*\])", text, re.DOTALL)
    return match.group(1) if match else text.strip()

def query_llm_for_labels(groups):
    prompt = "Label each of the following activity pairs in the format:\nActivity A | Activity B: Descriptive label\nRespond with one per line.\n"
    for group in groups:
        a, b = group[0]
        prompt += f"{a} | {b}\n"
    print(f"📤 LLM Prompt (batch size = {len(groups)}):\n{prompt[:1000]}...")  # truncated preview
    result = subprocess.run(["ollama", "run", "mistral"], input=prompt, capture_output=True, text=True)

    try:
        raw = result.stdout.strip() if result.stdout else ""
        lines = raw.strip().splitlines()
        if not lines:
            print("⚠️ No response lines received, retrying once...")
            retry_result = subprocess.run(["ollama", "run", "mistral"], input=prompt, capture_output=True, text=True)
            raw = retry_result.stdout.strip()
            lines = raw.strip().splitlines()
        response = {}
        for line in lines:
            match = re.match(r"^\s*(.*?)\s*\|\s*(.*?):\s*(.*)", line)
            if match:
                a, b, label = match.group(1).strip(), match.group(2).strip(), match.group(3).strip()
                key = " | ".join(sorted([a, b]))
                response[key] = label
        print(f"✅ Parsed {len(response)} flexible ordering labels from LLM response")
        return response

    except Exception as e:
        print("⚠️ Failed to parse LLM output:", e)
        print(f"⚠️ LLM failed to parse output for {len(groups)} clusters")
        print("Raw response:", result.stdout[:500])
        return {}

def main():
    if len(sys.argv) < 2:
        print("Usage: python flexible_ordering_fixer.py <input_log.xes>")
        sys.exit(1)

    input_path = sys.argv[1]
    print(f"📄 Input file: {input_path}")
    batch_counter = 0

    # Load XES log
    log = xes_importer.apply(input_path)
    print(f"📂 Loaded log with {len(log)} traces")

    # Detect flexible orderings
    aggregated_pairs = detect_flexible_ordering(log)
    print(f"🔄 Detected {len(aggregated_pairs)} flexible orderings")
    groups = cluster_flexible_orderings(aggregated_pairs)
    print(f"🧠 Grouped into {len(groups)} clusters for LLM")
    print(f"📦 Sending batch #{batch_counter + 1} with {len(groups)} clusters to LLM...")
    batch_counter += 1
    labels = {k: v for k, v in query_llm_for_labels(groups).items() if v}
    print("🧠 LLM Label Output:")
    for k, v in labels.items():
        print(f" - {k}: {v}")

    # Track all merged pairs to prevent sending LLM-labeled strings as activity names
    merged_pairs = set(labels.keys())
    merged_activities = {label for label in labels.values()}

    # Replace flexible pairs in traces
    replacement_count = 0
    for idx, trace in enumerate(log):
        events = list(trace)
        i = 0
        while i < len(events) - 1:
            a1 = events[i]['concept:name']
            a2 = events[i + 1]['concept:name']
            key_ab = f"{a1} | {a2}"
            key_ba = f"{a2} | {a1}"
            if key_ab in labels or key_ba in labels:
                label = labels.get(key_ab, labels.get(key_ba))
                replacement_event = {
                    "concept:name": label,
                    "time:timestamp": min(events[i]["time:timestamp"], events[i + 1]["time:timestamp"]),
                    "lifecycle:transition": "complete",
                    "source:llm": True
                }
                events[i:i+2] = [replacement_event]
                replacement_count += 1
            else:
                i += 1
        # Reassign the modified trace
        log[idx]._list = events

    print(f"🔄 Replaced {replacement_count} flexible order patterns with clustered labels")

    # Export to XES and CSV
    output_path_base = os.path.splitext(input_path)[0] + "_flexfixed"
    xes_exporter.apply(log, output_path_base + ".xes")
    df = log_converter.apply(log, variant=log_converter.Variants.TO_DATA_FRAME)
    df = dataframe_utils.convert_timestamp_columns_in_df(df)
    df.to_csv(output_path_base + ".csv", index=False)

    # Additional check for stricter residual flexible orderings
    df = log_converter.apply(log, variant=log_converter.Variants.TO_DATA_FRAME)
    df = dataframe_utils.convert_timestamp_columns_in_df(df)
    residual_pairs = detect_remaining_flexible_orderings_strict(df, merged_activities=merged_activities)
    print(f"🕵️ Stricter detection found {len(residual_pairs)} residual flexible orderings")
    if residual_pairs:
        for p in residual_pairs[:10]:
            print(" -", p)

    if residual_pairs:
        residual_pairs = [p for p in residual_pairs if " | ".join(p) not in merged_pairs]
        print("🔁 Clustering residual flexible pairs before sending to LLM...")
        residual_groups = cluster_flexible_orderings(residual_pairs)
        print(f"🧠 Grouped residuals into {len(residual_groups)} clusters for LLM")
        print(f"📦 Sending batch #{batch_counter + 1} with {len(residual_groups)} clusters to LLM...")
        batch_counter += 1
        residual_labels = query_llm_for_labels(residual_groups)
        if residual_labels:
            print("🧠 Residual Cluster Labels:")
            for k, v in residual_labels.items():
                print(f" - {k}: {v}")
        else:
            print("⚠️ No residual labels returned. Possibly a parsing error.")
    print(f"✅ Fixed log saved to {output_path_base}.xes and .csv")

def detect_remaining_flexible_orderings_strict(df, case_col="case:concept:name", activity_col="concept:name", merged_activities=None):
    flexible_pairs = set()
    grouped = df.groupby(case_col)

    for _, group in grouped:
        trace = group[activity_col].tolist()
        clean_trace = [act for act in trace if "Synthetic" not in act and act not in merged_activities]
        for i in range(len(clean_trace) - 1):
            for j in range(i + 2, len(clean_trace)):
                if clean_trace[i] != clean_trace[j]:
                    pair = tuple(sorted((clean_trace[i], clean_trace[j])))
                    flexible_pairs.add(pair)
    return list(flexible_pairs)

if __name__ == "__main__":
    main()
