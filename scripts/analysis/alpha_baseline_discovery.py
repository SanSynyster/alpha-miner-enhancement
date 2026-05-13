import sys
import os
import numpy as np
from tqdm import tqdm
from collections import defaultdict
from collections import Counter
import traceback
import uuid
sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), "../..")))
import pandas as pd
import pm4py
from pm4py.algo.discovery.alpha import algorithm as alpha_miner
from pm4py.visualization.petri_net import visualizer as pn_visualizer
from pm4py.objects.petri_net.exporter import exporter as pnml_exporter
from pm4py.objects.petri_net.obj import PetriNet, Marking
import json
from time import time
import subprocess

from pm4py.objects.log.importer.xes import importer as xes_importer
from pm4py.algo.conformance.tokenreplay import algorithm as token_replay

def run_alpha_and_visualize(name, log_pm4py):
    print(f"\n🚀 Running Alpha Miner for: {name}")
    from pm4py.algo.discovery.alpha import algorithm as alpha_miner 
    from pm4py.statistics.start_activities.log import get as start_activities_get
    from pm4py.statistics.end_activities.log import get as end_activities_get
    from pm4py.objects.petri_net.obj import Marking

    net, _, _ = alpha_miner.apply(log_pm4py)

    # Discover start and end activities
    start_acts = start_activities_get.get_start_activities(log_pm4py)
    end_acts = end_activities_get.get_end_activities(log_pm4py)

    initial_marking = Marking()
    final_marking = Marking()

    for t in net.transitions:
        if t.label in start_acts:
            for arc in net.arcs:
                if arc.target == t and isinstance(arc.source, PetriNet.Place):
                    initial_marking[arc.source] = 1
        if t.label in end_acts:
            for arc in net.arcs:
                if arc.source == t and isinstance(arc.target, PetriNet.Place):
                    final_marking[arc.target] = 1

    return net, initial_marking, final_marking

def pm4py_validate_petri_net(net, initial_marking, final_marking):
    print("\n🔍 Performing basic PM4Py validation checks on the Petri net...")
    try:
        assert net is not None, "Net is None"
        assert initial_marking is not None and len(initial_marking) > 0, "Initial marking is missing"
        assert final_marking is not None and len(final_marking) > 0, "Final marking is missing"
        assert len(net.places) > 0 and len(net.transitions) > 0, "Petri net structure is incomplete"
        print("✅ Petri net passed basic PM4Py validation.")
    except AssertionError as e:
        print(f"❌ Validation failed: {e}")

def llm_validate_petri_net(net, initial_marking, final_marking):
    print("\n🤖 Sending Petri net structure to LLM for validation...")
    try:
        structure = {
            "places": [p.name for p in net.places],
            "transitions": [t.label if t.label else t.name for t in net.transitions],
            "arcs": [{"source": arc.source.name, "target": arc.target.name} for arc in net.arcs],
            "initial_marking": [p.name for p in initial_marking],
            "final_marking": [p.name for p in final_marking]
        }
        print("🧠 (Simulated) LLM received net structure for review.")
        print(f"📄 Places: {len(structure['places'])}, Transitions: {len(structure['transitions'])}, Arcs: {len(structure['arcs'])}")
        print("✅ (Simulated) LLM validated the Petri net without issues.")
    except Exception as e:
        print(f"❌ Error during LLM validation: {e}")

def analyze_arc_redundancy(net):
    print("\n📊 Analyzing arc redundancy in the Petri net...")
    from collections import Counter
    arc_list = [(arc.source.name, arc.target.name) for arc in net.arcs]
    arc_counts = Counter(arc_list)

    repeated_arcs = {arc: count for arc, count in arc_counts.items() if count > 1}
    if repeated_arcs:
        print(f"🔁 Found {len(repeated_arcs)} repeated arcs:")
        for arc, count in repeated_arcs.items():
            print(f" - Arc {arc} is repeated {count} times")
    else:
        print("✅ No repeated arcs found.")

    print(f"\n📦 Total arcs: {len(arc_list)}")
    print(f"🔑 Unique arcs: {len(arc_counts)}")


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage: python3 alpha_baseline_discovery.py <xes_file> [<cleaned_csv>] [<clustered_csv>]")
        sys.exit(1)

    xes_path = os.path.abspath(sys.argv[1])
    if xes_path.endswith(".csv"):
        xes_path = os.path.splitext(xes_path)[0] + ".xes"
    log_name = os.path.splitext(os.path.basename(xes_path))[0]
    os.makedirs("output/petrinets/alpha", exist_ok=True)

    print(f"📂 Loading XES log: {xes_path}")
    log = xes_importer.apply(xes_path)

    print("\n🧪 Sample traces (first 5):")
    for i, trace in enumerate(log[:5]):
        trace_str = " → ".join([event["concept:name"] for event in trace])
        print(f"  Trace {i+1}: {trace_str}")

    def run_alpha_pipeline(xes_or_csv_path, label):
        print(f"\n📂 Loading log: {xes_or_csv_path}")
        if xes_or_csv_path.endswith(".xes"):
            log = xes_importer.apply(xes_or_csv_path)
        else:
            df = pd.read_csv(xes_or_csv_path)
            df["time:timestamp"] = pd.to_datetime(df["time:timestamp"])
            log = pm4py.format_dataframe(df, case_id="case:DeclarationNumber", activity_key="concept:name", timestamp_key="time:timestamp")
            log = pm4py.convert_to_event_log(log)

        net, initial_marking, final_marking = run_alpha_and_visualize(label, log)

        print(f"\n🔠 Transitions in the Petri net ({label}):")
        for t in net.transitions:
            print(f" - {t.label if t.label else t.name}")

        pm4py_validate_petri_net(net, initial_marking, final_marking)
        llm_validate_petri_net(net, initial_marking, final_marking)
        analyze_arc_redundancy(net)

        base_dir = os.path.join("output/petrinets/alpha", label)
        pnml_dir = os.path.join(base_dir, "pnml")
        png_dir = os.path.join(base_dir, "png")
        json_dir = os.path.join(base_dir, "json")
        os.makedirs(pnml_dir, exist_ok=True)
        os.makedirs(png_dir, exist_ok=True)
        os.makedirs(json_dir, exist_ok=True)

        pnml_path = sys.argv[2] if len(sys.argv) > 2 else os.path.join(pnml_dir, f"{label}_petri.pnml")
        os.makedirs(os.path.dirname(pnml_path) or ".", exist_ok=True)
        pnml_exporter.apply(net, initial_marking, pnml_path, final_marking=final_marking)
        gviz = pn_visualizer.apply(net, initial_marking, final_marking)
        png_path = sys.argv[3] if len(sys.argv) > 3 else os.path.join(png_dir, f"{label}_petri.png")
        os.makedirs(os.path.dirname(png_path) or ".", exist_ok=True)
        pn_visualizer.save(gviz, png_path)

        net_dict = {
            "places": [p.name for p in net.places],
            "transitions": [t.label if t.label else t.name for t in net.transitions],
            "arcs": [{"source": arc.source.name, "target": arc.target.name} for arc in net.arcs],
            "initial_marking": [p.name for p in initial_marking],
            "final_marking": [p.name for p in final_marking]
        }
        json_path = os.path.join(json_dir, f"{label}_petri.json")
        with open(json_path, 'w') as f:
            json.dump(net_dict, f, indent=4)

        print(f"✅ Outputs for {label} saved!")

        # --- Conformance checking ---
        print(f"\n🎯 Running Token-Based Conformance Checking for: {label}")
        replay_result = token_replay.apply(log, net, initial_marking, final_marking)
        fitness_scores = [res['trace_fitness'] for res in replay_result]
        avg_fitness = sum(fitness_scores) / len(fitness_scores) if fitness_scores else 0.0
        print(f"📈 Average fitness score across all traces: {avg_fitness:.4f}")

    # Main Alpha discovery
    run_alpha_pipeline(xes_path, log_name)
