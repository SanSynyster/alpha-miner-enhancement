import os
import sys
import pandas as pd
import matplotlib.pyplot as plt
import numpy as np
from pm4py.objects.petri_net.importer import importer
from pm4py.algo.conformance.tokenreplay import algorithm as token_replay
from pm4py.algo.evaluation.generalization import algorithm as generalization_evaluator
from pm4py.algo.evaluation.precision import algorithm as precision_evaluator
from pm4py.algo.evaluation.replay_fitness import algorithm as fitness_evaluator
from pm4py.algo.evaluation.simplicity import algorithm as simplicity_evaluator
from pm4py.objects.log.importer.xes import importer as xes_importer
from pm4py.objects.petri_net.utils.check_soundness import check_easy_soundness_net_in_fin_marking as soundness_check

if len(sys.argv) < 3:
    print("Usage: python petri_compare.py <xes_log_path> <model_name1>:<pnml_path1> [<model_name2>:<pnml_path2> ...]")
    sys.exit(1)

xes_log_path = sys.argv[1]
petri_models = {}

for arg in sys.argv[2:]:
    if ":" not in arg:
        print(f"Invalid model argument format: {arg}. Expected format <model_name>:<pnml_path>")
        sys.exit(1)
    name, path = arg.split(":", 1)
    petri_models[name] = path

# Load log
log = xes_importer.apply(xes_log_path, variant=xes_importer.Variants.ITERPARSE)

# Evaluate each model
results = []
for name, model_path in petri_models.items():
    net, initial_marking, final_marking = importer.apply(model_path)

    fitness = fitness_evaluator.apply(log, net, initial_marking, final_marking, variant=fitness_evaluator.Variants.TOKEN_BASED)
    precision = precision_evaluator.apply(log, net, initial_marking, final_marking)
    f_score = 2 * (fitness["log_fitness"] * precision) / (fitness["log_fitness"] + precision) if (fitness["log_fitness"] + precision) > 0 else 0
    generalization = generalization_evaluator.apply(log, net, initial_marking, final_marking)
    simplicity = simplicity_evaluator.apply(net)
    soundness = {"is_sound": soundness_check(net, initial_marking, final_marking)}

    transitions_count = len(net.transitions)
    places_count = len(net.places)
    arcs_count = len(net.arcs)
    density = arcs_count / (transitions_count * places_count) if transitions_count and places_count else 0

    results.append({
        "Model": name,
        "Fitness": fitness["log_fitness"],
        "Precision": precision,
        "F-score": f_score,
        "Generalization": generalization,
        "Simplicity": simplicity,
        "Is Sound": soundness["is_sound"],
        "Transitions": transitions_count,
        "Places": places_count,
        "Arcs": arcs_count,
        "Density": round(density, 4)
    })

# Output results
df = pd.DataFrame(results)
df_print = df.copy()
df_print["Fitness"] = df_print["Fitness"].round(4)
df_print["Precision"] = df_print["Precision"].round(4)
df_print["F-score"] = df_print["F-score"].round(4)
df_print["Generalization"] = df_print["Generalization"].round(4)
df_print["Simplicity"] = df_print["Simplicity"].round(4)
print(df_print.to_markdown(index=False))

# Add explanation row
explanation_row = {
    "Model": "Explanation",
    "Fitness": "Proportion of traces in the log that can be correctly replayed by the model.",
    "Precision": "Degree to which the model avoids behavior not seen in the log.",
    "F-score": "Harmonic mean of fitness and precision; balances ability to replay traces with avoiding extra behavior.",
    "Generalization": "Ability of the model to generalize beyond observed behavior.",
    "Simplicity": "Structural complexity of the model; simpler is better.",
    "Is Sound": "Whether the model is free from deadlocks and other soundness issues.",
    "Transitions": "Number of transitions (activities) in the model.",
    "Places": "Number of places (conditions) in the model.",
    "Arcs": "Number of arcs (connections) between places and transitions.",
    "Density": "Ratio of arcs to transition-place combinations; indicates structural compactness."
}
df_print = pd.concat([df_print, pd.DataFrame([explanation_row])], ignore_index=True)

# Create output directory based on input XES log
base_name = os.path.splitext(os.path.basename(xes_log_path))[0]
eval_output_dir = os.path.join("evaluation", base_name, "petri_comparison")
os.makedirs(eval_output_dir, exist_ok=True)

# Save results to CSV
csv_output_path = os.path.join(eval_output_dir, "petri_comparison_results.csv")
df_print.to_csv(csv_output_path, index=False)
print(f"\n✅ Results saved to: {csv_output_path}")

# Plot metrics comparison
metrics = ["Fitness", "Precision", "F-score", "Generalization", "Simplicity", "Transitions", "Places", "Arcs", "Density"]
df_plot = df[df["Model"] != "Explanation"].set_index("Model")[metrics]
ax = df_plot.plot(kind='bar', figsize=(10, 6), rot=45)
plt.title("Petri Net Model Evaluation")
plt.ylabel("Score")
plt.ylim(0, 1.1)
plt.tight_layout()
chart_output_path = os.path.join(eval_output_dir, "petri_comparison_chart.png")
plt.savefig(chart_output_path)

print(f"📊 Chart saved to: {chart_output_path}")

# Generate radar chart for normalized comparison
from math import pi

radar_metrics = ["Fitness", "Precision", "F-score", "Generalization", "Simplicity", "Density"]
# Only use rows where all radar metrics are numeric (exclude any text-based rows)
df_radar = df[df["Model"] != "Explanation"].copy()
df_radar = df_radar[df_radar[radar_metrics].applymap(lambda x: isinstance(x, (int, float))).all(axis=1)]
df_radar = df_radar.set_index("Model")[radar_metrics]

# Skip normalization and plot actual metric values in the radar chart
df_radar_norm = df_radar.copy()

# Radar chart setup
num_vars = len(radar_metrics)
angles = [n / float(num_vars) * 2 * pi for n in range(num_vars)]
angles += angles[:1]

plt.figure(figsize=(8, 8))
ax = plt.subplot(111, polar=True)

for index, row in df_radar_norm.iterrows():
    values = row.tolist()
    values += values[:1]
    ax.plot(angles, values, linewidth=2, label=index)
    ax.fill(angles, values, alpha=0.1)

ax.set_xticks(angles[:-1])
ax.set_xticklabels(radar_metrics)
ax.set_yticks([0.2, 0.4, 0.6, 0.8, 1.0])
ax.set_yticklabels(['0.2', '0.4', '0.6', '0.8', '1.0'])
plt.title("Normalized Petri Net Comparison Radar Chart", size=14, pad=20)
plt.legend(loc='upper right', bbox_to_anchor=(1.3, 1.1))

radar_chart_output_path = os.path.join(eval_output_dir, "petri_comparison_radar.png")
plt.tight_layout()
plt.savefig(radar_chart_output_path)
print(f"📈 Radar chart saved to: {radar_chart_output_path}")

# === Multi-model trace fitness distribution chart ===
from collections import defaultdict

trace_fitness_scores = defaultdict(list)

# Replay for each model to get individual trace scores
for name, model_path in petri_models.items():
    print(f"🎯 Getting trace-level fitness for {name}")
    net, initial_marking, final_marking = importer.apply(model_path)
    replay_result = token_replay.apply(log, net, initial_marking, final_marking)
    trace_scores = [res['trace_fitness'] for res in replay_result if isinstance(res, dict) and 'trace_fitness' in res]
    trace_fitness_scores[name] = trace_scores
    print(f"  Collected {len(trace_scores)} trace fitness values for {name}")

# Combined histogram with small bar offset per model
plt.figure(figsize=(10, 5))
colors = ['dodgerblue', 'darkorange', 'seagreen', 'mediumpurple', 'crimson']
bins = [i / 50.0 for i in range(51)]  # 0.02 step size
width = 0.015
# Calculate offset step
offset_step = width / len(trace_fitness_scores) if len(trace_fitness_scores) > 0 else width

for idx, (model_name, fitness_values) in enumerate(trace_fitness_scores.items()):
    # Compute histogram manually
    hist, bin_edges = np.histogram(fitness_values, bins=bins)
    # Apply offset to bins
    offsets = [b + (idx - len(trace_fitness_scores)/2) * offset_step for b in bins[:-1]]
    plt.bar(offsets, hist, width=width, alpha=0.6, label=model_name,
            color=colors[idx % len(colors)], edgecolor='black')

plt.title("Trace-Level Fitness Distribution Comparison")
plt.xlabel("Trace Fitness")
plt.ylabel("Number of Traces")
plt.xlim(0, 1)
plt.legend()
plt.grid(True)

multi_hist_output = os.path.join(eval_output_dir, "trace_fitness_multi_model_histogram.png")
plt.savefig(multi_hist_output)
plt.close()
print(f"📊 Multi-model fitness distribution histogram saved to: {multi_hist_output}")

# === Subplot grid of all metric bar charts ===
import math
n_metrics = len(radar_metrics)
cols = 3
rows = math.ceil(n_metrics / cols)
fig, axes = plt.subplots(rows, cols, figsize=(15, 8))
axes = axes.flatten()

for idx, metric in enumerate(radar_metrics):
    ax = axes[idx]
    df_plot[metric].plot(kind='bar', ax=ax, title=metric, color='skyblue')
    ax.set_ylabel("Score")
    ax.set_ylim(0, 1.1)

for idx in range(len(radar_metrics), len(axes)):
    fig.delaxes(axes[idx])

plt.tight_layout()
metric_subplot_path = os.path.join(eval_output_dir, "petri_comparison_metrics_subplots.png")
plt.savefig(metric_subplot_path)
print(f"📊 Metric subplot grid saved to: {metric_subplot_path}")