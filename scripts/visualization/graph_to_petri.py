import os
import networkx as nx
from pm4py.objects.petri_net.obj import PetriNet, Marking
from pm4py.objects.petri_net.utils import petri_utils
from pm4py.objects.petri_net.exporter import exporter as pnml_exporter
from pm4py.objects.petri_net.exporter.variants import pnml as pnml_exporter_variant
import pickle

def convert_graph_to_petri(G, output_file="output/petrinets/clustered/layered_graph.pnml"):
    net = PetriNet("LayeredGraphNet")
    transitions = {}
    places = {}

    # Create transitions for each node
    for node in G.nodes:
        t = PetriNet.Transition(node, node)
        net.transitions.add(t)
        transitions[node] = t

    # Create places and arcs based on edges
    for source, target in G.edges:
        place_name = f"p_{source}_{target}"
        p = PetriNet.Place(place_name)
        net.places.add(p)
        places[place_name] = p
        petri_utils.add_arc_from_to(transitions[source], p, net)
        petri_utils.add_arc_from_to(p, transitions[target], net)

    # Define default initial and final markings
    initial_marking = Marking()
    final_marking = Marking()

    # Use heuristics to set start and end transitions
    if "Synthetic Start" in transitions:
        start_transition = transitions["Synthetic Start"]
        start_place = PetriNet.Place("start")
        net.places.add(start_place)
        petri_utils.add_arc_from_to(start_place, start_transition, net)
        assert isinstance(start_place, PetriNet.Place), f"Expected PetriNet.Place, got {type(start_place)}"
        initial_marking[start_place] = 1

    if "Synthetic End" in transitions:
        end_transition = transitions["Synthetic End"]
        end_place = PetriNet.Place("end")
        net.places.add(end_place)
        petri_utils.add_arc_from_to(end_transition, end_place, net)
        assert isinstance(end_place, PetriNet.Place), f"Expected PetriNet.Place, got {type(end_place)}"
        final_marking[end_place] = 1

    print("🧪 Initial Marking:", initial_marking)
    print("🧪 Final Marking:", final_marking)
    print("🧪 Places:", list(places.keys()))


    os.makedirs(os.path.dirname(output_file), exist_ok=True)
    pnml_exporter_variant.export_net(net, initial_marking, output_file, final_marking=final_marking)
    print(f"✅ Petri net exported to: {output_file}")
    return net, initial_marking, final_marking

if __name__ == "__main__":
    import sys
    if len(sys.argv) != 2:
        print("Usage: python graph_to_petri.py path/to/graph.pickle")
        exit(1)

    input_pickle_path = sys.argv[1]
    base_name = os.path.splitext(os.path.basename(input_pickle_path))[0]
    output_path = os.path.join("output", "petrinets", "clustered", f"{base_name}.pnml")
    os.makedirs(os.path.dirname(output_path), exist_ok=True)

    with open(input_pickle_path, "rb") as f:
        G = pickle.load(f)

    net, initial_marking, final_marking = convert_graph_to_petri(G, output_path)

    from pm4py.visualization.petri_net import visualizer as pn_visualizer

    # Visualize and save the Petri net diagram
    gviz = pn_visualizer.apply(net, initial_marking, final_marking)
    gviz.format = "png"
    vis_output_path = os.path.join("output", "visuals", f"{base_name}_petri.png")
    os.makedirs(os.path.dirname(vis_output_path), exist_ok=True)
    pn_visualizer.save(gviz, vis_output_path)
    print(f"📸 Petri net visualization saved to: {vis_output_path}")

    vis_pnml_output_path = os.path.join("output", "petrinets", "clustered", f"{base_name}_petri.pnml")
    pnml_exporter_variant.export_net(net, initial_marking, vis_pnml_output_path, final_marking=final_marking)
    print(f"📝 Petri net PNML saved to: {vis_pnml_output_path}")