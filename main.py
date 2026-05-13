import argparse
import subprocess
import sys


PIPELINES = {
    "raw": "raw_discovery_pipeline.py",
    "cleaned": "cleaned_discovery_pipeline.py",
    "enhanced": "master_pipeline.py",
    "clustered": "clustered_discovery_pipeline.py",
}


def run_command(command):
    print(f"Running: {' '.join(command)}")
    subprocess.run(command, check=True)


def main():
    parser = argparse.ArgumentParser(
        description="Run Alpha Miner enhancement project workflows."
    )
    parser.add_argument(
        "workflow",
        choices=[*PIPELINES.keys(), "ui"],
        help="Workflow to run: raw, cleaned, enhanced, clustered, or ui.",
    )
    parser.add_argument(
        "log_path",
        nargs="?",
        help="Path to the input .xes log. Not required for the ui workflow.",
    )
    args = parser.parse_args()

    if args.workflow == "ui":
        run_command([sys.executable, "pipeline_ui/app.py"])
        return

    if not args.log_path:
        parser.error(f"the {args.workflow!r} workflow requires log_path")

    run_command([sys.executable, PIPELINES[args.workflow], args.log_path])


if __name__ == "__main__":
    main()
