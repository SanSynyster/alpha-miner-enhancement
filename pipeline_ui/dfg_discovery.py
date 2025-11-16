import sys
import os
import pm4py
from pm4py.objects.log.importer.xes import importer as xes_importer
from pm4py.algo.discovery.dfg import algorithm as dfg_discovery
from pm4py.visualization.petri_net import visualizer as pn_visualizer
from pm4py.objects.petri_net.exporter import exporter as pnml_exporter

if len(sys.argv) < 2:
    print("Usage: python dfg_discovery.py path/to/log.xes [pnml_path] [png_path]")
    sys.exit(1)

xes_path = sys.argv[1]

if xes_path.endswith(".csv"):
    xes_path = xes_path.replace(".csv", ".xes")
log = xes_importer.apply(xes_path)
print(f"📊 Loaded log with {len(log)} traces")

print("🔄 Discovering DFG...")
dfg = dfg_discovery.apply(log)
start_activities = pm4py.get_start_activities(log)
end_activities = pm4py.get_end_activities(log)

print("🔁 Converting DFG to Petri Net...")
net, im, fm = pm4py.convert_to_petri_net(dfg, start_activities, end_activities)
print(f"📦 Petri Net Details:")
print(f" - Transitions: {len(net.transitions)}")
print(f" - Places: {len(net.places)}")
print(f" - Arcs: {len(net.arcs)}")
print(f" - Initial Marking: {[p.name for p in im]}")
print(f" - Final Marking: {[p.name for p in fm]}")

petri_output_dir = os.path.join(os.path.dirname(__file__), "outputs", "petrinets", "dfg", "pnml")
visual_output_dir = os.path.join(os.path.dirname(__file__), "outputs", "petrinets", "dfg", "png")
os.makedirs(petri_output_dir, exist_ok=True)
os.makedirs(visual_output_dir, exist_ok=True)

pnml_path = os.path.join(petri_output_dir, "dfg_model.pnml")
pnml_exporter.apply(net, im, pnml_path, final_marking=fm)

print(f"✅ Petri Net saved to: {pnml_path}")

# Optional visualization
gviz = pn_visualizer.apply(net, im, fm)
png_path = os.path.join(visual_output_dir, "dfg_model.png")
pn_visualizer.save(gviz, png_path)
print(f"🖼️ Petri Net visualization saved to: {png_path}")