import pandas as pd
import sys
import os
from pm4py.objects.conversion.log import converter as log_converter
from pm4py.objects.log.exporter.xes import exporter as xes_exporter
import pm4py

# Check command line args
if len(sys.argv) not in [2, 3]:
    print("Usage: python3 scripts/utils/convert_csv_to_xes.py <input_csv_path> [<output_xes_path>]")
    sys.exit(1)

csv_path = sys.argv[1]
if len(sys.argv) == 3:
    xes_path = sys.argv[2]
else:
    xes_path = os.path.splitext(csv_path)[0] + ".xes"

# Load the CSV
df = pd.read_csv(csv_path)

# Ensure required columns exist
required_cols = ["concept:name", "time:timestamp", "case:concept:name"]
missing_cols = [col for col in required_cols if col not in df.columns]
if missing_cols:
    print(f"❌ Missing required columns: {missing_cols}")
    sys.exit(1)

# Parse timestamp column
df["time:timestamp"] = pd.to_datetime(df["time:timestamp"], errors="coerce")
if df["time:timestamp"].isnull().any():
    print("❌ Invalid timestamps found in the log.")
    sys.exit(1)

# Format and convert to PM4Py event log
df_pm4py = pm4py.format_dataframe(
    df,
    case_id="case:concept:name",
    activity_key="concept:name",
    timestamp_key="time:timestamp"
)
event_log = pm4py.convert_to_event_log(df_pm4py)

# Export to XES
os.makedirs(os.path.dirname(xes_path), exist_ok=True)
xes_exporter.apply(event_log, xes_path)

print(f"✅ Exported cleaned XES log to: {xes_path}")