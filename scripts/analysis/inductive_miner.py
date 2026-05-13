import sys
import os
import pandas as pd
import json
from pm4py.objects.log.importer.xes import importer as xes_importer
from pm4py.objects.conversion.log import converter as log_converter
from pm4py.algo.discovery.inductive import algorithm as inductive_miner
from pm4py.objects.conversion.process_tree import converter as pt_converter
from pm4py.visualization.petri_net import visualizer as pn_visualizer
from pm4py.objects.petri_net.exporter import exporter as pnml_exporter
from pm4py.algo.conformance.tokenreplay import algorithm as token_replay
from pm4py.algo.evaluation.precision import algorithm as precision_evaluator
from pm4py.algo.evaluation.generalization import algorithm as generalization_evaluator

# === Configuration ===
if len(sys.argv) < 2:
    print("Usage: python inductive_miner.py <input_log.xes or .csv>")
    sys.exit(1)

INPUT_PATH = sys.argv[1]
base_name = os.path.splitext(os.path.basename(INPUT_PATH))[0]
OUTPUT_DIR = os.path.join("output/petrinets/inductive", base_name)
os.makedirs(os.path.join(OUTPUT_DIR, "pnml"), exist_ok=True)
os.makedirs(os.path.join(OUTPUT_DIR, "png"), exist_ok=True)
os.makedirs(os.path.join(OUTPUT_DIR, "json"), exist_ok=True)
os.makedirs(os.path.join(OUTPUT_DIR, "bpmn"), exist_ok=True)
os.makedirs(os.path.join(OUTPUT_DIR, "replay"), exist_ok=True)

# === Load log ===
if INPUT_PATH.endswith(".xes"):
    log = xes_importer.apply(INPUT_PATH)
else:
    df = pd.read_csv(INPUT_PATH)
    df["time:timestamp"] = pd.to_datetime(df["time:timestamp"])
    df = log_converter.apply(df, variant=log_converter.Variants.TO_EVENT_LOG,
                             parameters={"case_id_key": "case:concept:name",
                                         "activity_key": "concept:name",
                                         "timestamp_key": "time:timestamp"})
    log = df

# === Discover model ===
process_tree = inductive_miner.apply(log)
net, initial_marking, final_marking = pt_converter.apply(process_tree, variant=pt_converter.Variants.TO_PETRI_NET)

pnml_path = sys.argv[2] if len(sys.argv) > 2 else os.path.join(OUTPUT_DIR, "pnml", f"{base_name}_inductive.pnml")
img_path = sys.argv[3] if len(sys.argv) > 3 else os.path.join(OUTPUT_DIR, "png", f"{base_name}_inductive.png")
json_path = os.path.join(OUTPUT_DIR, "json", f"{base_name}_inductive.json")
bpmn_path = os.path.join(OUTPUT_DIR, "bpmn", f"{base_name}_inductive.bpmn")
os.makedirs(os.path.dirname(pnml_path) or ".", exist_ok=True)
os.makedirs(os.path.dirname(img_path) or ".", exist_ok=True)

# Export Petri net
pnml_exporter.apply(net, initial_marking, pnml_path, final_marking=final_marking)
print(f"✅ PNML file saved to {pnml_path}")
gviz = pn_visualizer.apply(net, initial_marking, final_marking)
pn_visualizer.save(gviz, img_path)
print(f"✅ Petri net visualization saved to {img_path}")

# Export Petri net structure to JSON
net_dict = {
    "places": [p.name for p in net.places],
    "transitions": [t.label if t.label else t.name for t in net.transitions],
    "arcs": [{"source": arc.source.name, "target": arc.target.name} for arc in net.arcs],
    "initial_marking": [p.name for p in initial_marking],
    "final_marking": [p.name for p in final_marking]
}
with open(json_path, 'w') as f:
    json.dump(net_dict, f, indent=4)
print(f"✅ Petri net JSON saved to {json_path}")

# Export BPMN model
try:
    from pm4py.objects.bpmn.exporter import exporter as bpmn_exporter
    bpmn_model = pt_converter.apply(process_tree, variant=pt_converter.Variants.TO_BPMN)
    bpmn_exporter.apply(bpmn_model, bpmn_path)
    print(f"✅ BPMN model saved to {bpmn_path}")
except Exception as e:
    print(f"⚠️ BPMN export failed: {e}")

# === Log Summary ===
print(f"📊 Log Summary:")
print(f" - Total traces: {len(log)}")
print(f" - Total transitions: {len(net.transitions)}")
print(f" - Total places: {len(net.places)}")
print(f" - Total arcs: {len(net.arcs)}")

print("✅ Petri net discovered and saved!")

# === Token-Based Conformance Checking ===
print("\n🎯 Running Token-Based Conformance Checking...")
replay_result = token_replay.apply(log, net, initial_marking, final_marking)
fitness_scores = [res['trace_fitness'] for res in replay_result if 'trace_fitness' in res]
avg_fitness = sum(fitness_scores) / len(fitness_scores) if fitness_scores else 0.0
print(f"📈 Average fitness score across all traces: {avg_fitness:.4f}")

# Save conformance results
# replay_csv_path = os.path.join(OUTPUT_DIR, "replay", f"{base_name}_inductive_replay.csv")
# replay_df = pd.DataFrame(replay_result)
# replay_df.to_csv(replay_csv_path, index=False)
# print(f"📝 Conformance results saved to {replay_csv_path}")

# === Precision and Generalization Evaluation ===
# print("\n📏 Evaluating Precision and Generalization...")

# # Precision
# try:
#     precision_score = precision_evaluator.apply(log, net, initial_marking, final_marking)
#     print(f"🔬 Precision score: {precision_score:.4f}")
# except Exception as e:
#     print(f"⚠️ Precision evaluation failed: {e}")

# # Generalization
# try:
#     generalization_score = generalization_evaluator.apply(log, net, initial_marking, final_marking)
#     print(f"🔁 Generalization score: {generalization_score:.4f}")
# except Exception as e:
#     print(f"⚠️ Generalization evaluation failed: {e}")
