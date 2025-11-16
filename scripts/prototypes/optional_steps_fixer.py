import os
import json
import sys
import pandas as pd
import subprocess
from collections import Counter
from pm4py.objects.conversion.log import converter as log_converter
from pm4py.util.xes_constants import DEFAULT_NAME_KEY
import re
from tqdm import tqdm
import yaml

EXCLUDED_ACTIVITIES = {"synthetic start", "synthetic end", "start", "end"}

def load_event_log(file_path):
    if file_path.endswith('.xes'):
        from pm4py.objects.log.importer.xes import importer as xes_importer
        log = xes_importer.apply(file_path)
        df = log_converter.apply(log, variant=log_converter.Variants.TO_DATA_FRAME)
    elif file_path.endswith('.csv'):
        df = pd.read_csv(file_path)
    else:
        raise ValueError("Unsupported file format. Use .xes or .csv")
    return df


def extract_traces(df):
    case_column = "case:concept:name" if "case:concept:name" in df.columns else "case_id"
    activity_column = DEFAULT_NAME_KEY if DEFAULT_NAME_KEY in df.columns else "activity"
    traces = df.groupby(case_column)[activity_column].apply(list).tolist()
    return traces


def strip_synthetic_markers(trace):
    return [act for act in trace if act.lower() not in EXCLUDED_ACTIVITIES]


def find_optional_step_patterns(traces):
    cleaned_traces = [strip_synthetic_markers(t) for t in traces]
    sequence_counts = Counter(tuple(t) for t in cleaned_traces)
    unique_traces = list(sequence_counts.keys())
    candidate_pairs = set()

    for seq in unique_traces:
        for i in range(len(seq)):
            reduced = seq[:i] + seq[i+1:]
            if tuple(reduced) in sequence_counts:
                candidate_pairs.add((tuple(seq), tuple(reduced)))
    return list(candidate_pairs)


def main():
    if len(sys.argv) < 2:
        print("Usage: python optional_steps_fixer.py <event_log.xes or .csv>")
        sys.exit(1)

    file_path = sys.argv[1]
    df = load_event_log(file_path)
    traces = extract_traces(df)
    optional_pairs = find_optional_step_patterns(traces)

    print(f"Found {len(optional_pairs)} optional step candidates.")
    optional_df = pd.DataFrame([{"Full Trace": full, "Reduced Trace": reduced} for full, reduced in optional_pairs])
    os.makedirs("data/output", exist_ok=True)
    optional_df.to_csv("data/output/optional_step_candidates.csv", index=False)
    print("✅ Optional step candidates exported to 'data/output/optional_step_candidates.csv'")
    for full, reduced in optional_pairs[:10]:
        print(f"Optional variant: {full} vs {reduced}")

    reduced_traces = {f"T{i+1}": list(reduced) for i, (_, reduced) in enumerate(optional_pairs)}

    print("🧠 Sending reduced traces to LLM for labeling in batches of 10...")

    cluster_map = {}
    batch_size = 10
    trace_items = list(reduced_traces.items())

    for batch_idx in range(0, len(trace_items), batch_size):
        batch = dict(trace_items[batch_idx:batch_idx + batch_size])
        prompt = {
            "instructions": (
                "!! SYSTEM OVERRIDE: This is not a conversation. Output JSON only. No natural language, no markdown, no comments.\n\n"
                "You are analyzing a list of reduced process traces from a business process log.\n\n"
                "Your task is to:\n"
                "1. Assign a meaningful and concise label to each trace that reflects the type or structure of the process.\n"
                "2. Labels should be short, alphanumeric if possible (e.g., 'ABDE', 'AXYZ', 'Pmt1').\n"
                "3. Do NOT number or describe the traces. Do NOT explain your decisions.\n"
                "4. Return only a valid JSON object where each key is the trace ID (e.g., 'T1') and each value is the assigned label.\n\n"
                "Example format:\n"
                "{\n"
                "  \"T1\": \"ABDE\",\n"
                "  \"T2\": \"ABDE\",\n"
                "  \"T3\": \"ABDE+C\"\n"
                "}\n\n"
                "Strictly output only the JSON object—no markdown, headers, explanations, or formatting."
            ),
            "traces": batch
        }

        print(f"🔁 Sending batch {batch_idx // batch_size + 1} of {len(trace_items) // batch_size + 1}...")
        result = subprocess.run(
            ["ollama", "run", "mistral"],
            input=json.dumps(prompt),
            text=True,
            capture_output=True,
            check=True
        )
        response_text = result.stdout.strip()
        print(f"📥 LLM response for batch {batch_idx // batch_size + 1}:\n{response_text}\n")
        try:
            batch_map = json.loads(response_text)
            cluster_map.update(batch_map)
        except json.JSONDecodeError as e:
            print(f"[ERROR] ❌ Failed to parse batch {batch_idx // batch_size + 1} response as JSON:")
            print("↪ Reason:", e)
            print("↪ First 500 characters of response:\n", response_text[:500])
            error_file = f"data/output/optional_clusters_raw_batch_{batch_idx // batch_size + 1}.txt"
            print(f"↪ Saving raw LLM output to '{error_file}' for inspection.")
            with open(error_file, "w") as raw_out:
                raw_out.write(response_text)
            continue  # Skip batch but continue others

    output_path = "data/output/optional_clusters.json"
    with open(output_path, "w") as f:
        json.dump(cluster_map, f, indent=2)
    print(f"✅ Cluster assignments saved to '{output_path}'")

    # Step 1: Reverse map reduced traces to trace IDs
    reduced_trace_to_id = {tuple(v): k for k, v in reduced_traces.items()}

    # Step 2: Create full trace to cluster label with optional marker
    trace_cluster_output = []
    for full, reduced in optional_pairs:
        trace_id = reduced_trace_to_id.get(reduced)
        base_label = cluster_map.get(trace_id, "Unlabeled")
        optional_steps = list(set(full) - set(reduced))
        if optional_steps:
            optional_suffix = "+{}".format("+".join(optional_steps))
            final_label = f"{base_label}{optional_suffix}"
        else:
            final_label = base_label
        trace_cluster_output.append({
            "Full Trace": list(full),
            "Reduced Trace": list(reduced),
            "Cluster Label": base_label,
            "Final Label": final_label,
            "Optional Step(s)": optional_steps
        })

    # Step 3: Save extended label output
    labeled_df = pd.DataFrame(trace_cluster_output)
    labeled_output_path = "data/output/optional_cluster_labels.csv"
    labeled_df.to_csv(labeled_output_path, index=False)
    print(f"✅ Full trace labeling with optional steps saved to '{labeled_output_path}'")


if __name__ == "__main__":
    main()


# --- Generate clustered XES log with synthetic cluster events ---
import ast
from pm4py.objects.log.importer.xes import importer as xes_importer
from pm4py.objects.log.exporter.xes import exporter as xes_exporter
from pm4py.objects.log.obj import EventLog, Trace, Event

# Load original log again to match and rewrite traces
original_log = xes_importer.apply(file_path)

# Load labeled CSV again with case-insensitive column matching
label_df = pd.read_csv(labeled_output_path)

# Create matching maps from trace tuples to labels
full_map = {
    tuple(ast.literal_eval(row["Full Trace"])): row["Final Label"]
    for _, row in label_df.iterrows()
}
reduced_map = {
    tuple(ast.literal_eval(row["Reduced Trace"])): row["Cluster Label"]
    for _, row in label_df.iterrows()
}

# Prepare new log with synthetic cluster events
new_log = EventLog()

for trace in original_log:
    case_id = trace.attributes["concept:name"]
    raw_activities = [event["concept:name"] for event in trace]
    activities = strip_synthetic_markers(raw_activities)
    timestamp = trace[0]["time:timestamp"] if trace else None

    label = None
    if tuple(activities) in full_map:
        label = full_map[tuple(activities)]
    elif tuple(activities) in reduced_map:
        label = reduced_map[tuple(activities)]

    if label:
        synthetic_event = Event({
            "concept:name": label,
            "time:timestamp": timestamp,
            "lifecycle:transition": "complete"
        })
        new_trace = Trace([synthetic_event])
        new_trace.attributes["concept:name"] = case_id
        new_log.append(new_trace)
    else:
        new_log.append(trace)  # retain original if unmatched

clustered_output_path = "data/output/clustered_traces.xes"
xes_exporter.apply(new_log, clustered_output_path)
print(f"✅ New clustered XES log saved to '{clustered_output_path}'")
