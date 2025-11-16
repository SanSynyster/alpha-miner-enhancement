import sys
import datetime
import textwrap
import matplotlib.patheffects as path_effects
csv_path = sys.argv[1]

import pandas as pd
import os
import matplotlib.pyplot as plt
import networkx as nx
from collections import defaultdict
from matplotlib import cm
import numpy as np

print(f"📄 Loading clustered CSV from: {csv_path}")
df = pd.read_csv(csv_path)
print(f"✅ Loaded DataFrame with shape: {df.shape}")
print(f"🧩 Available columns: {list(df.columns)}")

# Validate required columns
required_columns = ['case:concept:name', 'concept:name', 'event_cluster']
for col in required_columns:
    if col not in df.columns:
        raise ValueError(f"Required column '{col}' not found in the input CSV.")

# Define columns
subcluster_col = 'concept:name'
cluster_col = 'event_cluster'
case_id_col = 'case:concept:name'

print(f"🔍 Using column for subclusters: {subcluster_col}")
print(f"🔍 Using column for main clusters: {cluster_col}")
print(f"🔍 Checking for reserved start/end events in Subcluster column...")
reserved_starts = {'event start', 'start trip'}
reserved_ends = {'event end', 'end trip'}

# Sort by case and timestamp to maintain event order
df = df.sort_values(by=[case_id_col, 'time:timestamp'])

# Build edges between subclusters instead of individual events
edges = defaultdict(int)
for _, group in df.groupby(case_id_col):
    subclusters = group[subcluster_col].tolist()
    for i in range(len(subclusters) - 1):
        src, tgt = subclusters[i], subclusters[i + 1]
        if src != tgt:  # Avoid self-loop if not desired
            edges[(src, tgt)] += 1

from collections import Counter

event_to_cluster = {}
for subcluster, group in df.groupby(subcluster_col):
    # Use the most frequent, but only if unambiguous
    mode_series = group[cluster_col].mode()
    if len(mode_series) == 1:
        event_to_cluster[subcluster] = mode_series.iloc[0]
    else:
        print(f"⚠️ Ambiguous cluster assignment for subcluster '{subcluster}'. Assigned as 'Unknown'.")
        event_to_cluster[subcluster] = 'Unknown'

# Regenerate cluster_groups using resolved event_to_cluster mappings
cluster_groups = defaultdict(list)
for subcluster in df[subcluster_col].unique():
    assigned_cluster = event_to_cluster.get(subcluster, "Unknown")
    cluster_groups[assigned_cluster].append(subcluster)

# Add a conflict logger to identify subclusters assigned to multiple main clusters
conflicts = df.groupby(subcluster_col)[cluster_col].nunique()
conflicts = conflicts[conflicts > 1]
if not conflicts.empty:
    print("⚠️ Subclusters with multiple cluster assignments:")
    print(conflicts)

# Explicitly reassign reserved subclusters after printing conflicts
for subcluster in df[subcluster_col].unique():
    if subcluster in reserved_starts:
        event_to_cluster[subcluster] = "Start"
    elif subcluster in reserved_ends:
        event_to_cluster[subcluster] = "End"

# Ensure all defined clusters are in cluster_groups
# Define fixed horizontal order for clusters
cluster_order = ['Start', 'Submission', 'Approval', 'Request', 'Handling', 'Rejection', 'End']
cluster_x_positions = {name: i for i, name in enumerate(cluster_order)}
spacing_x = 3  # Horizontal spacing between cluster columns

print("📊 Main cluster groupings:")
for k, v in cluster_groups.items():
    print(f"  - {k}: {len(v)} subclusters")

# Include reserved entries in cluster_groups (ensure no duplicates)
cluster_groups["Start"] += [s for s in df[subcluster_col].unique() if s in reserved_starts and s not in cluster_groups["Start"]]
cluster_groups["End"] += [s for s in df[subcluster_col].unique() if s in reserved_ends and s not in cluster_groups["End"]]

# Create graph
G = nx.DiGraph()

# Assign a color to each clustered_event
clusters = sorted(set(event_to_cluster.values()))

# Only keep regrouped subclusters as nodes
G.clear()
for i, (main_cluster, subclusters) in enumerate(cluster_groups.items()):
    for subcluster in sorted(set(subclusters)):
        G.add_node(subcluster)
        G.nodes[subcluster]['subset'] = i

for (src, tgt), weight in edges.items():
    if src not in G or tgt not in G:
        continue  # Only connect subclusters
    G.add_edge(src, tgt, weight=weight)

# ---- Export NetworkX DiGraph as a pickle file ----
import pickle

# Define base_name before using it
base_name = os.path.basename(csv_path).replace('.csv', '')
# Save NetworkX DiGraph as a pickle file
nx_graph_output_path = os.path.join("output", "graphs", "pickles", f"{base_name}_layered_graph.pickle")
print(f"📁 Pickle output path: {nx_graph_output_path}")
os.makedirs("output/graphs/pickles", exist_ok=True)
with open(nx_graph_output_path, "wb") as f_pickle:
    pickle.dump(G, f_pickle)

print(f"✅ NetworkX DiGraph saved to: {nx_graph_output_path}")

# Manual layout to fix Start on far left and End on far right
pos = {}
vertical_spacing = 1.5  # Adjust vertical spacing as needed
for cluster in cluster_order:
    subclusters = sorted(set(cluster_groups.get(cluster, [])))
    for idx, sub in enumerate(subclusters):
        x = cluster_x_positions[cluster] * spacing_x
        y = -idx * vertical_spacing
        pos[sub] = (x, y)
for node in G.nodes:
    if node not in pos:
        cluster = event_to_cluster.get(node, "Unknown")
        x = cluster_x_positions.get(cluster, len(cluster_x_positions)) * spacing_x
        pos[node] = (x, 0)
colors = cm.get_cmap('tab10', len(clusters))

node_colors = []
node_labels = {}
for node in G.nodes:
    main_cluster = event_to_cluster.get(node, None)
    if main_cluster is not None:
        cluster_idx = clusters.index(main_cluster)
        node_colors.append(colors(cluster_idx))
        if node.lower() in ['event start', 'start trip', 'start']:
            node_colors[-1] = 'limegreen'
        elif node.lower() in ['event end', 'end trip', 'end']:
            node_colors[-1] = 'orangered'
        node_labels[node] = node
    else:
        node_colors.append('gray')  # Default color for nodes without a main cluster
        node_labels[node] = node

# Draw graph
plt.figure(figsize=(28, 16), facecolor='white')
for i, cluster in enumerate(sorted(cluster_groups.keys())):
    if cluster == "Start":
        plt.scatter([], [], c=['limegreen'], label="Start")
    elif cluster == "End":
        plt.scatter([], [], c=['orangered'], label="End")
    else:
        plt.scatter([], [], c=[colors(i)], label=cluster)
plt.legend(title="Main Clusters", loc="lower left", fontsize=12, title_fontsize=13)

node_sizes = [3000 + 80 * len(label) for label in node_labels.values()]
nx.draw_networkx_nodes(G, pos, node_color=node_colors, node_size=node_sizes)
top_edges = sorted(G.edges(data=True), key=lambda x: x[2]['weight'], reverse=True)[:5]
for u, v, data in top_edges:
    nx.draw_networkx_edges(
        G, pos, edgelist=[(u, v)],
        width=5, edge_color='red', alpha=1.0,
        connectionstyle='arc3,rad=0.1',
        arrows=True, arrowstyle='-|>', arrowsize=15
    )
for u, v, data in G.edges(data=True):
    weight = data.get('weight', 1)
    width = max(0.5, np.log1p(weight))
    edge_alpha = max(0.1, min(1.0, np.log1p(weight) / 5))
    nx.draw_networkx_edges(
        G, pos, edgelist=[(u, v)],
        width=width, edge_color='dimgray', alpha=edge_alpha,
        connectionstyle='arc3,rad=0.1',
        arrows=True, arrowstyle='-|>', arrowsize=15,
        min_source_margin=15, min_target_margin=15
    )

# Update node labels
wrapped_labels = {k: '\n'.join(textwrap.wrap(k, width=20)) for k in node_labels}
text_items = nx.draw_networkx_labels(G, pos, labels=wrapped_labels, font_size=9)
for text in text_items.values():
    text.set_path_effects([
        path_effects.Stroke(linewidth=1.5, foreground='white'),
        path_effects.Normal()
    ])

# Draw edge weights
edge_labels = {(u, v): d['weight'] for u, v, d in G.edges(data=True)}
nx.draw_networkx_edge_labels(G, pos, edge_labels=edge_labels, font_size=6, font_color='black', bbox=dict(facecolor='white', edgecolor='none', boxstyle='round,pad=0.1'))

# Define output path
base_name = os.path.basename(csv_path).replace('.csv', '')
output_filename = f"{base_name}_layered_graph.png"
output_path = os.path.join("output", "graphs", "images", output_filename)
print(f"📁 PNG/SVG output path: {output_path}")
os.makedirs("output/graphs/images", exist_ok=True)

# Export graph as JSON
json_graph = {
    "nodes": [
        {"id": node, "main_cluster": event_to_cluster.get(node, "Unknown")}
        for node in G.nodes
    ],
    "edges": [
        {
            "source": u,
            "target": v,
            "weight": data.get("weight", 1),
            "main_cluster_source": event_to_cluster.get(u, "Unknown"),
            "main_cluster_target": event_to_cluster.get(v, "Unknown")
        }
        for u, v, data in G.edges(data=True)
    ]
}

# Define JSON output path using log file name
log_base_name = os.path.basename(csv_path).replace('.csv', '')
json_output_dir = os.path.join("output", "graphs", "json")
os.makedirs("output/graphs/json", exist_ok=True)
json_output_path = os.path.join(json_output_dir, f"{log_base_name}_layered_graph.json")
print(f"📁 JSON output path: {json_output_path}")

with open(json_output_path, "w") as f_json:
    import json
    json.dump(json_graph, f_json, indent=2)

print(f"✅ Layered graph JSON saved to: {json_output_path}")

# Save graph
print(f"🎨 Final subcluster mapping used in the graph:")
for subcluster_name, cluster_name in event_to_cluster.items():
    print(f"  {subcluster_name} => {cluster_name}")

plt.title("Layered Subcluster Graph", fontsize=18, weight='bold')
plt.axis('off')
plt.tight_layout()
plt.savefig(output_path, dpi=300)
plt.savefig(output_path.replace('.png', '.svg'), format='svg', dpi=300)
print(f"✅ Layered graph saved to: {output_path}")
