import pandas as pd
import subprocess
import re
import sys
from pm4py.objects.conversion.log import converter as log_converter
from pm4py.objects.log.exporter.xes import exporter as xes_exporter
from pm4py.objects.log.importer.xes import importer as xes_importer

# Function to confirm no alternating rejections remain
def confirm_no_alternating_rejections(df):
    violations = []
    for case_id, group in df.groupby("case:concept:name"):
        events = group.sort_values("time:timestamp")
        prev_rejection = False
        for _, row in events.iterrows():
            name = str(row["concept:name"])
            if "Reject" in name and all(substr not in name for substr in ["→", "(Rejected", "(Approved", "Rejection followed by Approval"]):
                if prev_rejection:
                    continue
                prev_rejection = True
            elif "Approve" in name and all(substr.lower() not in name.lower() for substr in ["→", "(rejected", "(approved", "rejection followed by approval", "sequence:"]):
                if prev_rejection:
                    if any(substr.lower() in str(row["concept:name"]).lower() for substr in ["→", "(rejected", "(approved", "rejection followed by approval", "sequence:"]):
                        continue
                    violations.append((case_id, row["time:timestamp"], name, events))
                prev_rejection = False
            else:
                prev_rejection = False
    if violations:
        print("\n🚨 Alternating Rejection → Approval Violations Found:")
        for case_id, timestamp, event, trace in violations:
            print(f"\n - Case '{case_id}' has rejection followed by approval at {timestamp}: {event}")
            print(trace[["time:timestamp", "concept:name"]])
        print(f"\n❌ Found {len(violations)} alternating rejection → approval violations.")
    else:
        print("\n✅ No alternating rejection → approval patterns remain.")

def detect_rejection_to_next_sequences(df):
    clusters = []
    for case_id, group in df.groupby("case:concept:name"):
        events = group.sort_values("time:timestamp").reset_index()
        for i in range(len(events) - 1):
            name1 = str(events.loc[i, "concept:name"])
            name2 = str(events.loc[i + 1, "concept:name"])
            if "Reject" in name1 and "→" not in name1 and "Synthetic End" not in name2 and name2.lower() != "end":
                clusters.append((case_id, events.loc[i, "index"], events.loc[i + 1, "index"], [name1, name2]))
    return clusters

def prompt_llm_for_labels(unique_sequences, batch_size=20):
    labels = {}
    for i in range(0, len(unique_sequences), batch_size):
        batch = unique_sequences[i:i+batch_size]
        prompt = "Label each of the following 'Rejection followed by Approval' sequences:\n" + \
                 "\n".join(f"{j+1}. {seq}" for j, seq in enumerate(batch))
        print(f"\n📦 Sending batch {i//batch_size + 1} with {len(batch)} sequences to LLM...")
        result = subprocess.run(["ollama", "run", "mistral"], input=prompt, text=True, capture_output=True)
        raw = result.stdout.strip()
        print(f"📨 Raw LLM Response (batch {i//batch_size + 1}):\n{raw}\n")
        lines = raw.splitlines()
        for line in lines:
            match = re.match(r"^\s*(\d+)\.\s*(.*)", line)
            if match:
                idx = int(match.group(1)) - 1
                if 0 <= idx < len(batch):
                    labels[batch[idx]] = match.group(2).strip()
    return labels

def main(file_path):
    print("📂 Loading input file...")
    if file_path.endswith(".xes"):
        log = xes_importer.apply(file_path)
        df = log_converter.apply(log, variant=log_converter.Variants.TO_DATA_FRAME)
    else:
        df = pd.read_csv(file_path)

    clusters = detect_rejection_to_next_sequences(df)
    print(f"🔍 Found {len(clusters)} R → A sequences.")

    print(f"🧩 Clustering unique R → A patterns...")
    sequence_strings = [" → ".join(seq[3]) for seq in clusters]
    sequence_strings = list(set(sequence_strings))  # Ensure uniqueness
    unique_sequences = sorted(sequence_strings)
    print(f"🔎 Of these, {len(unique_sequences)} are unique patterns.")
    labels = prompt_llm_for_labels(unique_sequences)

    print("\n🧹 Simplifying LLM labels...")
    cleaned_labels = {}
    for pattern, label in labels.items():
        # Strip any quoted or prefixed pattern descriptors
        cleaned = re.sub(r"^(?:'.*?'\s*:\s*)?", "", label)
        # Remove explanations or meta-comments
        cleaned = re.sub(r"(which does not follow.*|This does not follow.*)", "", cleaned)
        # Remove redundant punctuation and whitespace
        cleaned = re.sub(r"[-–]+", "-", cleaned).strip(" .:")
        cleaned_labels[pattern] = cleaned.strip()

    labels = cleaned_labels

    print("\n📝 Simplified Labels (Unique):")
    seen = set()
    for pattern, label in cleaned_labels.items():
        if (pattern, label) not in seen:
            print(f" - {pattern} → {label}")
            seen.add((pattern, label))

    print(f"\n🧠 LLM Cluster Summary ({len(labels)} labels):")
    for pattern, label in labels.items():
        print(f" - {pattern}: {label}")

    # Deduplicate labels after simplification
    inverse_labels = {}
    for pattern, label in labels.items():
        inverse_labels.setdefault(label, []).append(pattern)

    deduped_labels = {}
    for label, patterns in inverse_labels.items():
        representative = patterns[0]
        deduped_labels[representative] = label

    labels = deduped_labels
    print(f"\n🧹 Deduplicated to {len(labels)} representative labels.")

    replacements = 0
    for case_id, idx1, idx2, events in clusters:
        sequence_key = " → ".join(events)
        if sequence_key not in labels:
            continue
        label = labels[sequence_key]
        timestamp = df.loc[idx1, "time:timestamp"]
        replacement = df.loc[idx1].copy()
        replacement["concept:name"] = label
        replacement["time:timestamp"] = timestamp
        for i in [idx1, idx2]:
            df.drop(i, inplace=True)
        df = pd.concat([df, replacement.to_frame().T], ignore_index=True)
        # print(f"🔁 Replaced '{sequence_key}' with '{label}' at {timestamp} (case: {case_id})")
        replacements += 1

    print(f"\n🔁 Replacement completed: {replacements} sequences replaced using {len(labels)} unique clustered labels.")
    print(f"🔢 {replacements * 2} events replaced by {replacements} clustered events.")
    df = df.sort_values(by=["case:concept:name", "time:timestamp"])

    print("💾 Saving cleaned log to files...")
    output_base = file_path.split("/")[-1].split(".")[0]
    output_csv = f"data/processed/{output_base}_alt_reject.csv"
    output_xes = f"data/processed/{output_base}_alt_reject.xes"
    df.to_csv(output_csv, index=False)
    # Reload the updated CSV for final validation
    df = pd.read_csv(output_csv)
    log = log_converter.apply(df, variant=log_converter.Variants.TO_EVENT_LOG)
    xes_exporter.apply(log, output_xes)
    print(f"✅ Exported:\n - CSV: {output_csv}\n - XES: {output_xes}")


if __name__ == "__main__":
    main(sys.argv[1])