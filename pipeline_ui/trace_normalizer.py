import sys
from pm4py.objects.log.importer.xes import importer as xes_importer
from pm4py.objects.log.util import sorting
from pm4py.objects.log.util import xes as xes_util
import os

def normalize_trace_order(xes_path):
    print(f"🔍 Normalizing trace order in: {xes_path}")
    log = xes_importer.apply(xes_path)
    print(f"📂 Total traces loaded: {len(log)}")

    for trace in log:
        print(f"\n🧵 Processing trace with {len(trace)} events")
        events = sorted(trace, key=lambda x: x.get("time:timestamp") if isinstance(x.get("time:timestamp"), (int, float)) else str(x.get("time:timestamp")))
        start_event = None
        end_event = None
        others = []

        for event in events:
            activity = event["concept:name"].lower()
            if activity in ["start", "synthetic start"]:
                start_event = event
            elif activity in ["end", "synthetic end"]:
                end_event = event
            else:
                others.append(event)

        print(f"   🟢 Start event: {start_event['concept:name'] if start_event else 'None'}")
        print(f"   🔴 End event: {end_event['concept:name'] if end_event else 'None'}")
        print(f"   🔄 Other events count: {len(others)}")

        sorted_trace = []
        if start_event:
            sorted_trace.append(start_event)
        sorted_trace.extend(sorted(others, key=lambda x: x.get("time:timestamp") if isinstance(x.get("time:timestamp"), (int, float)) else str(x.get("time:timestamp"))))
        if end_event:
            sorted_trace.append(end_event)

        # Replace trace events with sorted list
        del trace._list[:]
        trace._list.extend(sorted_trace)
        print("   ✅ Trace normalized.")

    # Export to new file
    upload_dir = os.path.join(os.path.dirname(__file__), "uploads")
    os.makedirs(upload_dir, exist_ok=True)
    base = os.path.splitext(os.path.basename(xes_path))[0]
    out_path = os.path.join(upload_dir, f"{base}_normalized.xes")
    print(f"💾 Exporting normalized log to: {out_path}")
    from pm4py.objects.log.exporter.xes import exporter as xes_exporter_module
    xes_exporter_module.apply(log, out_path)
    print(f"✅ Normalized log saved to: {out_path}")

    # Export to CSV
    import pandas as pd
    from pm4py.objects.conversion.log import converter as log_converter

    df = log_converter.apply(log, variant=log_converter.Variants.TO_DATA_FRAME)
    csv_out_path = os.path.join(upload_dir, f"{base}_normalized.csv")
    df.to_csv(csv_out_path, index=False)
    print(f"✅ Normalized log also saved to CSV: {csv_out_path}")

if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage: python trace_normalizer.py path_to_log.xes")
        sys.exit(1)
    normalize_trace_order(sys.argv[1])