import os
import sys
import subprocess
from pathlib import Path

if len(sys.argv) != 2:
    print("Usage: python cleaned_discovery_pipeline.py path/to/raw.xes")
    sys.exit(1)

raw_xes_path = Path(sys.argv[1]).resolve()
if not raw_xes_path.exists() or not raw_xes_path.suffix == ".xes":
    print("❌ Provided file is not a valid .xes log")
    sys.exit(1)

base_name = raw_xes_path.stem.replace(".xes", "") + "_cleaned"
cleaned_xes = Path(f"data/processed/{base_name}.xes")

print(f"\n🚀 Starting cleaned discovery pipeline for: {base_name}")

try:
    # Step 1: Clean the raw log
    print("\n🧹 Cleaning the raw XES log...")
    result_clean = subprocess.run([
        "python3", "scripts/preprocessing/clean_log.py", str(raw_xes_path)
    ], check=True)


    # cleaned_xes path is already defined above
    if not cleaned_xes.exists():
        raise FileNotFoundError(f"Cleaned XES log not found: {cleaned_xes}")

    # Step 2: Alpha Miner Discovery
    print("\n🔍 Running Alpha Miner discovery on cleaned log...")
    result_alpha = subprocess.run([
        "python3", "scripts/analysis/alpha_baseline_discovery.py", str(cleaned_xes)
    ], check=True, capture_output=True)
    print(result_alpha.stdout.decode())
    print(result_alpha.stderr.decode())

    # Step 3: Inductive Miner Discovery
    print("\n🔍 Running Inductive Miner discovery on cleaned log...")
    result_inductive = subprocess.run([
        "python3", "scripts/analysis/inductive_miner.py", str(cleaned_xes)
    ], check=True, capture_output=True)
    print(result_inductive.stdout.decode())
    print(result_inductive.stderr.decode())

    # Step 4: DFG Discovery
    print("\n🔍 Running DFG discovery on cleaned log...")
    result_dfg = subprocess.run([
        "python3", "scripts/analysis/dfg_discovery.py", str(cleaned_xes)
    ], check=True)
    print(f"📁 Expected DFG Discovery outputs saved to: output/dfg")

    print("\n✅ All discovery methods on cleaned log completed successfully!")

    # Step 5: Petri Net Comparison
    print("\n📊 Running Petri net comparison...")
    petri_compare_cmd = [
        "python3",
        "scripts/evaluation/petri_compare.py",
        str(cleaned_xes),
        f"AlphaMiner:output/petrinets/alpha/{base_name}/pnml/{base_name}_petri.pnml",
        f"Inductive:output/petrinets/inductive/{base_name}/pnml/{base_name}_inductive.pnml",
        f"DFG:output/petrinets/dfg/pnml/{base_name}_dfg_petri.pnml"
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

except subprocess.CalledProcessError as e:
    print(f"\n❌ Error while running a subprocess:")
    print(f"   Command: {e.cmd}")
    print(f"   Return code: {e.returncode}")
    if e.output:
        print(f"   Output: {e.output.decode('utf-8')}")
    if e.stderr:
        print(f"   Stderr: {e.stderr.decode('utf-8')}")
    sys.exit(1)

except Exception as e:
    print(f"\n❌ Unexpected error: {e}")
    sys.exit(1)
