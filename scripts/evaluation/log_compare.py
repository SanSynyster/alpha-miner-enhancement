import pandas as pd
from pm4py.algo.discovery.dfg.variants import native as dfg_factory
from pm4py.visualization.dfg import visualizer as dfg_visualizer
from pm4py.visualization.dotted_chart import visualizer as dotted_chart_visualizer
import sys
import csv
import os
from pm4py.objects.log.importer.xes import importer as xes_importer
from pm4py.statistics.traces.generic.log.case_statistics import get_cases_description
from pm4py.statistics.attributes.log import get as attributes_get
from pm4py.algo.filtering.log.variants import variants_filter
from pm4py.algo.filtering.log.variants.variants_filter import get_variants
from tabulate import tabulate

def extract_log_stats(log, label):
    num_traces = len(log)
    total_events = sum(len(trace) for trace in log)
    activities = attributes_get.get_attribute_values(log, "concept:name")
    num_unique_activities = len(activities)
    
    case_stats = get_cases_description(log)
    case_lengths = [v["caseDuration"] for v in case_stats.values()]
    avg_length = sum(case_lengths) / len(case_lengths)
    std_dev_length = (sum((l - avg_length) ** 2 for l in case_lengths) / len(case_lengths)) ** 0.5
    max_length = max(case_lengths)
    min_length = min(case_lengths)
    
    variant_map = get_variants(log)
    num_variants = len(variant_map)
    top_5_variant_coverage = sum([len(v) for k, v in sorted(variant_map.items(), key=lambda x: len(x[1]), reverse=True)[:5]]) / num_traces * 100

    # --- Additional metrics ---
    from pm4py.statistics.traces.generic.log import case_statistics
    from pm4py.statistics.start_activities.log import get as start_activities_get
    from pm4py.statistics.end_activities.log import get as end_activities_get
    from pm4py.algo.filtering.log.attributes import attributes_filter
    from pm4py.statistics.variants.log import get as variants_get
    from collections import Counter
    import math

    durations = [v["caseDuration"] for v in case_stats.values()]
    durations_sorted = sorted(durations)
    q1 = durations_sorted[int(len(durations_sorted) * 0.25)] if durations_sorted else 0
    q3 = durations_sorted[int(len(durations_sorted) * 0.75)] if durations_sorted else 0
    median = durations_sorted[int(len(durations_sorted) * 0.5)] if durations_sorted else 0

    zero_duration_cases = sum(1 for d in durations if d == 0)

    variant_lengths = [len(trace) for var, traces in variant_map.items() for trace in traces]
    avg_variant_length = round(sum(variant_lengths) / len(variant_lengths), 2) if variant_lengths else 0

    variant_counts = [len(v) for v in variant_map.values()]
    total_variants = sum(variant_counts)
    entropy = -sum((cnt / total_variants) * math.log2(cnt / total_variants) for cnt in variant_counts) if total_variants else 0

    activity_counts = list(activities.values())
    total_acts = sum(activity_counts)
    activity_entropy = -sum((cnt / total_acts) * math.log2(cnt / total_acts) for cnt in activity_counts) if total_acts else 0

    resources = attributes_get.get_attribute_values(log, "org:resource") if any("org:resource" in e for t in log for e in t) else {}
    num_resources = len(resources)
    top_resource = max(resources.items(), key=lambda x: x[1])[0] if resources else None

    missing_ts = sum(1 for trace in log for event in trace if "time:timestamp" not in event or not event["time:timestamp"])
    total_events = sum(len(trace) for trace in log)
    percent_missing_ts = round((missing_ts / total_events) * 100, 2) if total_events else 0

    repeated_event_traces = sum(1 for trace in log if len(trace) != len(set(e["concept:name"] for e in trace)))

    start_activities = start_activities_get.get_start_activities(log)
    end_activities = end_activities_get.get_end_activities(log)
    most_common_start = max(start_activities.items(), key=lambda x: x[1])[0] if start_activities else None
    most_common_end = max(end_activities.items(), key=lambda x: x[1])[0] if end_activities else None

    return [
        label,
        num_traces,
        total_events,
        num_unique_activities,
        round(avg_length, 2),
        round(std_dev_length, 2),
        min_length,
        max_length,
        num_variants,
        round(top_5_variant_coverage, 2),
        avg_variant_length,
        round(median, 2),
        round(q1, 2),
        round(q3, 2),
        round(entropy, 2),
        round(activity_entropy, 2),
        round(avg_length, 2),  # average case duration again
        round(max_length - min_length, 2),  # throughput time range
        zero_duration_cases,
        num_resources,
        top_resource,
        percent_missing_ts,
        repeated_event_traces,
        len(start_activities),
        len(end_activities),
        most_common_start,
        most_common_end
    ]

def generate_gantt_chart(log, label, output_dir):
    import matplotlib.pyplot as plt
    import matplotlib.dates as mdates
    import os

    fig, ax = plt.subplots(figsize=(12, 8))
    yticks = []
    yticklabels = []
    idx = 0

    for case in log:
        start_times = []
        activities = []
        for event in case:
            if "time:timestamp" in event and "concept:name" in event:
                start_times.append(event["time:timestamp"])
                activities.append(event["concept:name"])
        if not start_times:
            continue
        ax.scatter(start_times, [idx]*len(start_times), label=f"Case {idx}", alpha=0.6, s=20)
        yticks.append(idx)
        yticklabels.append(f"Trace {idx}")
        idx += 1

    ax.set_title(f"Gantt-style Dotted Chart: {label}")
    ax.set_xlabel("Time")
    ax.set_ylabel("Traces")
    ax.set_yticks(yticks[::max(1, len(yticks)//20)])
    ax.set_yticklabels(yticklabels[::max(1, len(yticks)//20)])
    ax.xaxis.set_major_locator(mdates.AutoDateLocator())
    ax.xaxis.set_major_formatter(mdates.DateFormatter('%Y-%m-%d\n%H:%M'))

    plt.xticks(rotation=45)
    plt.tight_layout()
    output_path = os.path.join(output_dir, f"gantt_dotted_chart_{label.lower()}.png")
    plt.savefig(output_path)
    plt.close()
    print(f"Saved Gantt-style Dotted Chart visualization for {label} at {output_path}")

def main(log_paths):
    labels = ["Raw", "Cleaned", "Clustered", "AlphaOptimised"]
    stats = []

    for i, path in enumerate(log_paths):
        label = labels[i] if i < len(labels) else f"Version{i+1}"
        log = xes_importer.apply(path)
        stats.append(extract_log_stats(log, label))

    headers = [
        "Log",
        "# Traces",
        "# Events",
        "# Unique Activities",
        "Avg Events/Case",
        "Std Dev (Trace Length)",
        "Min Length",
        "Max Length",
        "# Variants",
        "Top 5 Variant Coverage (%)",
        "Avg Variant Length",
        "Median Case Duration",
        "Q1 Case Duration",
        "Q3 Case Duration",
        "Variant Entropy",
        "Activity Entropy",
        "Avg Case Duration",
        "Throughput Range",
        "# Zero Duration Cases",
        "# Unique Resources",
        "Most Frequent Resource",
        "% Events Missing Timestamp",
        "# Traces With Repeats",
        "# Start Activities",
        "# End Activities",
        "Most Common Start",
        "Most Common End"
    ]

    print(tabulate(stats, headers=headers, tablefmt="grid"))

    # Prepare output filenames using input log names
    raw_name = os.path.splitext(os.path.basename(log_paths[0]))[0]
    cleaned_name = os.path.splitext(os.path.basename(log_paths[1]))[0]
    clustered_name = os.path.splitext(os.path.basename(log_paths[2]))[0]
    suffix = f"{raw_name}__{cleaned_name}__{clustered_name}"

    # Export results to CSV
    base_name = os.path.splitext(os.path.basename(log_paths[0]))[0]
    output_dir = f"evaluation/logs/{base_name}"
    os.makedirs(output_dir, exist_ok=True)

    output_csv = os.path.join(output_dir, f"log_comparison_results__{suffix}.csv")
    with open(output_csv, mode="w", newline="") as file:
        writer = csv.writer(file)
        writer.writerow(headers)
        writer.writerows(stats)
        # Add explanation row
        explanations = [
            "The name/label given to the log (e.g., Raw, Cleaned, Clustered)",
            "The total number of process instances (also known as traces or cases) in the log",
            "The total number of events recorded in the entire log",
            "The number of unique activity names (based on the 'concept:name' attribute)",
            "The average number of events per case (calculated as total events divided by number of traces)",
            "Standard deviation in the number of events per case, showing how much variation exists in trace lengths",
            "The shortest case duration (in seconds) found in the log",
            "The longest case duration (in seconds) found in the log",
            "The total number of distinct variants (unique sequences of events across cases)",
            "The percentage of all traces that are captured by the five most frequent variants",
            "Average length of traces grouped by their variant type (in number of events)",
            "The median value (middle point) of case durations in seconds",
            "The first quartile (25th percentile) value of case durations",
            "The third quartile (75th percentile) value of case durations",
            "Shannon entropy of the distribution of variants; higher means more variant diversity",
            "Shannon entropy of activity label occurrences; higher means more activity distribution diversity",
            "Average case duration again (for comparison across metrics)",
            "The difference between the maximum and minimum case durations (in seconds)",
            "The number of cases that had a start and end timestamp that are identical",
            "The number of unique 'org:resource' values found in the log",
            "The resource who performed the most events in the log",
            "The percentage of events that are missing a 'time:timestamp' attribute or have it in an invalid format",
            "Number of traces where at least one activity was repeated within the same trace",
            "Number of distinct activities that appeared as the first event in traces",
            "Number of distinct activities that appeared as the last event in traces",
            "The most frequent starting activity in the log",
            "The most frequent ending activity in the log"
        ]
        writer.writerow([])
        writer.writerow(["-- Column Explanations --"])
        writer.writerow(explanations)
    print(f"\nResults exported to {output_csv}")

    # (Removed DFG and chart visualization and DFG comparison/export logic)

def compare_event_labels_csv(csv1, csv2, name1, name2, output_dir):
    df1 = pd.read_csv(csv1)
    df2 = pd.read_csv(csv2)
    set1 = set(df1["event"])
    set2 = set(df2["event"])
    added = set2 - set1
    removed = set1 - set2

    diff_output = os.path.join(output_dir, f"event_diff__{name1}__{name2}.txt")
    with open(diff_output, "w") as f:
        f.write(f"Event label differences: {name1} vs {name2}\n\n")
        f.write(f"Added in {name2}:\n{added}\n\n")
        f.write(f"Removed from {name1}:\n{removed}\n")
    print(f"Saved event label comparison ({name1} vs {name2}) to {diff_output}")


def extract_dfg(log):
    from pm4py.algo.discovery.dfg import algorithm as dfg_factory
    return dfg_factory.apply(log)

def compare_dfgs(dfg1, dfg2, dfg3, labels=["Raw", "Cleaned", "Clustered"]):
    import pandas as pd

    all_edges = set(dfg1.keys()).union(set(dfg2.keys())).union(set(dfg3.keys()))
    rows = []

    for edge in sorted(all_edges):
        freq1 = dfg1.get(edge, 0)
        freq2 = dfg2.get(edge, 0)
        freq3 = dfg3.get(edge, 0)

        # Absolute and percentage changes
        abs_raw_cleaned = freq2 - freq1
        abs_cleaned_clustered = freq3 - freq2
        pct_raw_cleaned = round(((freq2 - freq1) / freq1) * 100, 2) if freq1 else (100.0 if freq2 > 0 else 0.0)
        pct_cleaned_clustered = round(((freq3 - freq2) / freq2) * 100, 2) if freq2 else (100.0 if freq3 > 0 else 0.0)

        # Change type logic
        if freq1 == 0 and freq2 > 0:
            change_type = "New in Cleaned"
        elif freq2 == 0 and freq1 > 0:
            change_type = "Removed in Cleaned"
        elif freq2 > freq1:
            change_type = "Increased"
        elif freq2 < freq1:
            change_type = "Decreased"
        elif freq1 == freq2 and freq1 > 0:
            change_type = "Unchanged"
        elif freq1 == 0 and freq2 == 0 and freq3 > 0:
            change_type = "New in Clustered"
        elif freq1 > 0 and freq2 == 0 and freq3 == 0:
            change_type = "Removed"
        else:
            change_type = "Unchanged"

        rows.append({
            "Source": edge[0],
            "Target": edge[1],
            f"{labels[0]} Frequency": freq1,
            f"{labels[1]} Frequency": freq2,
            f"{labels[2]} Frequency": freq3,
            "Raw to Cleaned (%)": pct_raw_cleaned,
            "Cleaned to Clustered (%)": pct_cleaned_clustered,
            "Change Type": change_type
        })

    df = pd.DataFrame(rows)
    # Sort by descending absolute change from Raw to Clustered (i.e., abs(freq3 - freq1))
    df["AbsChangeRawClustered"] = (df[f"{labels[2]} Frequency"] - df[f"{labels[0]} Frequency"]).abs()
    df.sort_values(by="AbsChangeRawClustered", ascending=False, inplace=True)
    df.drop(columns=["AbsChangeRawClustered"], inplace=True)
    return df


if __name__ == "__main__":
    if len(sys.argv) != 2:
        print("Usage: python log_compare.py path/to/raw_log.xes")
        sys.exit(1)

    raw_path = sys.argv[1]
    base_name = os.path.splitext(os.path.basename(raw_path))[0]

    logs = [
        raw_path,
        f"data/processed/{base_name}_cleaned.xes",
        f"data/processed/{base_name}_cleaned_clustered_subclustered.xes",
        f"data/processed/{base_name}_cleaned_fixed_optional_removed_normalized.xes"
    ]

    for log in logs:
        if not os.path.exists(log):
            print(f"❌ Required file not found: {log}")
            sys.exit(1)

    main(logs)

    # Optional: CSV event label comparisons
    csv_raw = "raw.csv"
    csv_cleaned = "cleaned.csv"
    csv_clustered = "clustered.csv"
    # Use previously defined base_name from earlier
    output_dir = f"evaluation/logs/{base_name}"
    os.makedirs(output_dir, exist_ok=True)
    if all(os.path.exists(f) for f in [csv_raw, csv_cleaned, csv_clustered]):
        compare_event_labels_csv(csv_raw, csv_cleaned, "raw", "cleaned", output_dir)
        compare_event_labels_csv(csv_cleaned, csv_clustered, "cleaned", "clustered", output_dir)


# Gantt/heatmap-style chart for dotted chart data
def generate_gantt_chart(log, label, output_dir):
    import matplotlib.pyplot as plt
    import matplotlib.dates as mdates
    import os

    fig, ax = plt.subplots(figsize=(12, 8))
    yticks = []
    yticklabels = []
    idx = 0

    for case in log:
        start_times = []
        activities = []
        for event in case:
            if "time:timestamp" in event and "concept:name" in event:
                start_times.append(event["time:timestamp"])
                activities.append(event["concept:name"])
        if not start_times:
            continue
        ax.scatter(start_times, [idx]*len(start_times), label=f"Case {idx}", alpha=0.6, s=20)
        yticks.append(idx)
        yticklabels.append(f"Trace {idx}")
        idx += 1

    ax.set_title(f"Gantt-style Dotted Chart: {label}")
    ax.set_xlabel("Time")
    ax.set_ylabel("Traces")
    ax.set_yticks(yticks[::max(1, len(yticks)//20)])
    ax.set_yticklabels(yticklabels[::max(1, len(yticks)//20)])
    ax.xaxis.set_major_locator(mdates.AutoDateLocator())
    ax.xaxis.set_major_formatter(mdates.DateFormatter('%Y-%m-%d\n%H:%M'))

    plt.xticks(rotation=45)
    plt.tight_layout()
    output_path = os.path.join(output_dir, f"gantt_dotted_chart_{label.lower()}.png")
    plt.savefig(output_path)
    plt.close()
    print(f"Saved Gantt-style Dotted Chart visualization for {label} at {output_path}")