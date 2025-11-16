import sys
from pm4py.objects.log.importer.xes import importer as xes_importer
from pm4py.objects.log.exporter.xes import exporter as xes_exporter
from pm4py.objects.log.util import sorting
from pm4py.objects.conversion.log import converter as log_converter
import pandas as pd
from tqdm import tqdm

def detect_incomplete_traces(log_path):
    print(f"🔍 Analyzing for incomplete traces in: {log_path}")
    log = xes_importer.apply(log_path)
    # Coerce all timestamps to datetime format
    for trace in log:
        for event in trace:
            if "time:timestamp" in event and isinstance(event["time:timestamp"], str):
                try:
                    event["time:timestamp"] = pd.to_datetime(event["time:timestamp"], errors="coerce")
                except Exception as e:
                    print(f"⚠️ Timestamp conversion failed: {e}")
    log = sorting.sort_timestamp(log)

    # Convert to DataFrame for easier manipulation
    df = log_converter.apply(log, variant=log_converter.Variants.TO_DATA_FRAME)
    incomplete_cases = []

    # Determine most common end activities in the log
    print("🔎 Detecting common end activities...")
    end_activities = df.sort_values("time:timestamp").groupby("case:concept:name").tail(1)["concept:name"]
    common_end_activities = end_activities.value_counts().head(5).index.tolist()
    print(f"📌 Top end activities: {common_end_activities}")

    print("Scanning for incomplete traces...")
    grouped = df.groupby("case:concept:name")

    for case_id, group in tqdm(grouped, total=len(grouped)):
        trace_activities = group.sort_values("time:timestamp")["concept:name"].tolist()
        if trace_activities[-1] not in common_end_activities:
            incomplete_cases.append(case_id)

    # Add label to DataFrame for those traces
    df["concept:name"] = df.apply(
        lambda row: "Incomplete Trace" if row["case:concept:name"] in incomplete_cases else row["concept:name"],
        axis=1
    )

    # Add synthetic "End Event" for incomplete traces
    synthetic_rows = []
    for case_id in incomplete_cases:
        case_events = df[df["case:concept:name"] == case_id]
        max_timestamp = case_events["time:timestamp"].max()
        synthetic_time = max_timestamp + pd.Timedelta(seconds=1)

        synthetic_event = {
            "case:concept:name": case_id,
            "concept:name": "Synthetic End",
            "time:timestamp": synthetic_time
        }
        # Set other columns if present in df
        for col in df.columns:
            if col not in synthetic_event:
                if col == "lifecycle:transition":
                    synthetic_event[col] = "complete"
                elif col == "org:resource":
                    synthetic_event[col] = "synthetic"
                else:
                    synthetic_event[col] = None
        synthetic_rows.append(synthetic_event)

    if synthetic_rows:
        df = pd.concat([df, pd.DataFrame(synthetic_rows)], ignore_index=True)

    print(f"✅ Found {len(incomplete_cases)} incomplete traces. Relabeling done.")
    print(f"➕ Added {len(synthetic_rows)} synthetic end events for incomplete traces.")

    # Export back to XES
    from pm4py.objects.conversion.log import converter as df_to_log_converter
    filtered_log = df_to_log_converter.apply(df, variant=df_to_log_converter.Variants.TO_EVENT_LOG)
    output_path = log_path.replace(".xes", "_incomplete_tagged.xes")
    xes_exporter.apply(filtered_log, output_path)
    print(f"🗃️ Updated log with incomplete traces tagged saved to: {output_path}")

    # Export CSV for inspection
    df.to_csv(output_path.replace(".xes", ".csv"), index=False)
    print(f"📄 CSV version also saved to: {output_path.replace('.xes', '.csv')}")

if __name__ == "__main__":
    if len(sys.argv) != 2:
        print("Usage: python incomplete_trace_handler.py path_to_log.xes")
        sys.exit(1)
    detect_incomplete_traces(sys.argv[1])
