# Flask
import flask
print("✅ Flask:", flask.__version__)

# PM4Py
import pm4py
print("✅ PM4Py:", pm4py.__version__)

# Pandas
import pandas as pd
print("✅ Pandas:", pd.__version__)

# NumPy
import numpy as np
print("✅ NumPy:", np.__version__)

# Matplotlib
import matplotlib
print("✅ Matplotlib:", matplotlib.__version__)

# NetworkX
import matplotlib
print("✅ Matplotlib:", matplotlib.__version__)

# LXML
import lxml
print("✅ LXML:", lxml.__version__)

# Requests
import requests
print("✅ Requests:", requests.__version__)

# Jinja2
import jinja2
print("✅ Jinja2:", jinja2.__version__)

# TQDM
import tqdm
print("✅ TQDM:", tqdm.__version__)

# Dateutil
import dateutil
print("✅ python-dateutil:", dateutil.__version__)

# Ollama (if used in code)
import shutil

import subprocess
import shutil

if shutil.which("ollama"):
    try:
        version = subprocess.check_output(["ollama", "--version"], text=True).strip()
        print(f"✅ Ollama CLI: {version}")
    except subprocess.CalledProcessError:
        print("⚠️ Ollama CLI found, but failed to get version.")
    try:
        models_output = subprocess.check_output(["ollama", "list"], text=True).strip()
        for line in models_output.splitlines():
            if "mistral" in line.lower():
                print(f"✅ Mistral model found: {line}")
                break
        else:
            print("⚠️ Mistral model is not found in Ollama.")
    except subprocess.CalledProcessError:
        print("⚠️ Failed to list models in Ollama.")
else:
    print("⚠️ Ollama CLI: not found in PATH")

# --- Save requirements.txt for reproducibility ---
import os

print("\n📦 Writing requirements.txt to project directory...")

requirements = {
    "flask": flask.__version__,
    "pm4py": pm4py.__version__,
    "pandas": pd.__version__,
    "numpy": np.__version__,
    "matplotlib": matplotlib.__version__,
    "lxml": lxml.__version__,
    "requests": requests.__version__,
    "jinja2": jinja2.__version__,
    "tqdm": tqdm.__version__,
    "python-dateutil": dateutil.__version__
}

requirements_path = os.path.join(os.path.dirname(__file__), "..", "..", "requirements.txt")
with open(requirements_path, "w") as f:
    for pkg, version in requirements.items():
        f.write(f"{pkg}=={version}\n")

print(f"✅ requirements.txt saved to: {requirements_path}")
