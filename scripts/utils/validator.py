import os
import csv
import sys
import argparse
import pandas as pd
from pm4py.objects.petri_net.importer import importer as pnml_importer
from pm4py.objects.log.importer.xes import importer as xes_importer
from pm4py.objects.conversion.log import converter as log_converter
from tqdm import tqdm

parser = argparse.ArgumentParser(description="Validate Petri net and XES log")
parser.add_argument("petri_net_file", help="Path to the PNML Petri net file")
parser.add_argument("xes_log_file", help="Path to the XES event log file")
parser.add_argument("--output", default="reports/bad_traces", help="Directory to save analysis outputs")
args = parser.parse_args()

petri_net_path = args.petri_net_file
xes_log_path = args.xes_log_file
output_dir = args.output
os.makedirs(output_dir, exist_ok=True)
base_name = os.path.splitext(os.path.basename(xes_log_path))[0]

log = xes_importer.apply(xes_log_path)

# Check for synthetic activities in the log
contains_synthetic_start = any("Synthetic Start" in [e["concept:name"] for e in trace] for trace in log)
contains_synthetic_end = any("Synthetic End" in [e["concept:name"] for e in trace] for trace in log)

net, im, fm = pnml_importer.apply(petri_net_path)
petri_transitions = sorted([t.label for t in net.transitions if t.label is not None])

print(f"📂 Using Petri net: {petri_net_path}")
print(f"📂 Using event log: {xes_log_path}")

event_activities = sorted({event["concept:name"] for trace in log for event in trace})

# Compare
print("[Petri Net Transitions]")
print(petri_transitions)
print("\n[Event Log Activities]")
print(event_activities)

# Optional: find mismatches
print("\n[Mismatches - Activities not in Petri Net]")
for act in sorted(set(event_activities) - set(petri_transitions)):
    print(f"- {act}")

print("\n[Mismatches - Transitions not in Log]")
for trans in sorted(set(petri_transitions) - set(event_activities)):
    print(f"- {trans}")

if "Synthetic Start" in event_activities and "Synthetic Start" not in petri_transitions:
    print("\n⚠️ Warning: 'Synthetic Start' is present in the event log but missing from the Petri net.")
    print("Consider re-generating the Petri net with synthetic events included as start transitions.")

if "Synthetic End" in event_activities and "Synthetic End" not in petri_transitions:
    print("\n⚠️ Warning: 'Synthetic End' is present in the event log but missing from the Petri net.")
    print("Consider re-generating the Petri net with synthetic events included as end transitions.")

from pm4py.algo.conformance.tokenreplay import algorithm as token_replay

print("\n[Token-Based Conformance Checking]")

# Run token-based replay
replayed_traces = token_replay.apply(log, net, im, fm)

# Calculate and print average fitness
fitness_values = [trace["trace_fitness"] for trace in replayed_traces if "trace_fitness" in trace]
if fitness_values:
    avg_fitness = sum(fitness_values) / len(fitness_values)
    print(f"Average Fitness: {avg_fitness:.4f}")
    
    # Fitness summary classification
    if avg_fitness > 0.9:
        print("✅ Excellent model fitness")
    elif avg_fitness > 0.7:
        print("⚠️ Acceptable, but room for improvement")
    else:
        print("❌ Poor fitness — model may need review")
else:
    print("No valid trace fitness values found.")

# Root Cause Analysis for Low Fitness Traces (Token-Based)
from collections import defaultdict, Counter

print("\n[Root Cause Analysis for Low Fitness Traces]")

low_fitness_traces = [
    (trace, replay) for trace, replay in zip(log, replayed_traces)
    if replay.get("trace_fitness", 1.0) < 0.8
]

trace_causes = defaultdict(set)

for trace, replay in tqdm(low_fitness_traces, desc="🔍 Analyzing root causes"):
    problems = replay.get("transitions_with_problems", [])
    trace_id = trace.attributes.get("case:concept:name", "unknown")

    if not problems:
        trace_causes[trace_id].add("Unknown")
        continue

    for p in problems:
        label = getattr(p, "label", "")
        if not label:
            continue
        if "Skipped" in label or "Missing" in label:
            trace_causes[trace_id].add("Optional Branching")
        elif replay.get("missing_tokens", 0) > 0 and replay.get("remaining_tokens", 0) > 0:
            trace_causes[trace_id].add("Structural Divergence")
        elif label in [e["concept:name"] for e in trace]:
            trace_causes[trace_id].add("Repetition")
        else:
            trace_causes[trace_id].add("Other")

flat_counter = Counter()
for causes in trace_causes.values():
    for cause in causes:
        flat_counter[cause] += 1

total_low_fitness_traces = len(trace_causes)
for cause, count in flat_counter.items():
    print(f"Percentage of low-fitness traces due to {cause}: {count / total_low_fitness_traces * 100:.2f}%")
if not flat_counter:
    print("No low-fitness trace causes could be identified.")

print("\n[Performance Analysis: Basic Case Statistics]")

from pm4py.statistics.traces.generic.pandas import case_statistics
from pm4py.statistics.start_activities.log import get as start_activities
from pm4py.statistics.end_activities.log import get as end_activities

# Convert to DataFrame
log_df = log_converter.apply(log, variant=log_converter.Variants.TO_DATA_FRAME)
log_df["trace_id"] = log_df["case:concept:name"]

log_df["time:timestamp"] = pd.to_datetime(log_df["time:timestamp"], errors="coerce")
# Compute case durations
log_df["case:duration"] = log_df.groupby("case:concept:name")["time:timestamp"].transform(lambda x: (x.max() - x.min()).total_seconds())
durations = case_statistics.get_all_case_durations(log_df)
avg_duration = sum(durations) / len(durations) if durations else 0
print(f"Average Case Duration: {avg_duration:.2f} seconds")

# Start/End activities
start_act = start_activities.get_start_activities(log)
end_act = end_activities.get_end_activities(log)

print("\nStart Activities:")
for act, freq in start_act.items():
    print(f"{act}: {freq}")

print("\nEnd Activities:")
for act, freq in end_act.items():
    print(f"{act}: {freq}")

# New conditional check for synthetic activities
from pm4py.statistics.start_activities.log import get as get_start_activities
from pm4py.statistics.end_activities.log import get as get_end_activities

log_stats_start = get_start_activities.get_start_activities(log)
log_stats_end = get_end_activities.get_end_activities(log)

synthetic_labels = {"Synthetic Start", "Synthetic End"}
used_activities = {t.label for t in net.transitions if t.label}

if synthetic_labels & set(log_stats_start) and "Synthetic Start" not in used_activities:
    print("⚠️ Synthetic Start found in log but missing in Petri net.")

if synthetic_labels & set(log_stats_end) and "Synthetic End" not in used_activities:
    print("⚠️ Synthetic End found in log but missing in Petri net.")

print("\n[Trace Variant Frequency Analysis]")
from collections import Counter

# Group events per case
from pm4py.objects.log.util import sorting
# Ensure all timestamps are in datetime format before sorting
for trace in log:
    for event in trace:
        if isinstance(event.get("time:timestamp"), str):
            try:
                event["time:timestamp"] = pd.to_datetime(event["time:timestamp"])
            except Exception:
                event["time:timestamp"] = None
sorted_log = sorting.sort_timestamp(log)

# Create variant key for each trace
variant_map = {}
for trace in sorted_log:
    trace_id = trace.attributes.get("case:concept:name", "unknown")
    variant = " -> ".join([event["concept:name"] for event in trace])
    variant_map[trace_id] = variant

# Count frequencies and build reverse map: variant -> trace_ids
from collections import defaultdict
variant_counter = defaultdict(int)
reverse_variant_map = defaultdict(list)
for tid, variant in variant_map.items():
    variant_counter[variant] += 1
    reverse_variant_map[variant].append(tid)

# Save variant statistics to CSV
variant_csv_path = os.path.join(output_dir, f"{base_name}_trace_variants.csv")
with open(variant_csv_path, mode="w", newline="") as f:
    writer = csv.writer(f)
    writer.writerow(["Variant", "Trace IDs"])
    for variant, freq in variant_counter.items():
        trace_ids = reverse_variant_map[variant]
        writer.writerow([variant, "; ".join(trace_ids)])

print(f"✅ Trace variant statistics saved to: {variant_csv_path}")

print("\n[Worst Performing Traces - Token Replay Fitness]")

# Run token-based replay again (or reuse if available)
from pm4py.algo.conformance.tokenreplay import algorithm as token_replay
replayed = token_replay.apply(log, net, im, fm)

# New definition for sorted_replays
sorted_replays = sorted(zip(log, replayed), key=lambda x: x[1].get("trace_fitness", 0))

# Commented out detailed trace logs
# for i, (trace, replay) in enumerate(sorted_replays[:5], 1):
#     print(f"\n--- Trace {i} ---")
#     print(f"Fitness: {replay.get('trace_fitness', 'N/A')}")
#     print("Trace Events:")
#     for event in trace:
#         print(f"- {event['concept:name']} at {event['time:timestamp']}")

print("\n[Token Diagnostics for Worst Performing Traces]")
# Save the worst performing traces to CSV
output_csv_path = os.path.join(output_dir, f"{base_name}_worst_traces_token_diagnostics.csv")

with open(output_csv_path, mode="w", newline="") as file:
    writer = csv.writer(file)
    writer.writerow([
        "Trace Identifier",
        "Fitness",
        "Missing Tokens",
        "Remaining Tokens",
        "Consumed Tokens",
        "Trace Events",
        "Root Cause(s)"
    ])

    for i, (trace, replay) in enumerate(sorted_replays, 1):
        fitness = replay.get("trace_fitness", "N/A")
        missing = replay.get("missing_tokens", "N/A")
        remaining = replay.get("remaining_tokens", "N/A")
        consumed = replay.get("consumed_tokens", "N/A")
        events = " -> ".join([event["concept:name"] for event in trace])
        trace_id = trace.attributes.get("case:concept:name", None)
        causes = trace_causes.get(trace_id, {"Unknown"})
        causes_str = ", ".join(sorted(causes))
        writer.writerow([trace_id, fitness, missing, remaining, consumed, events, causes_str])

print(f"\nSaved top 5 worst traces to: {output_csv_path}")

from pm4py.objects.log.obj import EventLog

bad_traces_log = EventLog()
for trace, _ in sorted_replays:
    bad_traces_log.append(trace)

from pm4py.objects.log.exporter.xes import exporter as xes_exporter
output_xes_path = os.path.join(output_dir, f"{base_name}_worst_traces.xes")
xes_exporter.apply(bad_traces_log, output_xes_path)
print("\nSaved top worst traces to: ", output_xes_path)

import matplotlib.pyplot as plt

# Histogram of fitness scores
plt.figure(figsize=(8, 4))
plt.hist(fitness_values, bins=20, color='skyblue', edgecolor='black')
plt.title("Trace Fitness Distribution")
plt.xlabel("Fitness")
plt.ylabel("Frequency")
plt.grid(True)
os.makedirs("reports/fitness_distribution", exist_ok=True)
histogram_path = f"reports/fitness_distribution/{base_name}_trace_fitness_histogram.png"
plt.savefig(histogram_path)
print(f"📊 Saved fitness distribution histogram to: {histogram_path}")