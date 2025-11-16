import argparse
import os
import pandas as pd
from pm4py.objects.conversion.log import converter as log_converter
from pm4py.objects.log.importer.xes import importer as xes_importer
from pm4py.objects.log.exporter.xes import exporter as xes_exporter
from pm4py.objects.log.util import dataframe_utils, sorting

def fix_trace(trace_df):
    activities = trace_df["concept:name"].tolist()

    has_submit = "Submit Payment Request" in activities
    has_handled = "Payment Handled" in activities
    has_synthetic_end = "Synthetic End" in activities

    # Ensure Synthetic End exists, if not, add it with synthetic timestamp
    if not has_synthetic_end:
        last_row = trace_df.iloc[-1].copy()
        last_row["concept:name"] = "Synthetic End"
        last_row["time:timestamp"] = last_row["time:timestamp"] + pd.Timedelta(seconds=1)
        trace_df = pd.concat([trace_df, pd.DataFrame([last_row])], ignore_index=True)
        has_synthetic_end = True

    # Remove all occurrences of Submit Payment Request, Payment Handled, Synthetic End to re-add in correct order
    trace_df = trace_df[~trace_df["concept:name"].isin(["Submit Payment Request", "Payment Handled", "Synthetic End"])]

    # Prepare rows for the three events to add at the end
    last_timestamp = trace_df["time:timestamp"].max()
    rows_to_add = []

    if not has_submit:
        row_submit = trace_df.iloc[-1].copy()
        row_submit["concept:name"] = "Submit Payment Request"
        row_submit["time:timestamp"] = last_timestamp + pd.Timedelta(seconds=1)
        rows_to_add.append(row_submit)
        last_timestamp = row_submit["time:timestamp"]
    else:
        # If submit existed, take its earliest occurrence timestamp for ordering
        submit_rows = trace_df[trace_df["concept:name"] == "Submit Payment Request"]
        if not submit_rows.empty:
            last_timestamp = submit_rows["time:timestamp"].max()

    if not has_handled:
        row_handled = trace_df.iloc[-1].copy()
        row_handled["concept:name"] = "Payment Handled"
        row_handled["time:timestamp"] = last_timestamp + pd.Timedelta(seconds=1)
        rows_to_add.append(row_handled)
        last_timestamp = row_handled["time:timestamp"]
    else:
        # If handled existed, take its earliest occurrence timestamp for ordering
        handled_rows = trace_df[trace_df["concept:name"] == "Payment Handled"]
        if not handled_rows.empty:
            last_timestamp = handled_rows["time:timestamp"].max()

    # Add Synthetic End last
    row_synthetic_end = trace_df.iloc[-1].copy()
    row_synthetic_end["concept:name"] = "Synthetic End"
    row_synthetic_end["time:timestamp"] = last_timestamp + pd.Timedelta(seconds=1)
    rows_to_add.append(row_synthetic_end)

    # Append the rows in order: Submit Payment Request, Payment Handled, Synthetic End
    # If Submit or Handled were originally present, they were removed above and will be re-added here
    # So this guarantees the order at the end
    fixed_trace = pd.concat([trace_df, pd.DataFrame(rows_to_add)], ignore_index=True)

    return fixed_trace

def main():
    parser = argparse.ArgumentParser(description="Fix traces to ensure correct ending pattern.")
    parser.add_argument("input_path", help="Path to input XES or CSV file")
    args = parser.parse_args()

    input_path = args.input_path
    print(f"📂 Loading input file: {input_path}")

    if input_path.endswith(".xes"):
        log = xes_importer.apply(input_path)
        df = log_converter.apply(log, variant=log_converter.Variants.TO_DATA_FRAME)
    elif input_path.endswith(".csv"):
        df = pd.read_csv(input_path)
    else:
        raise ValueError("Unsupported file type. Use .xes or .csv")

    df = dataframe_utils.convert_timestamp_columns_in_df(df)
    log = log_converter.apply(df, variant=log_converter.Variants.TO_EVENT_LOG)
    log = sorting.sort_timestamp(log)
    df = log_converter.apply(log, variant=log_converter.Variants.TO_DATA_FRAME)

    repaired_traces = []
    traces_with_added_events = 0

    for case_id, trace_df in df.groupby("case:concept:name"):
        original_activities = trace_df["concept:name"].tolist()
        fixed_trace = fix_trace(trace_df)
        fixed_activities = fixed_trace["concept:name"].tolist()

        # Check if events were added (Submit Payment Request or Payment Handled were missing originally)
        added_events = 0
        if "Submit Payment Request" not in original_activities:
            added_events += 1
        if "Payment Handled" not in original_activities:
            added_events += 1
        if added_events > 0:
            traces_with_added_events += 1

        repaired_traces.append(fixed_trace)

    repaired_df = pd.concat(repaired_traces, ignore_index=True)

    base, _ = os.path.splitext(input_path)
    output_csv = base + "_ending_fixed.csv"
    output_xes = base + "_ending_fixed.xes"

    repaired_df.to_csv(output_csv, index=False)
    repaired_log = log_converter.apply(repaired_df, parameters={log_converter.Variants.TO_EVENT_LOG.value.Parameters.CASE_ID_KEY: "case:concept:name"})
    xes_exporter.apply(repaired_log, output_xes)

    print(f"✅ Fixed log saved to: {output_csv}, {output_xes}")
    print(f"🔧 Total traces repaired: {len(repaired_traces)}")
    print(f"➕ Traces with added events: {traces_with_added_events}")

if __name__ == "__main__":
    main()
