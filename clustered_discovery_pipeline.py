import os
import subprocess
from pathlib import Path

def run_script(script_path, args=[]):
    command = ['python3', script_path] + args
    print(f"Running: {' '.join(command)}")
    subprocess.run(command, check=True)

def main(xes_path):
    base_file = Path(xes_path).stem.replace('.xes', '')
    base_name = base_file.replace('.xes', '').replace('_cleaned', '')
    
    # Step 1: Run clustering scripts
    clustered_csv = f"data/processed/{base_name}_cleaned_clustered.csv"
    run_script('scripts/clustering/auto_cluster.py', [xes_path])
    run_script('scripts/clustering/clustering.py', [xes_path])

    # Step 2: Run subclustering script
    subclustered_csv = f"data/processed/{base_name}_cleaned_clustered_subclustered.csv"
    run_script('scripts/clustering/subcluster_mapper.py', [clustered_csv])

    # Step 3: Build layered graph
    run_script('scripts/visualization/layered_graph_builder.py', [subclustered_csv])

    # Step 4: Run 3 discovery algorithms (calling each separately)
    clustered_subclustered_xes = f"data/processed/{base_name}_cleaned_clustered_subclustered.xes"
    run_script('scripts/analysis/alpha_baseline_discovery.py', [clustered_subclustered_xes])
    run_script('scripts/analysis/inductive_miner.py', [clustered_subclustered_xes])
    run_script('scripts/analysis/dfg_discovery.py', [clustered_subclustered_xes])

    # Step 5: Evaluate and compare Petri nets
    output_dir = f"evaluation/{base_name}_cleaned_clustered_subclustered/petri_comparison"
    os.makedirs(output_dir, exist_ok=True)
    print("\n📊 Running Petri net comparison...")
    petri_compare_cmd = [
        "python3",
        "scripts/evaluation/petri_compare.py",
        clustered_subclustered_xes,
        f"AlphaMiner:output/petrinets/alpha/{base_name}_cleaned_clustered_subclustered/pnml/{base_name}_cleaned_clustered_subclustered_petri.pnml",
        f"Inductive:output/petrinets/inductive/{base_name}_cleaned_clustered_subclustered/pnml/{base_name}_cleaned_clustered_subclustered_inductive.pnml",
        f"DFG:output/petrinets/dfg/pnml/{base_name}_cleaned_clustered_subclustered_dfg_petri.pnml"
    ]
    try:
        result_compare = subprocess.run(petri_compare_cmd, check=True, capture_output=True)
        print(result_compare.stdout.decode())
        print(result_compare.stderr.decode())
        print("📊 Petri net comparison completed successfully!")
    except subprocess.CalledProcessError as e:
        print(f"\n❌ Error while running Petri net comparison:")
        print(f"   Command: {e.cmd}")
        print(f"   Return code: {e.returncode}")
        if e.output:
            print(f"   Output: {e.output.decode('utf-8')}")
        if e.stderr:
            print(f"   Stderr: {e.stderr.decode('utf-8')}")

    print("\nPipeline completed successfully.")

if __name__ == '__main__':
    import sys
    if len(sys.argv) != 2:
        print("Usage: python run_full_pipeline.py path/to/cleaned.xes")
    else:
        main(sys.argv[1])