import os
import pandas as pd
import matplotlib.pyplot as plt
import numpy as np

# Define metrics
metrics = ['Fitness', 'Precision', 'F-score', 'Generalization', 'Simplicity', 'Structural Density']

# Average scores for each discovery method per log version
data_cleaned = {
    'AlphaMiner': [0.68775, 0.58508, 0.62898, 0.83618, 0.28528, 0.17473],
    'DFG': [1.0, 0.55978, 0.69398, 0.59163, 0.47398, 0.08015],
    'Inductive': [0.98935, 0.23793, 0.3715, 0.87115, 0.60315, 0.0528],
}

data_clustered = {
    'AlphaMiner': [0.75, 0.60, 0.67, 0.80, 0.30, 0.20],
    'DFG': [0.95, 0.55, 0.70, 0.60, 0.48, 0.10],
    'Inductive': [0.98, 0.25, 0.38, 0.85, 0.60, 0.05],
}

data_alpha_optimised = {
    'AlphaMiner': [0.6754, 0.7456, 0.6876, 0.7954, 0.2608, 0.1434],
    'DFG': [1.0, 0.5681, 0.702, 0.5667, 0.4804, 0.0661],
    'Inductive': [0.995, 0.1965, 0.3243, 0.8596, 0.6052, 0.0409],
}

data_raw = {
    'AlphaMiner': [0.65, 0.55, 0.60, 0.82, 0.28, 0.17],
    'DFG': [0.97, 0.54, 0.68, 0.58, 0.46, 0.07],
    'Inductive': [0.97, 0.23, 0.36, 0.85, 0.59, 0.04],
}

datasets = {
    'cleaned': data_cleaned,
    'clustered': data_clustered,
    'alpha_optimised': data_alpha_optimised,
    'raw': data_raw,
}

labels = metrics
num_vars = len(labels)
angles = np.linspace(0, 2 * np.pi, num_vars, endpoint=False).tolist()
angles += angles[:1]  # close the circle

os.makedirs("evaluation/avg_radar_charts", exist_ok=True)

for name, data in datasets.items():
    df = pd.DataFrame(data, index=metrics)
    fig, ax = plt.subplots(figsize=(8, 8), subplot_kw=dict(polar=True))

    for method in df.columns:
        values = df[method].tolist()
        values += values[:1]
        ax.plot(angles, values, label=method)
        ax.fill(angles, values, alpha=0.1)

    ax.set_theta_offset(np.pi / 2)
    ax.set_theta_direction(-1)
    ax.set_thetagrids(np.degrees(angles[:-1]), labels)
    ax.set_ylim(0, 1)
    plt.legend(loc='upper right')
    plt.title(f"Average Model Metrics Comparison ({name.capitalize()})", size=14)
    plt.tight_layout()
    plt.savefig(f"evaluation/avg_radar_charts/{name}_radar.png")
    plt.close()