import pm4py
import pandas as pd
import os

# Define list of raw XES files
xes_files = [
    "data/raw/BPI_Challenge_2019.xes",
    "data/raw/DomesticDeclarations.xes",
    "data/raw/PrepaidTravelCost.xes",
    "data/raw/RequestForPayment.xes"
]

# Create output directory if not exists
output_dir = "data/raw_csv"
os.makedirs(output_dir, exist_ok=True)

for xes_file in xes_files:
    try:
        base_name = os.path.splitext(os.path.basename(xes_file))[0]
        print(f"📥 Converting: {xes_file}")
        
        # Load XES log and convert to DataFrame
        log = pm4py.read_xes(xes_file)
        df = pm4py.convert_to_dataframe(log)
        
        # Export to CSV
        csv_path = os.path.join(output_dir, f"{base_name}.csv")
        df.to_csv(csv_path, index=False)
        print(f"✅ Saved CSV: {csv_path}\n")
    except Exception as e:
        print(f"❌ Failed to convert {xes_file}: {e}")