import os
import sys
import subprocess
from pathlib import Path

if len(sys.argv) != 2:
    print("Usage: python cleaned_enhancement_pipeline.py path/to/cleaned.xes")
    sys.exit(1)

cleaned_xes_path = Path(sys.argv[1]).resolve()
if not cleaned_xes_path.exists() or not cleaned_xes_path.suffix == ".xes":
    print("❌ Provided file is not a valid .xes log")
    sys.exit(1)

base_name = cleaned_xes_path.stem.replace(".xes", "")
base_dir = cleaned_xes_path.parent
retry_output = base_dir / f"{base_name}_fixed.xes"
optional_output = base_dir / f"{base_name}_fixed_optional_removed.xes"
normalized_output = base_dir / f"{base_name}_fixed_optional_removed_normalized.xes"

print(f"🚀 Starting enhancement pipeline for: {base_name}")

try:
    # Step 1: Retry Loop Fixer
    print("\n🔁 Running Retry Loop Fixer...")
    result_retry = subprocess.run([
        "python3", "scripts/preprocessing/retry_loop_fixer.py", str(cleaned_xes_path)
    ], check=True, capture_output=True)
    print(result_retry.stdout.decode())
    print(result_retry.stderr.decode())
    if not retry_output.exists():
        raise FileNotFoundError(f"Expected retry loop output not found: {retry_output}")

    # Step 2: Optional Steps Handler
    print("\n🔍 Running Optional Steps Handler...")
    result_optional = subprocess.run([
        "python3", "scripts/preprocessing/optional_steps_handler.py", str(retry_output)
    ], check=True, capture_output=True)
    print(result_optional.stdout.decode())
    print(result_optional.stderr.decode())
    if not optional_output.exists():
        raise FileNotFoundError(f"Expected optional step output not found: {optional_output}")

    # Step 3: Trace Normalizer
    print("\n🔄 Running Trace Normalizer...")
    result_normalizer = subprocess.run([
        "python3", "scripts/preprocessing/trace_normalizer.py", str(optional_output)
    ], check=True, capture_output=True)
    print(result_normalizer.stdout.decode())
    print(result_normalizer.stderr.decode())
    if not normalized_output.exists():
        raise FileNotFoundError(f"Expected normalized output not found: {normalized_output}")

    print(f"\n✅ All enhancement steps completed successfully! Final output: {normalized_output}")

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
