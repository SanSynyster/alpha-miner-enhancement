import pandas as pd
import subprocess
import re
import sys
from pm4py.objects.conversion.log import converter as log_converter
from pm4py.objects.log.exporter.xes import exporter as xes_exporter
from pm4py.objects.log.importer.xes import importer as xes_importer

# Function to confirm no alternating rejections remain
def confirm_no_alternating_rejections(df):
    violations = []
    for case_id, group in df.groupby("case:concept:name"):
        events = group.sort_values("time:timestamp")
        prev_rejection = False
        for _, row in events.iterrows():
            name = str(row["concept:name"])
            if "Reject" in name and all(substr not in name for substr in ["→", "(Rejected", "(Approved", "Rejection followed by Approval"]):
                if prev_rejection:
                    continue
                prev_rejection = True
            elif "Approve" in name and all(substr.lower() not in name.lower() for substr in ["→", "(rejected", "(approved", "rejection followed by approval", "sequence:"]):
                if prev_rejection:
                    if any(substr.lower() in str(row["concept:name"]).lower() for substr in ["→", "(rejected", "(approved", "rejection followed by approval", "sequence:"]):
                        continue
                    violations.append((case_id, row["time:timestamp"], name, events))
                prev_rejection = False
            else:
                prev_rejection = False
    if violations:
        print("\n🚨 Alternating Rejection → Approval Violations Found:")
        for case_id, timestamp, event, trace in violations:
            print(f"\n - Case '{case_id}' has rejection followed by approval at {timestamp}: {event}")
            print(trace[["time:timestamp", "concept:name"]])
        print(f"\n❌ Found {len(violations)} alternating rejection → approval violations.")
    else:
        print("\n✅ No alternating rejection → approval patterns remain.")

def detect_rejection_to_next_sequences(df):
    clusters = []
    for case_id, group in df.groupby("case:concept:name"):
        events = group.sort_values("time:timestamp").reset_index()
        for i in range(len(events) - 1):
            name1 = str(events.loc[i, "concept:name"])
            name2 = str(events.loc[i + 1, "concept:name"])
            if (
                "Reject" in name1 and
                "→" not in name1 and
                all(sub not in name1.lower() for sub in ["end", "synthetic end"]) and
                all(sub not in name2.lower() for sub in ["end", "synthetic end"])
            ):
                clusters.append((case_id, events.loc[i, "index"], events.loc[i + 1, "index"], [name1, name2]))
    return clusters

def main(file_path):
    print("📂 Loading input file...")
    if file_path.endswith(".xes"):
        log = xes_importer.apply(file_path)
        df = log_converter.apply(log, variant=log_converter.Variants.TO_DATA_FRAME)
    else:
        df = pd.read_csv(file_path)

    clusters = detect_rejection_to_next_sequences(df)
    print(f"🔍 Found {len(clusters)} R → A sequences.")

    print(f"\n🗑️ Removing alternating rejection → next-event sequences instead of replacing...")
    removed_count = 0
    removed_events = []
    for case_id, idx1, idx2, events in clusters:
        if idx1 in df.index:
            removed_events.append(df.loc[idx1, "concept:name"])
            df.drop(idx1, inplace=True)
            removed_count += 1
    print(f"\n✅ Removed {removed_count} events from {len(clusters)} sequences.")
    print("🗒️ Unique events removed:")
    for event in sorted(set(removed_events)):
        print(f" - {event}")
    df = df.sort_values(by=["case:concept:name", "time:timestamp"])

    print("💾 Saving cleaned log to files...")
    output_base = file_path.split("/")[-1].split(".")[0]
    output_csv = f"data/processed/{output_base}_no_alt_reject.csv"
    output_xes = f"data/processed/{output_base}_no_alt_reject.xes"
    df.to_csv(output_csv, index=False)
    # Reload the updated CSV for final validation
    df = pd.read_csv(output_csv)
    log = log_converter.apply(df, variant=log_converter.Variants.TO_EVENT_LOG)
    xes_exporter.apply(log, output_xes)
    print(f"✅ Exported:\n - CSV: {output_csv}\n - XES: {output_xes}")


if __name__ == "__main__":
    main(sys.argv[1])