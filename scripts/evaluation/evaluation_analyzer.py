import sys
import pandas as pd
from pathlib import Path

if len(sys.argv) != 2:
    print("Usage: python evaluation_analyzer.py path/to/raw/petri_comparison_results.csv")
    sys.exit(1)

raw_path = Path(sys.argv[1])
base_name = raw_path.parts[-3]  # Extracts the log base name from its folder, e.g., RequestForPayment

log_versions = {
    "Raw": raw_path,
    "Cleaned": Path(f"evaluation/{base_name}_cleaned/petri_comparison/petri_comparison_results.csv"),
    "Clustered": Path(f"evaluation/{base_name}_cleaned_clustered_subclustered/petri_comparison/petri_comparison_results.csv"),
    "Fixed": Path(f"evaluation/{base_name}_cleaned_fixed_optional_removed_normalized/petri_comparison/petri_comparison_results.csv")
}

merged_df = None
for label, csv_path in log_versions.items():
    if not csv_path.exists():
        print(f"❌ File not found: {csv_path}")
        sys.exit(1)

    df = pd.read_csv(csv_path)
    df["Log Version"] = label
    df = df[["Log Version"] + [col for col in df.columns if col != "Log Version"]]
    df.set_index("Model", inplace=True)
    df = df[~df.index.str.lower().str.contains("explanation", na=False)]

    if merged_df is None:
        merged_df = df
    else:
        merged_df = pd.concat([merged_df, df])

# Reset index for a clean format
merged_df.reset_index(inplace=True)

# Group by all columns except 'Log Version' and 'Model', aggregate 'Log Version' by joining unique values
group_cols = [col for col in merged_df.columns if col not in ["Log Version", "Model"]]
merged_df = merged_df.groupby(group_cols + ["Model"], as_index=False).agg({
    "Log Version": lambda x: ','.join(sorted(set(x)))
})

# Reorder columns so that "Log Version" and "Model" come first
cols = ["Log Version", "Model"] + [col for col in merged_df.columns if col not in ["Log Version", "Model"]]
merged_df = merged_df[cols]


# Sort by Log Version and Model
merged_df.sort_values(by=["Log Version", "Model"], inplace=True)

# Optional: List of numeric metrics to analyze
metric_cols = ['Fitness', 'Precision', 'F-score', 'Generalization', 'Simplicity', 'Density']

# Ensure numeric columns are treated as numeric
for col in metric_cols:
    merged_df[col] = pd.to_numeric(merged_df[col], errors='coerce')

# Group stats per Log Version
stats_per_log = merged_df.groupby("Log Version")[metric_cols].agg(['mean', 'std', 'min', 'max'])

output_dir = Path(f"evaluation/merged_logs/{base_name}")
output_dir.mkdir(parents=True, exist_ok=True)
# Save stats summary
stats_csv = output_dir / "metric_summary_stats.csv"
stats_per_log.to_csv(stats_csv)

print(f"\n📊 Metric statistics per log version saved to: {stats_csv}")
print(stats_per_log.round(4))

# Identify best model per metric per log version
best_models = {}
for metric in metric_cols:
    best_models[metric] = (
        merged_df.loc[merged_df.groupby("Log Version")[metric].idxmax()]
        [["Log Version", "Model", metric]]
    )
best_models_df = pd.concat(best_models.values(), axis=0)
best_models_csv = output_dir / "best_models_by_metric.csv"
best_models_df.to_csv(best_models_csv, index=False)
print(f"🏆 Best models per metric saved to: {best_models_csv}")

# Append explanation row from last file if available
last_df = pd.read_csv(csv_path)
explanation_rows = last_df[last_df["Model"].str.lower().str.contains("explanation", na=False)]
if not explanation_rows.empty:
    merged_df = pd.concat([merged_df, explanation_rows], ignore_index=True)

# Save the merged result
output_csv = output_dir / "merged_petri_comparison_results.csv"
merged_df.to_csv(output_csv, index=False)

print(f"✅ Merged comparison saved to: {output_csv}")
print(merged_df)

# Pivot data to get metric values per log version and model
pivot = merged_df.pivot(index='Model', columns='Log Version', values=metric_cols)

# Compute deltas
delta_results = []
delta_pairs = [
    ("Raw", "Cleaned"),
    ("Cleaned", "Clustered"),
    ("Cleaned", "Fixed")
]
for prev_log, next_log in delta_pairs:
    if prev_log in pivot.columns.levels[1] and next_log in pivot.columns.levels[1]:
        for metric in metric_cols:
            prev_col = (metric, prev_log)
            next_col = (metric, next_log)
            if prev_col in pivot.columns and next_col in pivot.columns:
                delta = pivot[next_col] - pivot[prev_col]
                delta.name = f"Δ {prev_log}→{next_log} ({metric})"
                delta_results.append(delta)

# Combine all deltas into one DataFrame
delta_df = pd.concat(delta_results, axis=1)
delta_df.reset_index(inplace=True)
delta_csv = output_dir / "metric_delta_by_log_version.csv"
delta_df.set_index("Model", inplace=True)
delta_df = delta_df.transpose().reset_index()
delta_df.rename(columns={"index": "Metric → Log Version"}, inplace=True)
delta_df.to_csv(delta_csv, index=False)
print(f"\n📈 Delta improvement matrix saved to: {delta_csv}")
print(delta_df.round(4))