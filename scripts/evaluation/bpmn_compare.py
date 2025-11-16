import xml.etree.ElementTree as ET
import os
import csv

def parse_bpmn_file(file_path):
    tree = ET.parse(file_path)
    root = tree.getroot()

    ns = {'bpmn': 'http://www.omg.org/spec/BPMN/20100524/MODEL'}

    stats = {
        'Tasks': len(root.findall('.//bpmn:task', ns)),
        'Gateways': len(root.findall('.//bpmn:exclusiveGateway', ns)),
        'StartEvents': len(root.findall('.//bpmn:startEvent', ns)),
        'EndEvents': len(root.findall('.//bpmn:endEvent', ns)),
        'SequenceFlows': len(root.findall('.//bpmn:sequenceFlow', ns)),
        'CallActivities': len(root.findall('.//bpmn:callActivity', ns)),
        'SubProcesses': len(root.findall('.//bpmn:subProcess', ns)),
    }

    return stats

def compare_models(file_paths):
    comparison = {}
    for file_path in file_paths:
        model_name = os.path.basename(file_path)
        stats = parse_bpmn_file(file_path)
        comparison[model_name] = stats

    return comparison

# Example usage:
if __name__ == "__main__":
    bpmn_files = [
        "outputs/BPMN/RequestForPayment_petri.bpmn",
        "outputs/Inductive-BPMN/RequestForPayment_cleaned_inductive.bpmn",
        "outputs/BPMN/RequestForPayment_cleaned_clustered_subclustered_dfg_petri.bpmn",
        "outputs/BPMN/RequestForPayment_cleaned_fixed_optional_removed_normalized_petri.bpmn"
    ]

    results = compare_models(bpmn_files)
    for model, stats in results.items():
        print(f"\nModel: {model}")
        for k, v in stats.items():
            print(f"  {k}: {v}")

    # Export to CSV
    import csv

    # Derive base name from the first input file
    base_name = os.path.splitext(os.path.basename(bpmn_files[0]))[0]
    output_dir = "evaluation/BPMN_comparisons"
    os.makedirs(output_dir, exist_ok=True)
    output_file = os.path.join(output_dir, f"{base_name}_bpmn_comparison.csv")

    element_types = list(next(iter(results.values())).keys())

    with open(output_file, mode='w', newline='') as csv_file:
        writer = csv.writer(csv_file)
        writer.writerow(["Element"] + list(results.keys()))
        for element in element_types:
            row = [element] + [results[model][element] for model in results]
            writer.writerow(row)

    print(f"\nComparison exported to {output_file}")