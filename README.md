# Alpha Miner Enhancement Project

This project experiments with enhancements to Alpha Miner process discovery for noisy or complex event logs. It combines cleaning, trace normalization, semantic clustering, LLM-assisted labeling, Petri-net/BPMN export, and comparison against DFG and Inductive Miner outputs.

## Goals

- Improve Alpha Miner results on real-world `.xes` event logs.
- Clean, normalize, and structure raw event logs before discovery.
- Detect retry loops, optional steps, rare variants, timestamp issues, and noisy activities.
- Apply semantic clustering and subclustering to group similar activities.
- Use Ollama/Mistral for local LLM-assisted classification and labeling.
- Compare enhanced Alpha Miner models with standard Alpha, DFG, and Inductive Miner outputs.

## Requirements

- Python 3.9+
- PM4Py and Python packages from `requirements.txt`
- Ollama CLI for LLM-assisted steps
- Mistral model via Ollama: `ollama run mistral`
- Graphviz/system rendering support for Petri-net visualizations

Install Python dependencies:

```bash
pip install -r requirements.txt
```

Check the local environment:

```bash
python3 scripts/utils/check_requirements.py
```

## Project Structure

```text
├── main.py                         # Workflow dispatcher
├── raw_discovery_pipeline.py        # Discovery on an existing log
├── cleaned_discovery_pipeline.py    # Clean raw log, then discover models
├── clustered_discovery_pipeline.py  # Cluster/subcluster, then discover models
├── master_pipeline.py               # Enhancement pipeline, then discovery
├── scripts/                         # Canonical implementation
│   ├── preprocessing/               # Cleaning, retry loops, optional steps, normalization
│   ├── clustering/                  # Auto clustering and subclustering
│   ├── analysis/                    # Alpha, DFG, and Inductive discovery
│   ├── evaluation/                  # Model and log comparison tools
│   ├── utils/                       # Conversion, deployment, validation helpers
│   └── visualization/               # Layered graph and Petri graph utilities
├── pipeline_ui/                     # Flask UI and thin wrappers into scripts/
├── output/                          # Generated CLI models and visualizations
├── reports/                         # Generated diagnostics and analysis reports
└── logs/                            # Runtime logs and LLM failure logs
```

`scripts/` is the source of truth. The scripts in `pipeline_ui/` are wrappers used by the Flask app so UI execution stays aligned with the canonical implementation.

## Run Workflows

Use `main.py` for common workflows:

```bash
python3 main.py raw path/to/log.xes
python3 main.py cleaned path/to/raw_log.xes
python3 main.py enhanced path/to/cleaned_log.xes
python3 main.py clustered path/to/cleaned_log.xes
python3 main.py ui
```

You can also call individual pipelines directly:

```bash
python3 raw_discovery_pipeline.py path/to/log.xes
python3 cleaned_discovery_pipeline.py path/to/raw_log.xes
python3 master_pipeline.py path/to/cleaned_log.xes
python3 clustered_discovery_pipeline.py path/to/cleaned_log.xes
```

## Run Individual Steps

Clean a raw XES log:

```bash
python3 scripts/preprocessing/clean_log.py path/to/raw_log.xes
```

Run Alpha Miner discovery:

```bash
python3 scripts/analysis/alpha_baseline_discovery.py data/processed/log_cleaned.xes
```

Run DFG discovery:

```bash
python3 scripts/analysis/dfg_discovery.py data/processed/log_cleaned.xes
```

Run Inductive Miner discovery:

```bash
python3 scripts/analysis/inductive_miner.py data/processed/log_cleaned.xes
```

Run the enhancement sequence on an already-cleaned log:

```bash
python3 scripts/preprocessing/cleaned_enhancement_pipeline.py data/processed/log_cleaned.xes
```

## Web UI

Start the Flask UI:

```bash
python3 pipeline_ui/app.py
```

The UI supports `.xes` upload, optional cleaning/enhancement/clustering, Alpha/DFG/Inductive discovery, PNML/PNG downloads, BPMN conversion, and Camunda deployment.

## Outputs

Generated artifacts are written to these locations:

- `output/petrinets/`: CLI Petri nets, PNML, PNG, JSON, and BPMN outputs.
- `pipeline_ui/outputs/`: UI-generated outputs.
- `reports/`: cleaning diagnostics, timestamp reports, DFG comparisons, trace variants, clustering reports, and evaluation data.
- `logs/`: runtime diagnostics and LLM failure logs.

## Notes

- LLM-assisted steps require Ollama to be installed and available on `PATH`.
- Some clustering steps expect or create mapping files under `data/mappings/`.
- Generated outputs can be large and are usually not suitable for committing unless intentionally preserving experiment results.

## Author

Sahab Taali, MSc Cloud Computing, University of Leicester

GitHub: [SanSynyster](https://github.com/SanSynyster)
