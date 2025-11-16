import os
import sys
import logging
import argparse
# Add project root to path
sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..')))
from lxml import etree as ET
from pm4py.objects.petri_net.importer import importer as pnml_importer
from tqdm import tqdm

logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s")

def generate_bpmn_tasks(net):
    bpmn_elements = []
    for trans in net.transitions:
        tid = f"elem_{abs(hash(trans))}"
        name = trans.label or trans.name or "Unnamed Task"
        lower_name = name.lower()
        if trans.label is None:
            if (trans in net.transitions and
                any(arc.source in net.places and arc.target == trans for arc in net.arcs) and
                any(arc.source == trans and arc.target in net.places for arc in net.arcs)):
                bpmn_elements.append(ET.Element("task", id=tid, name=name))
        else:
            if any(keyword in lower_name for keyword in ["submit", "request", "approve"]):
                task_type = "userTask"
            elif any(keyword in lower_name for keyword in ["handle", "process", "automate"]):
                task_type = "serviceTask"
            else:
                task_type = "task"
            bpmn_elements.append(ET.Element(task_type, id=tid, name=name))
    return bpmn_elements


def create_bpmn_elements(process, net, incoming_arcs, outgoing_arcs, NSMAP):
    id_map = {}
    for place in net.places:
        id_map[place] = f"place_{abs(hash(place))}"
    for trans in net.transitions:
        tid = f"elem_{abs(hash(trans))}"
        name = trans.label or trans.name or "Unnamed Task"
        lower_name = name.lower()
        # Determine if this transition should be a gateway (only if both split and join, not by label)
        is_gateway = (incoming_arcs[trans] > 1 and outgoing_arcs[trans] > 1)
        # Assign BPMN element type
        if is_gateway:
            elem = ET.SubElement(process, ET.QName(NSMAP[None], "exclusiveGateway"), id=tid, name=name)
            id_map[trans] = ('exclusiveGateway', tid)
            continue
        # Start and end events (based on arc counts)
        if incoming_arcs[trans] == 0 and outgoing_arcs[trans] > 0:
            elem = ET.SubElement(process, ET.QName(NSMAP[None], "startEvent"), id=tid, name=name)
            id_map[trans] = ('startEvent', tid)
            continue
        elif outgoing_arcs[trans] == 0 and incoming_arcs[trans] > 0:
            elem = ET.SubElement(process, ET.QName(NSMAP[None], "endEvent"), id=tid, name=name)
            id_map[trans] = ('endEvent', tid)
            continue
        # Assign userTask/serviceTask/task if label is not None and not gateway/event
        if trans.label is not None:
            if any(keyword in lower_name for keyword in ["submit", "request", "approve"]):
                task_type = "userTask"
            elif any(keyword in lower_name for keyword in ["handle", "process", "automate"]):
                task_type = "serviceTask"
            else:
                task_type = "task"
            elem = ET.SubElement(process, ET.QName(NSMAP[None], task_type), id=tid, name=name)
            id_map[trans] = (task_type, tid)
        else:
            # All others with no label (not gateway/event) are generic tasks
            elem = ET.SubElement(process, ET.QName(NSMAP[None], "task"), id=tid, name=name)
            id_map[trans] = ('task', tid)
    return id_map

def create_sequence_flows(process, net, id_map, NSMAP):
    transition_inputs = {t: [] for t in net.transitions}
    transition_outputs = {t: [] for t in net.transitions}
    for arc in net.arcs:
        if arc.source in net.places and arc.target in net.transitions:
            transition_inputs[arc.target].append(arc.source)
        elif arc.source in net.transitions and arc.target in net.places:
            transition_outputs[arc.source].append(arc.target)
    seen_flows = set()
    for src_trans in net.transitions:
        for place in transition_outputs[src_trans]:
            for tgt_trans in net.transitions:
                if place in transition_inputs[tgt_trans]:
                    src_type, sid = id_map[src_trans]
                    tgt_type, tid = id_map[tgt_trans]
                    flow_key = (sid, tid)
                    if flow_key not in seen_flows:
                        flow_id = f"flow_{sid}_to_{tid}"
                        seen_flows.add(flow_key)
                        ET.SubElement(process, ET.QName(NSMAP[None], "sequenceFlow"), id=flow_id, sourceRef=sid, targetRef=tid)
    return transition_inputs, transition_outputs

def layout_elements(
    bpmn_plane, net, id_map, transition_inputs, transition_outputs, NSMAP, height_task, width_event, height_event
):
    bpmndi = NSMAP["bpmndi"]
    omgdc = NSMAP["omgdc"]

    # --- NetworkX and Graphviz layout ---
    import networkx as nx
    from networkx.drawing.nx_agraph import graphviz_layout

    # Build a transition graph for layout
    G = nx.DiGraph()
    for src_trans in net.transitions:
        _, sid = id_map[src_trans]
        for place in transition_outputs[src_trans]:
            for tgt_trans in net.transitions:
                if place in transition_inputs[tgt_trans]:
                    _, tid = id_map[tgt_trans]
                    G.add_edge(sid, tid)

    # Compute layout using Graphviz (dot for hierarchical/layered layout)
    try:
        pos = graphviz_layout(G, prog="dot")
    except Exception:
        pos = nx.spring_layout(G)

    # Assign element layers for hierarchical layout
    layout_scale = 2.5
    shape_positions = {}
    element_layers = {}
    # Assign layers using dot y-coordinates if available
    y_layers = {}
    for trans in net.transitions:
        _, elem_id = id_map[trans]
        if elem_id in pos:
            # In dot, y increases downward; flip sign for top-down
            _, y = pos[elem_id]
            y_layers[elem_id] = y
    # Sort unique y values to assign layers
    sorted_y = sorted(set(y_layers.values()))
    y_to_layer = {y: i+1 for i, y in enumerate(sorted_y)}
    for trans in net.transitions:
        elem_type, elem_id = id_map[trans]
        if elem_type == "startEvent":
            layer = 0
        elif elem_type == "endEvent":
            layer = 99
        elif elem_id in y_layers:
            layer = y_to_layer[y_layers[elem_id]]
        else:
            layer = 1
        if layer not in element_layers:
            element_layers[layer] = []
        element_layers[layer].append((trans, elem_type, elem_id))
    # Assign shape positions and draw shapes
    for trans in net.transitions:
        _, elem_id = id_map[trans]
        if elem_id in pos:
            x, y = pos[elem_id]
            x = layout_scale * x + 600
            y = layout_scale * -y + 400  # Flip y for top-down
            shape_id = f"{elem_id}_di"
            name = trans.label or trans.name or "Unnamed Task"
            dynamic_width = min(max(100, len(name) * 6), 200)
            shape = ET.SubElement(bpmn_plane, ET.QName(bpmndi, "BPMNShape"), id=shape_id, bpmnElement=elem_id, isExpanded="true")
            fill_color = "#EAD1DC"
            shape.set("{http://bpmn.io/schema/bpmn/biocolor}stroke", "#000000")
            shape.set("{http://bpmn.io/schema/bpmn/biocolor}fill", fill_color)
            bounds = ET.SubElement(shape, ET.QName(omgdc, "Bounds"), x=str(x), y=str(y), width=str(dynamic_width), height=str(height_task))
            label = ET.SubElement(shape, ET.QName(bpmndi, "BPMNLabel"))
            label_bounds = ET.SubElement(label, ET.QName(omgdc, "Bounds"), x=str(x), y=str(y + height_task + 5), width=str(dynamic_width), height="20")
            shape_positions[elem_id] = (x, y)
    return element_layers, shape_positions

def add_start_and_end_events(process, bpmn_plane, element_layers, shape_positions, NSMAP, width_event, height_event):
    bpmndi = NSMAP["bpmndi"]
    omgdc = NSMAP["omgdc"]
    # Add start event
    start_event = ET.SubElement(process, ET.QName(NSMAP[None], "startEvent"), id="StartEvent_1", name="Start")
    start_event_di = ET.SubElement(bpmn_plane, ET.QName(bpmndi, "BPMNShape"), id="StartEvent_1_di", bpmnElement="StartEvent_1", isExpanded="true")
    start_event_di.set("isMarkerVisible", "true")
    start_event_di.set("{http://bpmn.io/schema/bpmn/biocolor}stroke", "#000000")
    start_event_di.set("{http://bpmn.io/schema/bpmn/biocolor}fill", "#FFFFFF")
    ET.SubElement(start_event_di, ET.QName(omgdc, "Bounds"), x="100", y="60", width=str(width_event), height=str(height_event))
    label = ET.SubElement(start_event_di, ET.QName(bpmndi, "BPMNLabel"))
    ET.SubElement(label, ET.QName(omgdc, "Bounds"), x="100", y=str(60 + height_event + 5), width=str(width_event), height="20")
    # Place startEvent at top, centered horizontally across all tasks
    start_events = element_layers.get(0, [])
    if start_events:
        trans, elem_type, elem_id = start_events[0]
        min_x = min((pos[0] for pos in shape_positions.values()), default=100)
        max_x = max((pos[0] for pos in shape_positions.values()), default=100)
        mid_x = (min_x + max_x) / 2 - width_event / 2
        y = 60
        shape_id = f"{elem_id}_di"
        # Insert check for existing shape IDs
        existing_shape_ids = {shape.get("id") for shape in bpmn_plane.findall(".//{http://www.omg.org/spec/BPMN/20100524/DI}BPMNShape")}
        if shape_id in existing_shape_ids:
            # Skip if shape already exists
            pass
        else:
            shape = ET.SubElement(bpmn_plane, ET.QName(bpmndi, "BPMNShape"), id=shape_id, bpmnElement=elem_id, isExpanded="true")
            shape.set("isMarkerVisible", "true")
            shape.set("{http://bpmn.io/schema/bpmn/biocolor}stroke", "#000000")
            shape.set("{http://bpmn.io/schema/bpmn/biocolor}fill", "#FFFFFF")
            bounds = ET.SubElement(shape, ET.QName(omgdc, "Bounds"), x=str(mid_x), y=str(y), width=str(width_event), height=str(height_event))
            label = ET.SubElement(shape, ET.QName(bpmndi, "BPMNLabel"))
            label_bounds = ET.SubElement(label, ET.QName(omgdc, "Bounds"), x=str(mid_x), y=str(y + height_event + 5), width=str(width_event), height="20")
            shape_positions[elem_id] = (mid_x, y)
    # Place endEvent at bottom, centered horizontally across all tasks
    end_events = element_layers.get(99, [])
    if end_events:
        trans, elem_type, elem_id = end_events[0]
        min_x = min((pos[0] for pos in shape_positions.values()), default=100)
        max_x = max((pos[0] for pos in shape_positions.values()), default=100)
        mid_x = (min_x + max_x) / 2 - width_event / 2
        max_y = max((pos[1] for pos in shape_positions.values()), default=100)
        y = max_y + 240
        shape_id = f"{elem_id}_di"
        # Insert check for existing shape IDs
        existing_shape_ids = {shape.get("id") for shape in bpmn_plane.findall(".//{http://www.omg.org/spec/BPMN/20100524/DI}BPMNShape")}
        if shape_id in existing_shape_ids:
            # Skip if shape already exists
            pass
        else:
            shape = ET.SubElement(bpmn_plane, ET.QName(bpmndi, "BPMNShape"), id=shape_id, bpmnElement=elem_id, isExpanded="true")
            shape.set("isMarkerVisible", "true")
            shape.set("{http://bpmn.io/schema/bpmn/biocolor}stroke", "#000000")
            shape.set("{http://bpmn.io/schema/bpmn/biocolor}fill", "#FFFFFF")
            bounds = ET.SubElement(shape, ET.QName(omgdc, "Bounds"), x=str(mid_x), y=str(y), width=str(width_event), height=str(height_event))
            label = ET.SubElement(shape, ET.QName(bpmndi, "BPMNLabel"))
            label_bounds = ET.SubElement(label, ET.QName(omgdc, "Bounds"), x=str(mid_x), y=str(y + height_event + 5), width=str(width_event), height="20")
            shape_positions[elem_id] = (mid_x, y)

def create_bpmn_from_petrinet(net, initial_marking, final_marking, output_file):
    NSMAP = {
        None: "http://www.omg.org/spec/BPMN/20100524/MODEL",
        "xsi": "http://www.w3.org/2001/XMLSchema-instance",
        "bpmndi": "http://www.omg.org/spec/BPMN/20100524/DI",
        "omgdc": "http://www.omg.org/spec/DD/20100524/DC",
        "omgdi": "http://www.omg.org/spec/DD/20100524/DI",
        "bioc": "http://bpmn.io/schema/bpmn/biocolor"
    }
    definitions = ET.Element("definitions", nsmap=NSMAP)
    definitions.set("id", "Definitions_1")
    definitions.set("targetNamespace", "http://bpmn.io/schema/bpmn")
    process = ET.SubElement(definitions, "process", id="Process_1", isExecutable="false")

    # 1. Generate BPMN task elements
    bpmn_elements = generate_bpmn_tasks(net)

    # 2. Calculate arc counts for transitions
    incoming_arcs = {t: 0 for t in net.transitions}
    outgoing_arcs = {t: 0 for t in net.transitions}
    for arc in net.arcs:
        if arc.source in net.places and arc.target in net.transitions:
            incoming_arcs[arc.target] += 1
        elif arc.source in net.transitions and arc.target in net.places:
            outgoing_arcs[arc.source] += 1

    # 3. Create BPMN elements and build id_map
    id_map = create_bpmn_elements(process, net, incoming_arcs, outgoing_arcs, NSMAP)

    # 4. Create sequence flows
    transition_inputs, transition_outputs = create_sequence_flows(process, net, id_map, NSMAP)

    # --- Insert exclusiveGateway after tasks with multiple outgoing flows in BPMN XML ---
    # Find all task elements with multiple outgoing sequence flows
    # (i.e., sourceRef used in >1 sequenceFlow)
    task_id_to_elem = {}
    for elem in process.findall("./*"):
        if elem.tag.endswith("task") or elem.tag.endswith("userTask") or elem.tag.endswith("serviceTask"):
            task_id_to_elem[elem.attrib["id"]] = elem
    # Count outgoing flows per task
    from collections import defaultdict
    outgoing_flows = defaultdict(list)
    for flow in process.findall("./sequenceFlow"):
        outgoing_flows[flow.attrib["sourceRef"]].append(flow)
    # Prepare modifications
    new_gateways = []
    new_sequence_flows = []
    flows_to_update = []
    for task_id, elem in task_id_to_elem.items():
        flows = outgoing_flows.get(task_id, [])
        if len(flows) > 1:
            # Insert exclusiveGateway after this task
            gateway_id = f"Gateway_{task_id}"
            gateway_name = f"Decision after {elem.attrib.get('name','')}"
            # Create the exclusiveGateway element
            gateway_elem = ET.Element("exclusiveGateway", id=gateway_id, name=gateway_name)
            new_gateways.append(gateway_elem)
            # Create a sequenceFlow from task to gateway
            flow_id = f"flow_{task_id}_to_gateway"
            seqflow_elem = ET.Element("sequenceFlow", id=flow_id, sourceRef=task_id, targetRef=gateway_id)
            new_sequence_flows.append(seqflow_elem)
            # Redirect all original outgoing flows to originate from the gateway instead
            for flow in flows:
                flow.attrib["sourceRef"] = gateway_id
    # Insert new gateways and sequenceFlows before </process>
    for gateway_elem in new_gateways:
        process.append(gateway_elem)
    for seqflow_elem in new_sequence_flows:
        process.append(seqflow_elem)

    # 5. Layout logic
    bpmndi = NSMAP["bpmndi"]
    bpmn_diagram = ET.Element(ET.QName(bpmndi, "BPMNDiagram"), id="BPMNDiagram_1")
    bpmn_plane = ET.SubElement(bpmn_diagram, ET.QName(bpmndi, "BPMNPlane"), id="BPMNPlane_1", bpmnElement="Process_1")
    height_task = 50
    width_event, height_event = 36, 36
    element_layers, shape_positions = layout_elements(
        bpmn_plane, net, id_map, transition_inputs, transition_outputs, NSMAP, height_task, width_event, height_event
    )

    # 6. Add start and end events
    add_start_and_end_events(process, bpmn_plane, element_layers, shape_positions, NSMAP, width_event, height_event)

    # 7. Draw sequence flows (edges) with elbow-style routing (horizontal-vertical or vertical-horizontal segments)
    omgdc = NSMAP["omgdc"]
    omgdi = NSMAP["omgdi"]
    width_task = 100
    seen_edges = set()
    for src_trans in tqdm(net.transitions, desc="Drawing sequence flows"):
        for place in transition_outputs[src_trans]:
            for tgt_trans in net.transitions:
                if place in transition_inputs[tgt_trans]:
                    src_type, sid = id_map[src_trans]
                    tgt_type, tid = id_map[tgt_trans]
                    flow_id = f"flow_{sid}_to_{tid}"
                    edge_id = f"{flow_id}_di"
                    if edge_id not in seen_edges:
                        edge_index = len(seen_edges)
                        seen_edges.add(edge_id)
                        edge = ET.SubElement(bpmn_plane, ET.QName(bpmndi, "BPMNEdge"), id=edge_id, bpmnElement=flow_id)
                        sx, sy = shape_positions[sid]
                        tx, ty = shape_positions[tid]
                        if src_type in ('startEvent', 'endEvent'):
                            sw = width_event
                            sh = height_event
                        else:
                            sw = width_task
                            sh = height_task
                        if tgt_type in ('startEvent', 'endEvent'):
                            tw = width_event
                            th = height_event
                        else:
                            tw = width_task
                            th = height_task
                        # Calculate anchor points
                        sx_right = sx + sw
                        sx_left = sx
                        sx_center = sx + sw / 2
                        sy_top = sy
                        sy_bottom = sy + sh
                        sy_center = sy + sh / 2
                        tx_right = tx + tw
                        tx_left = tx
                        tx_center = tx + tw / 2
                        ty_top = ty
                        ty_bottom = ty + th
                        ty_center = ty + th / 2
                        # Use elbow-style routing for all flows
                        if sx_right <= tx_left:
                            # Source to the left of target, route right then down/up then right
                            mid_x = (sx_right + tx_left) / 2
                            ET.SubElement(edge, ET.QName(omgdi, "waypoint"), x=str(sx_right), y=str(sy_center))
                            ET.SubElement(edge, ET.QName(omgdi, "waypoint"), x=str(mid_x), y=str(sy_center))
                            ET.SubElement(edge, ET.QName(omgdi, "waypoint"), x=str(mid_x), y=str(ty_center))
                            ET.SubElement(edge, ET.QName(omgdi, "waypoint"), x=str(tx_left), y=str(ty_center))
                        elif sx_left >= tx_right:
                            # Source to the right of target, route left then down/up then left
                            mid_x = (sx_left + tx_right) / 2
                            ET.SubElement(edge, ET.QName(omgdi, "waypoint"), x=str(sx_left), y=str(sy_center))
                            ET.SubElement(edge, ET.QName(omgdi, "waypoint"), x=str(mid_x), y=str(sy_center))
                            ET.SubElement(edge, ET.QName(omgdi, "waypoint"), x=str(mid_x), y=str(ty_center))
                            ET.SubElement(edge, ET.QName(omgdi, "waypoint"), x=str(tx_right), y=str(ty_center))
                        elif sy_bottom <= ty_top:
                            # Source above target, route down then right/left then down
                            mid_y = (sy_bottom + ty_top) / 2
                            ET.SubElement(edge, ET.QName(omgdi, "waypoint"), x=str(sx_center), y=str(sy_bottom))
                            ET.SubElement(edge, ET.QName(omgdi, "waypoint"), x=str(sx_center), y=str(mid_y))
                            ET.SubElement(edge, ET.QName(omgdi, "waypoint"), x=str(tx_center), y=str(mid_y))
                            ET.SubElement(edge, ET.QName(omgdi, "waypoint"), x=str(tx_center), y=str(ty_top))
                        elif sy_top >= ty_bottom:
                            # Source below target, route up then right/left then up
                            mid_y = (sy_top + ty_bottom) / 2
                            ET.SubElement(edge, ET.QName(omgdi, "waypoint"), x=str(sx_center), y=str(sy_top))
                            ET.SubElement(edge, ET.QName(omgdi, "waypoint"), x=str(sx_center), y=str(mid_y))
                            ET.SubElement(edge, ET.QName(omgdi, "waypoint"), x=str(tx_center), y=str(mid_y))
                            ET.SubElement(edge, ET.QName(omgdi, "waypoint"), x=str(tx_center), y=str(ty_bottom))
                        else:
                            # Default: from center to center via horizontal then vertical
                            mid_x = (sx_center + tx_center) / 2
                            ET.SubElement(edge, ET.QName(omgdi, "waypoint"), x=str(sx_center), y=str(sy_center))
                            ET.SubElement(edge, ET.QName(omgdi, "waypoint"), x=str(mid_x), y=str(sy_center))
                            ET.SubElement(edge, ET.QName(omgdi, "waypoint"), x=str(mid_x), y=str(ty_center))
                            ET.SubElement(edge, ET.QName(omgdi, "waypoint"), x=str(tx_center), y=str(ty_center))
    definitions.append(bpmn_diagram)
    for label_style in definitions.findall(".//{http://www.omg.org/spec/BPMN/20100524/DI}BPMNLabelStyle"):
        parent = label_style.getparent()
        if parent is not None:
            parent.remove(label_style)
    tree = ET.ElementTree(definitions)
    os.makedirs(os.path.dirname(output_file), exist_ok=True)
    tree.write(output_file, pretty_print=True, xml_declaration=True, encoding="UTF-8")
    logging.info(f"BPMN file saved to {output_file}")

def main():
    parser = argparse.ArgumentParser(description="Convert PNML Petri net to BPMN XML")
    parser.add_argument("input_pnml", help="Path to PNML input file")
    args = parser.parse_args()

    parts = os.path.normpath(args.input_pnml).split(os.sep)
    try:
        method_index = parts.index("petrinets") + 1
        method = parts[method_index]
    except (ValueError, IndexError):
        method = "other"
    output_dir = os.path.join("pipeline_ui", "outputs", "BPMN", method)
    os.makedirs(output_dir, exist_ok=True)
    output_path = os.path.join(output_dir, os.path.basename(args.input_pnml).replace(".pnml", ".bpmn"))
    logging.info(f"Loading Petri net from {args.input_pnml}...")
    net, im, fm = pnml_importer.apply(args.input_pnml)

    logging.info("Generating BPMN XML...")
    create_bpmn_from_petrinet(net, im, fm, output_path)

if __name__ == "__main__":
    main()
