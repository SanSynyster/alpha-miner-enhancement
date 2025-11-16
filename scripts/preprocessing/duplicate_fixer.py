import argparse
import os
import pandas as pd
from pm4py.objects.conversion.log import converter as log_converter
from pm4py.objects.log.util import dataframe_utils
from pm4py.objects.log.importer.xes import importer as xes_importer
from pm4py.objects.log.exporter.xes import exporter as xes_exporter

def remove_duplicate_events(df, case_col="case:concept:name", activity_col="concept:name"):
    cleaned_rows = []
    removed_log = []

    for case_id, group in df.groupby(case_col):
        seen_activities = set()
        for _, row in group.iterrows():
            activity = row[activity_col]
            if activity not in seen_activities:
                seen_activities.add(activity)
                cleaned_rows.append(row)
            else:
                removed_log.append(row)

    return pd.DataFrame(cleaned_rows), pd.DataFrame(removed_log)

def main():
    parser = argparse.ArgumentParser(description="Remove repeated events within each trace.")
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

    print("🧹 Removing repeated events within traces...")
    cleaned_df, removed_df = remove_duplicate_events(df)

    base, _ = os.path.splitext(input_path)
    output_cleaned_csv = base + "_noduplicates.csv"
    output_cleaned_xes = base + "_noduplicates.xes"


    # Save cleaned version
    cleaned_df.to_csv(output_cleaned_csv, index=False)

    cleaned_df = dataframe_utils.convert_timestamp_columns_in_df(cleaned_df)
    cleaned_df = cleaned_df.sort_values(by=["case:concept:name", "time:timestamp"])
    cleaned_log = log_converter.apply(cleaned_df, parameters={log_converter.Variants.TO_EVENT_LOG.value.Parameters.CASE_ID_KEY: "case:concept:name"})
    xes_exporter.apply(cleaned_log, output_cleaned_xes)
    print(f"✅ Cleaned log saved: {output_cleaned_csv}, {output_cleaned_xes}")

    # Save removed events log
    output_removed_csv = base + "_removed_duplicates.csv"
    if not removed_df.empty:
        removed_df.to_csv(output_removed_csv, index=False)
        print(f"🗑️ Removed events saved: {output_removed_csv}")
        print(f"📊 Total duplicate events removed: {len(removed_df)}")
    else:
        print("🎉 No duplicate events were found in the traces.")

if __name__ == "__main__":
    main()