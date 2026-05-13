import subprocess
import os
from pathlib import Path

def run_script(script_path, args):
    command = ['python3', script_path] + args
    print(f"Running: {' '.join(command)}")
    subprocess.run(command, check=True)

def main(cleaned_xes_path):
    # Step 1: Run enhancement pipeline
    run_script('scripts/preprocessing/cleaned_enhancement_pipeline.py', [cleaned_xes_path])

    # Step 2: Derive output filename of the enhanced log
    base_name = Path(cleaned_xes_path).stem.replace('_cleaned', '')
    enhanced_log_path = f"data/processed/{base_name}_cleaned_fixed_optional_removed_normalized.xes"

    if not os.path.exists(enhanced_log_path):
        raise FileNotFoundError(f"Enhanced log not found at {enhanced_log_path}")

    # Step 3: Run discovery pipeline on enhanced log
    run_script('raw_discovery_pipeline.py', [enhanced_log_path])

    print("\n✅ Enhanced discovery pipeline completed successfully.")

if __name__ == '__main__':
    import sys
    if len(sys.argv) != 2:
        print("Usage: python enhanced_discovery_pipeline.py path/to/cleaned.xes")
    else:
        main(sys.argv[1])