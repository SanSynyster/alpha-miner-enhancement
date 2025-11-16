import pandas as pd
from pm4py.objects.log.importer.xes import importer as xes_importer
from pm4py.objects.log.exporter.xes import exporter as xes_exporter
from pm4py.objects.conversion.log import converter as log_converter
import subprocess
import re

def load_event_log(file_path):
    if file_path.endswith(".xes"):
        log = xes_importer.apply(file_path)
        return log_converter.apply(log, variant=log_converter.Variants.TO_DATA_FRAME)
    elif file_path.endswith(".csv"):
        return pd.read_csv(file_path, parse_dates=["time:timestamp"])
    else:
        raise ValueError("Unsupported file type")

def detect_sequential_clusters(df, keyword):
    clusters = []
    for case_id, group in df.groupby("case:concept:name"):
        trace = group.sort_values("time:timestamp")
        events = trace["concept:name"].tolist()
        i = 0
        while i < len(events) - 1:
            if keyword in events[i]:
                cluster = [events[i]]
                j = i + 1
                while j < len(events) and keyword in events[j]:
                    cluster.append(events[j])
                    j += 1
                if len(cluster) > 1:
                    clusters.append((case_id, i, j, cluster, keyword))
                i = j - 1
            i += 1
    return clusters

def prompt_llm_for_cluster_labels(clusters):
    # Prepare full list of stringified sequences and track their source indices
    sequence_map = {}
    prompts = []
    for idx, (_, _, _, cluster, _) in enumerate(clusters):
        seq_str = " → ".join(cluster)
        if seq_str not in sequence_map:
            sequence_map[seq_str] = []
            prompts.append(seq_str)
        sequence_map[seq_str].append(idx)

    print(f"🧠 Found {len(clusters)} total sequences ({len(prompts)} unique).")

    labels = {}
    batch_size = 20
    for batch_idx in range(0, len(prompts), batch_size):
        batch_prompts = prompts[batch_idx:batch_idx + batch_size]
        print(f"\n📦 Sending batch #{(batch_idx // batch_size) + 1} with {len(batch_prompts)} unique sequences to LLM...")

        # Determine the keyword for the current clusters
        # Assume all clusters in this call share the same keyword (as in main)
        keyword = clusters[0][4] if clusters else ""
        keyword_lower = keyword.lower()
        if keyword_lower == "approve":
            prompt_label = "Multiple Approvals"
        elif keyword_lower == "reject":
            prompt_label = "Multiple Rejections"
        else:
            prompt_label = f"Multiple {keyword}s"

        prompt = f"For each of the following event sequences, decide if the sequence shows more than one {keyword_lower}. If so, respond with the label '{prompt_label}'. If not, respond with 'No multiple {keyword_lower}s'. Only respond with one label per line, matching the sequence order.\n"
        prompt += "\n".join(f"{i+1}. {seq}" for i, seq in enumerate(batch_prompts))

        print("📤 LLM Prompt:\n", prompt[:1000], "..." if len(prompt) > 1000 else "")

        result = subprocess.run(["ollama", "run", "mistral"], input=prompt, text=True, capture_output=True)
        raw = result.stdout.strip()
        lines = raw.splitlines()

        for line in lines:
            match = re.match(r"^\s*(\d+)\.\s*(.*)", line)
            if match:
                idx = int(match.group(1)) - 1
                if 0 <= idx < len(batch_prompts):
                    full_index = batch_idx + idx
                    label = match.group(2).strip()
                    for original_idx in sequence_map[prompts[full_index]]:
                        labels[original_idx] = label
    return labels

def main(file_path):
    from collections import Counter

    df = load_event_log(file_path)
    keywords = ["Approve", "Reject"]  # you can extend this
    log_summary = []
    for keyword in keywords:
        print(f"\n🔍 Processing keyword: {keyword}")
        clusters = detect_sequential_clusters(df, keyword)
        if not clusters:
            print(f"❌ No sequential patterns found for: {keyword}")
            continue
        labels = prompt_llm_for_cluster_labels(clusters)
        print(f"✅ Clustered {len(labels)} sequences for keyword '{keyword}':")
        # Replacement logic for each cluster
        total_replaced_events = 0
        total_new_events = 0
        pattern_counts = {}
        for idx, label in labels.items():
            case_id, start_idx, end_idx, cluster, keyword = clusters[idx]
            sequence_str = " → ".join(cluster)
            pattern_counts[sequence_str] = pattern_counts.get(sequence_str, 0) + 1
            trace = df[df["case:concept:name"] == case_id].sort_values("time:timestamp")
            original_indices = trace.index.tolist()
            first_event = df.loc[original_indices[start_idx]]

            timestamp = first_event["time:timestamp"]

            new_event = {
                "case:concept:name": case_id,
                "concept:name": label,
                "lifecycle:transition": "complete",
                "time:timestamp": timestamp,
                "source:llm": True
            }

            for col in df.columns:
                if col not in new_event and col in first_event:
                    new_event[col] = first_event[col]

            drop_indices = original_indices[start_idx:end_idx]
            df.drop(index=drop_indices, inplace=True)

            new_row = pd.DataFrame([new_event])
            df = pd.concat([df, new_row], ignore_index=True)

            total_replaced_events += (end_idx - start_idx)
            total_new_events += 1

        print(f"🔁 Replaced {total_replaced_events} original events with {total_new_events} clustered events for keyword '{keyword}'.")
        print(f"\n📊 Replacement Summary for keyword '{keyword}':")
        for pattern, count in sorted(pattern_counts.items(), key=lambda x: -x[1]):
            print(f" - {pattern}: replaced {count} times")

        label_counts = Counter()
        for idx, label in labels.items():
            sequence = " → ".join(clusters[idx][3])
            label_counts[(sequence, label)] += 1

        for (sequence, label), count in sorted(label_counts.items(), key=lambda x: -x[1]):
            print(f" - {sequence}: \"{label}\" (x{count})")

        summary = f"""
🔍 Processing keyword: {keyword}
🧠 Found {len(clusters)} total sequences ({len(set(" → ".join(c[3]) for c in clusters))} unique).
✅ Clustered {len(labels)} sequences for keyword '{keyword}'.
🔁 Replaced {total_replaced_events} original events with {total_new_events} clustered events for keyword '{keyword}'.
        """

        log_summary.append(summary)

    output_base = file_path.split("/")[-1].split(".")[0]
    output_csv = f"data/processed/{output_base}_seq.csv"
    output_xes = f"data/processed/{output_base}_seq.xes"
    df.to_csv(output_csv, index=False)
    log = log_converter.apply(df, variant=log_converter.Variants.TO_EVENT_LOG)
    xes_exporter.apply(log, output_xes)
    print(f"✅ Saved clustered log to:\n- CSV: {output_csv}\n- XES: {output_xes}")


if __name__ == "__main__":
    import sys
    main(sys.argv[1])