import os
import sys
import subprocess
from pathlib import Path

if len(sys.argv) != 2:
    print("Usage: python raw_discovery_pipeline.py path/to/raw.xes")
    sys.exit(1)

xes_path = Path(sys.argv[1]).resolve()
if not xes_path.exists() or not xes_path.suffix == ".xes":
    print("❌ Provided file is not a valid .xes log")
    sys.exit(1)

base_name = xes_path.stem.replace(".xes", "")
output_dir = Path("output/petrinets/raw_pipeline")
alpha_dir = output_dir / "alpha"
inductive_dir = output_dir / "inductive"
clustered_dir = output_dir / "clustered"
for d in [alpha_dir, inductive_dir, clustered_dir]:
    d.mkdir(parents=True, exist_ok=True)

print(f"🚀 Starting discovery pipeline for: {base_name}")

try:
    # Step 1: Alpha Miner
    print("\n🔍 Running Alpha Miner discovery...")
    result_alpha = subprocess.run([
        "python3", "scripts/analysis/alpha_baseline_discovery.py", str(xes_path), str(alpha_dir)
    ], check=True, capture_output=True)
    print(result_alpha.stdout.decode())
    print(result_alpha.stderr.decode())
    print(f"📁 Expected Alpha Miner outputs saved to: {alpha_dir}")

    # Step 2: Inductive Miner
    print("\n🔍 Running Inductive Miner discovery...")
    result_inductive = subprocess.run([
        "python3", "scripts/analysis/inductive_miner.py", str(xes_path), str(inductive_dir)
    ], check=True, capture_output=True)
    print(result_inductive.stdout.decode())
    print(result_inductive.stderr.decode())
    print(f"📁 Expected Inductive Miner outputs saved to: {inductive_dir}")

    # Step 3: DFG Discovery
    print("\n🔍 Running DFG discovery...")

    result_dfg = subprocess.run([
    "python3", "scripts/analysis/dfg_discovery.py", str(xes_path)
    ], check=True)
    print(f"📁 Expected DFG Discovery outputs saved to: output/dfg")

    print("\n✅ All discovery methods completed successfully!")

    # Step 4: Compare the discovered Petri nets
    print("\n📊 Running Petri net comparison...")

    petri_compare_cmd = [
        "python3",
        "scripts/evaluation/petri_compare.py",
        str(xes_path),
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