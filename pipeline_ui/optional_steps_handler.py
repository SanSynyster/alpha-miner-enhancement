#!/usr/bin/env python3
# This script identifies optional events in an event log.
# An event is considered optional if its removal results in a valid trace found elsewhere in the log.
import pandas as pd
from collections import Counter
from pm4py.objects.conversion.log import converter as log_converter
from pm4py.util.xes_constants import DEFAULT_NAME_KEY, DEFAULT_TIMESTAMP_KEY
from pm4py.objects.log.importer.xes import importer as xes_importer
from tqdm import tqdm

EXCLUDED_ACTIVITIES = {"synthetic start", "synthetic end", "start", "end"}

def strip_synthetic_markers(trace):
    return [act for act in trace if act.lower() not in EXCLUDED_ACTIVITIES]

def extract_traces(df):
    case_column = "case:concept:name" if "case:concept:name" in df.columns else "case_id"
    activity_column = DEFAULT_NAME_KEY if DEFAULT_NAME_KEY in df.columns else "activity"
    traces = df.groupby(case_column)[activity_column].apply(list).tolist()
    return traces

def find_optional_step_patterns(traces):
    # Remove known synthetic markers to focus on core activities
    cleaned_traces = [strip_synthetic_markers(t) for t in traces]
    sequence_counts = Counter(tuple(t) for t in cleaned_traces)
    unique_traces = list(sequence_counts.keys())
    candidate_pairs = set()

    for seq in unique_traces:
        for i in range(len(seq)):
            # Create a reduced version by removing one event
            reduced = seq[:i] + seq[i+1:]
            # If the reduced trace exists in the log, the removed event is optional
            if tuple(reduced) in sequence_counts:
                candidate_pairs.add((tuple(seq), tuple(reduced)))
    return list(candidate_pairs)

import sys
import os

def main():
    if len(sys.argv) < 2:
        print("Usage: python optional_steps_handler.py <path_to_log_file>")
        sys.exit(1)

    file_path = sys.argv[1]
    log = xes_importer.apply(file_path)
    df = log_converter.apply(log, variant=log_converter.Variants.TO_DATA_FRAME)
    traces = extract_traces(df)
    
    print("🔍 Searching for optional step patterns...")
    optional_pairs = find_optional_step_patterns(tqdm(traces, desc="Processing traces"))

    print(f"✅ Found {len(optional_pairs)} optional step candidates:\n")
    
    case_column = "case:concept:name" if "case:concept:name" in df.columns else "case_id"
    activity_column = DEFAULT_NAME_KEY if DEFAULT_NAME_KEY in df.columns else "activity"
    timestamp_column = DEFAULT_TIMESTAMP_KEY if DEFAULT_TIMESTAMP_KEY in df.columns else "time:timestamp"

    event_logs = df[[case_column, activity_column, timestamp_column]]

    for full, reduced in tqdm(optional_pairs, desc="Logging optional events"):
        full_set = Counter(full)
        reduced_set = Counter(reduced)
        diff_event = list((full_set - reduced_set).elements())

        if not diff_event:
            continue

        optional_event = diff_event[0]  # assume only one difference for now

        for case_id, group in df.groupby(case_column):
            group[timestamp_column] = pd.to_datetime(group[timestamp_column], errors='coerce')
            trace_events = group.sort_values(timestamp_column)[activity_column].tolist()
            stripped_trace = strip_synthetic_markers(trace_events)

            if tuple(stripped_trace) == full:
                try:
                    timestamp = group[group[activity_column] == optional_event][timestamp_column].iloc[0]
                    print(f"🟡 Optional Event: '{optional_event}' | Case ID: {case_id} | Timestamp: {timestamp}")
                except IndexError:
                    print(f"⚠️ Found trace match but optional event '{optional_event}' not located in trace: Case ID: {case_id}")
                # Remove the optional event from the group (trace)
                event_index = group[group[activity_column] == optional_event].index
                if not event_index.empty:
                    df.drop(index=event_index, inplace=True)
                    print(f"🗑️ Removed optional event: '{optional_event}' from Case ID: {case_id}")
                break

    from pm4py.objects.log.util import dataframe_utils
    from pm4py.objects.log.exporter.xes import exporter as xes_exporter

    df = dataframe_utils.convert_timestamp_columns_in_df(df)
    updated_log = log_converter.apply(df, variant=log_converter.Variants.TO_EVENT_LOG)

    upload_dir = os.path.join(os.path.dirname(__file__), "uploads")
    os.makedirs(upload_dir, exist_ok=True)
    base_name = os.path.splitext(os.path.basename(file_path))[0]
    output_path = os.path.join(upload_dir, f"{base_name}_optional_removed.xes")
    xes_exporter.apply(updated_log, output_path)
    print(f"🗃️ Updated log saved to: {output_path}")
    # Also export final DataFrame to CSV for auditing or LLM repair
    csv_output_path = os.path.join(upload_dir, f"{base_name}_optional_removed.csv")
    df.to_csv(csv_output_path, index=False)
    print(f"📄 CSV version of updated log saved to: {csv_output_path}")

if __name__ == "__main__":
    main()
