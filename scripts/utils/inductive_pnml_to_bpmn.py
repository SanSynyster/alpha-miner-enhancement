import os
import sys
import logging
import argparse
# Add project root to path
sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..')))
from lxml import etree as ET
from pm4py.objects.petri_net.importer import importer as pnml_importer
from tqdm import tqdm
import networkx as nx

logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s")

def generate_bpmn_tasks(net):
    bpmn_elements = []
    for trans in net.transitions:
        tid = f"elem_{abs(hash(trans))}"
        name = trans.label or trans.name or "Unnamed Task"
        # lower_name = name.lower()  # Not used
        if trans.label is None:
            if (trans in net.transitions and
                any(arc.source in net.places and arc.target == trans for arc in net.arcs) and
                any(arc.source == trans and arc.target in net.places for arc in net.arcs)):
                bpmn_elements.append(ET.Element("task", id=tid, name=name))
        else:
            lower_name = name.lower()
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
        # Insert exclusiveGateway logic before current logic for creating tasks
        if incoming_arcs[trans] > 1 and outgoing_arcs[trans] == 1:
            elem = ET.SubElement(process, ET.QName(NSMAP[None], "exclusiveGateway"), id=tid, name=name)
            id_map[trans] = ('exclusiveGateway', tid)
            continue
        elif outgoing_arcs[trans] > 1 and incoming_arcs[trans] == 1:
            elem = ET.SubElement(process, ET.QName(NSMAP[None], "exclusiveGateway"), id=tid, name=name)
            id_map[trans] = ('exclusiveGateway', tid)
            continue
        if trans.label is None:
            if incoming_arcs[trans] == 0 and outgoing_arcs[trans] > 0:
                elem = ET.SubElement(process, ET.QName(NSMAP[None], "startEvent"), id=tid, name=name)
                id_map[trans] = ('startEvent', tid)
            elif outgoing_arcs[trans] == 0 and incoming_arcs[trans] > 0:
                elem = ET.SubElement(process, ET.QName(NSMAP[None], "endEvent"), id=tid, name=name)
                id_map[trans] = ('endEvent', tid)
            else:
                elem = ET.SubElement(process, ET.QName(NSMAP[None], "task"), id=tid, name=name)
                id_map[trans] = ('task', tid)
        else:
            if any(keyword in lower_name for keyword in ["submit", "request", "approve"]):
                task_type = "userTask"
            elif any(keyword in lower_name for keyword in ["handle", "process", "automate"]):
                task_type = "serviceTask"
            else:
                task_type = "task"
            elem = ET.SubElement(process, ET.QName(NSMAP[None], task_type), id=tid, name=name)
            id_map[trans] = (task_type, tid)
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

    # Create directed graph of transitions for layout
    G = nx.DiGraph()
    for trans in net.transitions:
        _, trans_id = id_map[trans]
        G.add_node(trans_id)
    for src_trans in net.transitions:
        _, sid = id_map[src_trans]
        for place in transition_outputs[src_trans]:
            for tgt_trans in net.transitions:
                if place in transition_inputs[tgt_trans]:
                    _, tid = id_map[tgt_trans]
                    G.add_edge(sid, tid)

    # Compute layout positions using Graphviz 'dot' layout
    from networkx.drawing.nx_agraph import graphviz_layout
    pos = graphviz_layout(G, prog='dot')

    layout_scale = 1.5  # Increase to spread elements apart

    shape_positions = {}
    for trans in net.transitions:
        elem_type, elem_id = id_map[trans]
        name = trans.label or trans.name or "Unnamed Task"
        if elem_id in pos:
            x, y = pos[elem_id]
            x = layout_scale * x + 400
            y = layout_scale * -y + 300  # invert y and scale
        else:
            x, y = 400, 300
        shape_id = f"{elem_id}_di"
        dynamic_width = min(max(100, len(name) * 6), 200)

        shape = ET.SubElement(bpmn_plane, ET.QName(bpmndi, "BPMNShape"), id=shape_id, bpmnElement=elem_id, isExpanded="true")
        bounds = ET.SubElement(shape, ET.QName(omgdc, "Bounds"), x=str(x), y=str(y), width=str(dynamic_width), height=str(height_task))
        label = ET.SubElement(shape, ET.QName(bpmndi, "BPMNLabel"))
        ET.SubElement(label, ET.QName(omgdc, "Bounds"), x=str(x), y=str(y + height_task + 5), width=str(dynamic_width), height="20")
        shape_positions[elem_id] = (x, y)

    # Group by layer type
    element_layers = {0: [], 99: []}
    for trans in net.transitions:
        elem_type, elem_id = id_map[trans]
        if elem_type == "startEvent":
            element_layers[0].append((trans, elem_type, elem_id))
        elif elem_type == "endEvent":
            element_layers[99].append((trans, elem_type, elem_id))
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
    # (Removed lanes and cluster logic)

    # 3. Calculate arc counts for transitions
    incoming_arcs = {t: 0 for t in net.transitions}
    outgoing_arcs = {t: 0 for t in net.transitions}
    for arc in net.arcs:
        if arc.source in net.places and arc.target in net.transitions:
            incoming_arcs[arc.target] += 1
        elif arc.source in net.transitions and arc.target in net.places:
            outgoing_arcs[arc.source] += 1

    # Handle initial marking (places with tokens)
    for place in initial_marking if isinstance(initial_marking, (set, list)) else initial_marking.keys():
        pass  # (preserve for future logic or logging if needed)

    # Handle final marking (places with tokens)
    for place in final_marking if isinstance(final_marking, (set, list)) else final_marking.keys():
        pass  # (preserve for future logic or logging if needed)

    # 4. Create BPMN elements and build id_map
    id_map = create_bpmn_elements(process, net, incoming_arcs, outgoing_arcs, NSMAP)

    # 5. Create sequence flows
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

    # 6. Layout logic
    bpmndi = NSMAP["bpmndi"]
    bpmn_diagram = ET.Element(ET.QName(bpmndi, "BPMNDiagram"), id="BPMNDiagram_1")
    bpmn_plane = ET.SubElement(bpmn_diagram, ET.QName(bpmndi, "BPMNPlane"), id="BPMNPlane_1", bpmnElement="Process_1")
    height_task = 50
    width_event, height_event = 36, 36
    element_layers, shape_positions = layout_elements(
        bpmn_plane, net, id_map, transition_inputs, transition_outputs, NSMAP, height_task, width_event, height_event
    )

    # 7. Add start and end events
    add_start_and_end_events(process, bpmn_plane, element_layers, shape_positions, NSMAP, width_event, height_event)

    # 8. Draw sequence flows (edges)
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
                        special_flows = {
                            "flow_elem_4892150032_to_elem_4892149264",
                            "flow_elem_4892150032_to_elem_4892150416",
                            "flow_elem_4892150416_to_elem_4892149264",
                            "flow_elem_4892150512_to_elem_4892149264"
                        }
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
                        if flow_id in special_flows:
                            if sx_right <= tx_left:
                                start_x = sx_right
                                start_y = sy_center
                                end_x = tx_left
                                end_y = ty_center
                                if abs(start_y - end_y) > 10:
                                    mid_x = (start_x + end_x) / 2
                                    ET.SubElement(edge, ET.QName(omgdi, "waypoint"), x=str(start_x), y=str(start_y))
                                    ET.SubElement(edge, ET.QName(omgdi, "waypoint"), x=str(mid_x), y=str(start_y))
                                    ET.SubElement(edge, ET.QName(omgdi, "waypoint"), x=str(mid_x), y=str(end_y))
                                    ET.SubElement(edge, ET.QName(omgdi, "waypoint"), x=str(end_x), y=str(end_y))
                                else:
                                    ET.SubElement(edge, ET.QName(omgdi, "waypoint"), x=str(start_x), y=str(start_y))
                                    ET.SubElement(edge, ET.QName(omgdi, "waypoint"), x=str(end_x), y=str(end_y))
                            elif sx_left >= tx_right:
                                start_x = sx_left
                                start_y = sy_center
                                end_x = tx_right
                                end_y = ty_center
                                if abs(start_y - end_y) > 10:
                                    mid_x = (start_x + end_x) / 2
                                    ET.SubElement(edge, ET.QName(omgdi, "waypoint"), x=str(start_x), y=str(start_y))
                                    ET.SubElement(edge, ET.QName(omgdi, "waypoint"), x=str(mid_x), y=str(start_y))
                                    ET.SubElement(edge, ET.QName(omgdi, "waypoint"), x=str(mid_x), y=str(end_y))
                                    ET.SubElement(edge, ET.QName(omgdi, "waypoint"), x=str(end_x), y=str(end_y))
                                else:
                                    ET.SubElement(edge, ET.QName(omgdi, "waypoint"), x=str(start_x), y=str(start_y))
                                    ET.SubElement(edge, ET.QName(omgdi, "waypoint"), x=str(end_x), y=str(end_y))
                            else:
                                if sy_bottom <= ty_top:
                                    start_x = sx_center
                                    start_y = sy_bottom
                                    end_x = tx_center
                                    end_y = ty_top
                                    if abs(start_x - end_x) > 10:
                                        mid_y = (start_y + end_y) / 2
                                        ET.SubElement(edge, ET.QName(omgdi, "waypoint"), x=str(start_x), y=str(start_y))
                                        ET.SubElement(edge, ET.QName(omgdi, "waypoint"), x=str(start_x), y=str(mid_y))
                                        ET.SubElement(edge, ET.QName(omgdi, "waypoint"), x=str(end_x), y=str(mid_y))
                                        ET.SubElement(edge, ET.QName(omgdi, "waypoint"), x=str(end_x), y=str(end_y))
                                    else:
                                        ET.SubElement(edge, ET.QName(omgdi, "waypoint"), x=str(start_x), y=str(start_y))
                                        ET.SubElement(edge, ET.QName(omgdi, "waypoint"), x=str(end_x), y=str(end_y))
                                else:
                                    ET.SubElement(edge, ET.QName(omgdi, "waypoint"), x=str(sx_center), y=str(sy_center))
                                    ET.SubElement(edge, ET.QName(omgdi, "waypoint"), x=str(tx_center), y=str(ty_center))
                        else:
                            if sx_right <= tx_left:
                                start_x = sx_right
                                start_y = sy_center
                                end_x = tx_left
                                end_y = ty_center
                                if abs(start_y - end_y) > 10:
                                    mid_x = (start_x + end_x) / 2
                                    ET.SubElement(edge, ET.QName(omgdi, "waypoint"), x=str(start_x), y=str(start_y))
                                    ET.SubElement(edge, ET.QName(omgdi, "waypoint"), x=str(mid_x), y=str(start_y))
                                    ET.SubElement(edge, ET.QName(omgdi, "waypoint"), x=str(mid_x), y=str(end_y))
                                    ET.SubElement(edge, ET.QName(omgdi, "waypoint"), x=str(end_x), y=str(end_y))
                                else:
                                    ET.SubElement(edge, ET.QName(omgdi, "waypoint"), x=str(start_x), y=str(start_y))
                                    ET.SubElement(edge, ET.QName(omgdi, "waypoint"), x=str(end_x), y=str(end_y))
                            elif sy_bottom <= ty_top:
                                start_x = sx_center
                                start_y = sy_bottom
                                end_x = tx_center
                                end_y = ty_top
                                if abs(start_x - end_x) > 10:
                                    mid_y = (start_y + end_y) / 2
                                    ET.SubElement(edge, ET.QName(omgdi, "waypoint"), x=str(start_x), y=str(start_y))
                                    ET.SubElement(edge, ET.QName(omgdi, "waypoint"), x=str(start_x), y=str(mid_y))
                                    ET.SubElement(edge, ET.QName(omgdi, "waypoint"), x=str(end_x), y=str(mid_y))
                                    ET.SubElement(edge, ET.QName(omgdi, "waypoint"), x=str(end_x), y=str(end_y))
                                else:
                                    ET.SubElement(edge, ET.QName(omgdi, "waypoint"), x=str(start_x), y=str(start_y))
                                    ET.SubElement(edge, ET.QName(omgdi, "waypoint"), x=str(end_x), y=str(end_y))
                            else:
                                ET.SubElement(edge, ET.QName(omgdi, "waypoint"), x=str(sx_center), y=str(sy_center))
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
    parser.add_argument("output_bpmn", nargs="?", help="Optional BPMN output path")
    args = parser.parse_args()

    output_path = args.output_bpmn or os.path.join("outputs", "Inductive-BPMN", os.path.basename(args.input_pnml).replace(".pnml", ".bpmn"))
    logging.info(f"Loading Petri net from {args.input_pnml}...")
    net, im, fm = pnml_importer.apply(args.input_pnml)

    logging.info("Generating BPMN XML...")
    create_bpmn_from_petrinet(net, im, fm, output_path)

if __name__ == "__main__":
    main()
