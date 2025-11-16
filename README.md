

# Alpha Miner Enhancement Project

This repository contains the implementation and experimentation of various enhancements to the Alpha Miner process discovery algorithm using intelligent preprocessing, semantic clustering, and LLM-assisted logic. The goal is to improve the precision and structural quality of process models discovered from noisy or complex event logs.

## Project Goals

- Improve Alpha Miner performance on real-world event logs.
- Use intelligent preprocessing to clean, normalize, and structure raw logs.
- Apply semantic clustering and subclustering to group similar activities.
- Incorporate LLMs (e.g., Mistral via Ollama) for labeling, disambiguation, and loop/optional step detection.
- Compare enhanced Alpha Miner models with standard Alpha and Inductive Miner outputs.

## Repository Structure

```
├── pipeline_ui/                # Modular pipeline for interactive execution
│   ├── clean_log.py            # Cleans and standardizes raw event logs
│   ├── auto_cluster.py         # Automatically clusters activities
│   ├── subcluster_mapper.py    # Uses LLM to refine subclusters
│   ├── layered_graph_builder.py# Builds hierarchical cluster graph
│   ├── retry_loop_fixer.py     # Detects and replaces retry loops
│   ├── optional_steps_handler.py # Identifies optional process steps
│   ├── trace_normalizer.py     # Handles out-of-order and inconsistent traces
├── scripts/                    # Evaluation and discovery tools
│   ├── alpha_miner.py
│   ├── dfg_discovery.py
│   ├── inductive_miner.py
│   ├── petri_compare.py
│   ├── evaluation_analyzer.py
├── outputs/                    # Discovered models and visualizations
└── README.md
```

## Tools & Technologies

- **Python** (main language)
- **PM4Py** for process mining and evaluation
- **Ollama** with Mistral for local LLM inference
- **Graphviz** for visualization
- **Petri Net & BPMN** discovery and export modules

## Getting Started

1. Clone this repository:
   ```
   git clone https://github.com/SanSynyster/alpha-miner-enhancement.git
   cd alpha-miner-enhancement
   ```

2. Install required packages:
   ```
   pip install -r requirements.txt
   ```

3. Run the cleaning pipeline:
   ```
   python pipeline_ui/clean_log.py --input data/raw/yourlog.xes --output data/processed/cleaned.csv
   ```

4. Choose a discovery method:
   ```
   python scripts/alpha_miner.py --input data/processed/cleaned.csv
   ```

## Output

All generated Petri nets and BPMN models will be stored under `outputs/petrinets/` with both `.pnml` and `.png` formats.

## License

MIT License (feel free to fork and reuse with credit).

## Author

Sahab Taali — MSc Cloud Computing, University of Leicester  
GitHub: [SanSynyster](https://github.com/SanSynyster)