from flask import Flask, render_template, request, redirect, url_for, send_from_directory, session, render_template_string, flash
import os
import subprocess

app = Flask(__name__)
app.secret_key = "temp_secret_key"
UPLOAD_FOLDER = os.path.join(os.path.dirname(__file__), "uploads")
OUTPUT_FOLDER = os.path.join(os.path.dirname(__file__), "outputs")
app.config["UPLOAD_FOLDER"] = UPLOAD_FOLDER
app.config["OUTPUT_FOLDER"] = OUTPUT_FOLDER

os.makedirs(UPLOAD_FOLDER, exist_ok=True)
os.makedirs(OUTPUT_FOLDER, exist_ok=True)

@app.route("/", methods=["GET", "POST"])
def index():
    if request.method == "POST":
        uploaded_file = request.files.get("xes_file")
        preprocessing = request.form.get("preprocessing")
        discovery_methods = request.form.getlist("discovery_methods")

        if not uploaded_file or uploaded_file.filename == "":
            flash("⚠️ Please upload a valid .xes file.")
            return redirect(url_for("index"))
        print("Uploaded:", uploaded_file.filename)
        print("Preprocessing step:", preprocessing)
        print("Discovery methods:", discovery_methods)

        if uploaded_file and uploaded_file.filename.endswith(".xes"):
            session["filename"] = uploaded_file.filename
            session["base_cleaning"] = request.form.get("base_cleaning")
            session["preprocessing"] = preprocessing
            session["discovery_methods"] = discovery_methods
            filepath = os.path.join(app.config["UPLOAD_FOLDER"], uploaded_file.filename)
            uploaded_file.save(filepath)
            session["uploaded_path"] = filepath
            return redirect(url_for("processing"))
        else:
            flash("⚠️ Please upload a valid .xes file.")
            return redirect(url_for("index"))

    return render_template("index.html")

@app.route("/processing")
def processing():
    return render_template("processing.html")

from pathlib import Path

@app.route("/download")
def download():
    from pathlib import Path

    output_root = Path(app.config["OUTPUT_FOLDER"]).resolve()
    files = {
        "pnml": [],
        "png": [],
        "bpmn": [],
        "json": []
    }

    # Collect files only inside petrinets/<method>/<ext>/ folders
    for ext in ["pnml", "png", "bpmn", "json"]:
        files[ext] = [
            str(f.relative_to(output_root)).replace("\\", "/")
            for method in ["alpha", "dfg", "inductive"]
            for f in (output_root / "petrinets" / method / ext).glob(f"*.{ext}")
        ]

    # Check for Layered Graph SVG specifically
    layered_graph = None
    if "cluster" in session.get("preprocessing", ""):
        layered_graph_path = Path(__file__).parent / "outputs" / "LayeredGraphs" / "dfg_layered_graph.svg"
        if layered_graph_path.is_file():
            layered_graph = "LayeredGraphs/dfg_layered_graph.svg"

    # Group PNML, PNG, BPMN, and JSON files by discovery method
    from collections import defaultdict
    pnml_files_by_method = defaultdict(list)
    png_files_by_method = defaultdict(list)
    bpmn_files_by_method = defaultdict(list)
    json_files_by_method = defaultdict(list)

    for pnml_file in files["pnml"]:
        parts = Path(pnml_file).parts
        # Match petrinets/<method>/pnml/<file>
        if len(parts) >= 4 and parts[0] == "petrinets" and parts[2] == "pnml":
            method = parts[1]
            pnml_files_by_method[method].append(pnml_file)

    for png_file in files["png"]:
        parts = Path(png_file).parts
        if len(parts) >= 4 and parts[0] == "petrinets" and parts[2] == "png":
            method = parts[1]
            png_files_by_method[method].append(png_file)

    for bpmn_file in files["bpmn"]:
        parts = Path(bpmn_file).parts
        if len(parts) >= 3 and parts[0] == "petrinets":
            method = parts[1]
            bpmn_files_by_method[method].append(bpmn_file)

    for json_file in files["json"]:
        parts = Path(json_file).parts
        if len(parts) >= 3 and parts[0] == "petrinets":
            method = parts[1]
            json_files_by_method[method].append(json_file)

    print("PNML Files:", dict(pnml_files_by_method))
    print("PNG Files:", dict(png_files_by_method))

    return render_template(
        "download.html",
        files=files,
        layered_graph=layered_graph,
        pnml_files=pnml_files_by_method,
        png_files=png_files_by_method,
        bpmn_files=bpmn_files_by_method,
        json_files=json_files_by_method
    )

@app.route("/outputs/<path:filename>")
def download_file(filename):
    return send_from_directory(
        os.path.join(os.path.dirname(__file__), "outputs"),
        filename,
        as_attachment=True
    )

@app.route("/convert_bpmn", methods=["POST"])
def convert_bpmn():
    pnml_file = request.form.get("pnml_file")
    if pnml_file:
        pnml_path = os.path.join(app.config["OUTPUT_FOLDER"], pnml_file)
        try:
            if "inductive" in pnml_file.lower():
                script = os.path.join(os.path.dirname(__file__), "inductive_pnml_to_bpmn.py")
                subprocess.run(["python3", script, pnml_path], check=True)
            elif "alpha" in pnml_file.lower():
                script = os.path.join(os.path.dirname(__file__), "pnml_to_bpmn.py")
                subprocess.run(["python3", script, pnml_path], check=True)
            elif "dfg" in pnml_file.lower():
                script = os.path.join(os.path.dirname(__file__), "pnml_to_bpmn.py")
                subprocess.run(["python3", script, pnml_path], check=True)
        except subprocess.CalledProcessError as e:
            flash(f"❌ Error converting BPMN: {e}")
            return redirect(url_for("download"))

        # Determine BPMN file path based on method
        method = "inductive" if "inductive" in pnml_file.lower() else "alpha" if "alpha" in pnml_file.lower() else "dfg"
        bpmn_filename = f"{method}_model.bpmn"
        bpmn_path = os.path.join(app.config["OUTPUT_FOLDER"], "BPMN", method, bpmn_filename)

        # Deploy to Camunda using the bpmn file
        deploy_script = os.path.join(os.path.dirname(__file__), "deploy_to_camunda.py")
        try:
            subprocess.run(["python3", deploy_script, bpmn_path], check=True)
        except subprocess.CalledProcessError as e:
            flash(f"❌ Error deploying to Camunda: {e}")
            return redirect(url_for("download"))
        # Serve redirect_camunda.html via render_template
        return render_template("redirect_camunda.html")

    return "No PNML file selected.", 400

@app.route("/run_pipeline", methods=["POST"])
def run_pipeline():
    filename = session.get("filename")
    base_cleaning = session.get("base_cleaning")
    preprocessing = session.get("preprocessing")
    discovery_methods = session.get("discovery_methods")
    filepath = session.get("uploaded_path")

    if base_cleaning == "yes":
        base_name = os.path.splitext(filename)[0]
        cleaned_filename = f"{base_name}_cleaned.xes"
        cleaned_path = os.path.join(app.config["UPLOAD_FOLDER"], cleaned_filename)
        script_path = os.path.join(os.path.dirname(__file__), "clean_log.py")
        try:
            subprocess.run(["python3", script_path, filepath, cleaned_path], check=True)
        except subprocess.CalledProcessError as e:
            flash(f"❌ Cleaning step failed: {e}")
            return redirect(url_for("download"))
        input_path = cleaned_path
    else:
        input_path = filepath

    if preprocessing == "alpha_optimize":
        base_name = os.path.splitext(os.path.basename(input_path))[0]

        # Step 1: Retry Loop Fixer
        retry_output = os.path.join(app.config["UPLOAD_FOLDER"], f"{base_name}_fixed.xes")
        try:
            subprocess.run([
                "python3",
                os.path.join(os.path.dirname(__file__), "retry_loop_fixer.py"),
                input_path,
                retry_output
            ], check=True)
        except subprocess.CalledProcessError as e:
            flash(f"❌ Retry Loop Fixer failed: {e}")
            return redirect(url_for("download"))
        input_path = retry_output

        # Step 2: Optional Steps Handler
        base_name = os.path.splitext(os.path.basename(input_path))[0]
        optional_output = os.path.join(app.config["UPLOAD_FOLDER"], f"{base_name}_optional_removed.xes")
        try:
            subprocess.run([
                "python3",
                os.path.join(os.path.dirname(__file__), "optional_steps_handler.py"),
                input_path,
                optional_output
            ], check=True)
        except subprocess.CalledProcessError as e:
            flash(f"❌ Optional Steps Handler failed: {e}")
            return redirect(url_for("download"))
        input_path = optional_output

        # Step 3: Trace Normalizer
        base_name = os.path.splitext(os.path.basename(input_path))[0]
        normalized_output = os.path.join(app.config["UPLOAD_FOLDER"], f"{base_name}_normalized.xes")
        try:
            subprocess.run([
                "python3",
                os.path.join(os.path.dirname(__file__), "trace_normalizer.py"),
                input_path,
                normalized_output
            ], check=True)
        except subprocess.CalledProcessError as e:
            flash(f"❌ Trace Normalizer failed: {e}")
            return redirect(url_for("download"))
        input_path = normalized_output

    if preprocessing == "cluster":
        base_name = os.path.splitext(os.path.basename(input_path))[0]
        clustered_csv = os.path.join(app.config["UPLOAD_FOLDER"], f"{base_name}_clustered.csv")
        subclustered_csv = os.path.join(app.config["UPLOAD_FOLDER"], f"{base_name}_clustered_subclustered.csv")

        try:
            subprocess.run(["python3", os.path.join(os.path.dirname(__file__), "auto_cluster.py"), input_path], check=True)
            subprocess.run(["python3", os.path.join(os.path.dirname(__file__), "clustering.py"), input_path], check=True)
            subprocess.run(["python3", os.path.join(os.path.dirname(__file__), "subcluster_mapper.py"), clustered_csv], check=True)
            subprocess.run(["python3", os.path.join(os.path.dirname(__file__), "layered_graph_builder.py"), subclustered_csv], check=True)
        except subprocess.CalledProcessError as e:
            flash(f"❌ Clustering steps failed: {e}")
            return redirect(url_for("download"))

        input_path = subclustered_csv  # Use the subclustered output for discovery

    for method in discovery_methods:
        pnml_dir = os.path.join(app.config["OUTPUT_FOLDER"], "petrinets", method, "pnml")
        png_dir = os.path.join(app.config["OUTPUT_FOLDER"], "petrinets", method, "png")
        os.makedirs(pnml_dir, exist_ok=True)
        os.makedirs(png_dir, exist_ok=True)

        pnml_path = os.path.join(pnml_dir, f"{method}_model.pnml")
        png_path = os.path.join(png_dir, f"{method}_model.png")

        try:
            if method == "alpha":
                subprocess.run([
                    "python3",
                    os.path.join(os.path.dirname(__file__), "alpha_baseline_discovery.py"),
                    input_path,
                    pnml_path,
                    png_path
                ], check=True)
            elif method == "dfg":
                subprocess.run([
                    "python3",
                    os.path.join(os.path.dirname(__file__), "dfg_discovery.py"),
                    input_path,
                    pnml_path,
                    png_path
                ], check=True)
            elif method == "inductive":
                subprocess.run([
                    "python3",
                    os.path.join(os.path.dirname(__file__), "inductive_miner.py"),
                    input_path,
                    pnml_path,
                    png_path
                ], check=True)
        except subprocess.CalledProcessError as e:
            flash(f"❌ Discovery method '{method}' failed: {e}")
            return redirect(url_for("download"))

    if "dfg" in discovery_methods:
        os.makedirs(os.path.join(app.config["OUTPUT_FOLDER"], "LayeredGraphs"), exist_ok=True)

    return redirect(url_for("download"))

@app.errorhandler(500)
def internal_error(error):
    return render_template("error.html", message="A server error occurred."), 500

if __name__ == "__main__":
    app.run(debug=True)