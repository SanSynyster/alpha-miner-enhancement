import sys
import os
import pandas as pd
import numpy as np
import pm4py
import json
import subprocess
from datetime import datetime
from difflib import SequenceMatcher
import re
from tqdm import tqdm

# Check for input XES file
if len(sys.argv) < 2:
    print("Usage: python clean_log.py <path_to_xes_file> [--exclude-noise]")
    sys.exit(1)
use_llm_timestamp = "--no-llm-timestamp" not in sys.argv
os.makedirs("logs", exist_ok=True)

exclude_noise = "--exclude-noise" in sys.argv
input_path = sys.argv[1]
file_name = os.path.splitext(os.path.basename(input_path))[0]
if len(sys.argv) > 2 and not sys.argv[2].startswith("--"):
    output_path = sys.argv[2]
    output_dir = os.path.dirname(output_path) or "."
else:
    output_path = None
    output_dir = "data/processed"
os.makedirs(output_dir, exist_ok=True)

# Load the XES event log
log = pm4py.read_xes(input_path)

# Convert to DataFrame
df = pm4py.convert_to_dataframe(log)

# Ensure case:concept:name is present (trace ID)
if "case:concept:name" not in df.columns:
    trace_ids = []
    for trace in log:
        trace_id = trace.attributes.get("concept:name", None)
        for _ in trace:
            trace_ids.append(trace_id)
    if trace_ids and len(trace_ids) == len(df):
        df["case:concept:name"] = trace_ids
        print("🛠️ Injected case:concept:name into DataFrame from raw log traces.")
    else:
        print("⚠️ Could not reliably extract trace IDs from XES log.")

# Dynamically infer best case ID column
candidate_keywords = ["case", "number", "id", "identifier", "ref", "reference", "application", "request", "concept"]
column_scores = {}

for col in df.columns:
    if df[col].dtype == 'object' or df[col].dtype.name == 'string':
        lower_col = col.lower()
        if any(re.search(kw, lower_col) for kw in candidate_keywords):
            uniqueness = df[col].nunique() / len(df)
            completeness = df[col].notna().sum() / len(df)
            column_scores[col] = 0.6 * uniqueness + 0.4 * completeness

def query_llm_for_case_id(columns, sample_values):
    prompt = f"""You are given a list of event log column names and some sample values. Choose the column most suitable to be used as a unique identifier for each case (called 'case_id'). Explain your reasoning briefly.

Columns:
{columns}

Sample values:
{json.dumps(sample_values, indent=2)}

Return your answer as a JSON object like:
{{"case_id_column": "your_best_guess_here"}}"""

    try:
        result = subprocess.run(
            ["ollama", "run", "mistral"],
            input=prompt,
            capture_output=True,
            text=True,
            timeout=20
        )
        print("🧠 LLM Full Response:\n", result.stdout)
        match = re.search(r'\{.*?\}', result.stdout, re.DOTALL)
        if match:
            response_json = json.loads(match.group(0))
            return response_json.get("case_id_column", None)
    except Exception as e:
        print(f"⚠️ LLM case ID inference failed: {e}")
    return None

# Always prefer 'case:concept:name' if present
if "case:concept:name" in df.columns:
    case_id_column = "case:concept:name"
    print("✅ Using 'case:concept:name' as primary case ID.")
elif not column_scores or max(column_scores.values()) < 0.5:
    print("🤖 Asking LLM to choose the best case ID column...")
    sample_values = df.sample(min(len(df), 5)).to_dict(orient='records')
    llm_suggestion = query_llm_for_case_id(list(df.columns), sample_values)

    if llm_suggestion and llm_suggestion in df.columns:
        case_id_column = llm_suggestion
        print(f"✅ LLM suggested case ID column: {case_id_column}")
    else:
        print("⚠️ LLM did not return a valid case ID column. Generating synthetic case IDs.")
        if"case:concept:name" in df.columns:
            case_id_column ="case:concept:name"
            print("✅ Defaulting to existing case_id column as fallback.")
        else:
            print("⚠️ No valid case ID found. Generating synthetic case IDs.")
            df["_synthetic_case_id"] = df.groupby(list(df.columns)).ngroup()
            case_id_column = "_synthetic_case_id"
else:
    case_id_column = max(column_scores, key=column_scores.get)
    print(f"📌 Selected case ID column: {case_id_column}")

# Rename the selected case ID column to"case:concept:name"
if case_id_column != "case:concept:name":
    df.rename(columns={case_id_column: "case:concept:name"}, inplace=True)

# Step 0: Validate Timestamps Before Anything Else
if "time:timestamp" not in df.columns:
    print("❌ Missing 'time:timestamp' column — cannot validate event order!")
else:
    print("⏱️ Validating timestamp consistency per trace...")
    df["parsed_timestamp"] = pd.to_datetime(df["time:timestamp"], errors="coerce")

    # Detect invalid timestamps
    invalid_ts_rows = df[df["parsed_timestamp"].isna()]
    if not invalid_ts_rows.empty:
        print(f"⚠️ Found {len(invalid_ts_rows)} events with invalid timestamps. They will be dropped.")
        os.makedirs("reports/invalid_timestamps", exist_ok=True)
        invalid_ts_path = os.path.join("reports/invalid_timestamps", f"{file_name}_invalid_timestamps.csv")
        invalid_ts_rows.to_csv(invalid_ts_path, index=False)
        df = df[~df.index.isin(invalid_ts_rows.index)]

    # Now check ordering within traces
    trace_violations = []
    auto_fixed_cases = []
    
    from tqdm import tqdm
    trace_groups = df.groupby("case:concept:name" if "case:concept:name" in df.columns else "case:concept:name")
    for case_id, group in tqdm(trace_groups, desc="⏱️ Validating timestamps", unit="trace"):
        sorted_group = group.sort_values("parsed_timestamp")
        ts_diff = sorted_group["parsed_timestamp"].diff().dt.total_seconds()
    
        if (ts_diff < 0).any():
            violating_rows = sorted_group.loc[ts_diff < 0]
            for _, row in violating_rows.iterrows():
                trace_violations.append({
                   "case:concept:name": row.get("case:concept:name", case_id),
                    "activity": row.get("concept:name"),
                    "timestamp": row["parsed_timestamp"]
                })
        elif not group["parsed_timestamp"].is_monotonic_increasing:
            df.loc[group.index] = sorted_group
            auto_fixed_cases.append(case_id)

    if auto_fixed_cases:
        print(f"🛠️ Auto-sorted {len(auto_fixed_cases)} traces due to timestamp inconsistencies.")
        os.makedirs("reports/timestamp_violations", exist_ok=True)
        fixed_path = os.path.join("reports/timestamp_violations", f"{file_name}_auto_sorted_traces.txt")
        with open(fixed_path, "w") as f:
            for cid in auto_fixed_cases:
                f.write(f"{cid}\n")
        print(f"📄 Logged to: {fixed_path}")

    if trace_violations:
        print(f"⚠️ Found {len(trace_violations)} events with out-of-order timestamps.")
        violations_df = pd.DataFrame(trace_violations)
        os.makedirs("reports/timestamp_violations", exist_ok=True)
        ts_violation_path = os.path.join("reports/timestamp_violations", f"{file_name}_timestamp_violations.csv")
        violations_df.to_csv(ts_violation_path, index=False)
        print(f"📄 Timestamp violations logged to: {ts_violation_path}")
    else:
        print("✅ All traces have consistent timestamp ordering.")
    print("📄 Saving timestamp heuristic diagnostics to reports/timestamp_violations/ ...")
    zero_time_gaps = []
    duplicate_timestamps = []
    conflicting_order = []
    ts_diag_dir = os.path.join("reports/timestamp_violations")
    os.makedirs(ts_diag_dir, exist_ok=True)

    if zero_time_gaps:
        pd.DataFrame(zero_time_gaps).to_csv(os.path.join(ts_diag_dir, f"{file_name}_zero_time_gaps.csv"), index=False)
        print(f"📄 Zero-time gaps saved to: {file_name}_zero_time_gaps.csv")

    if duplicate_timestamps:
        pd.DataFrame(duplicate_timestamps).to_csv(os.path.join(ts_diag_dir, f"{file_name}_duplicate_timestamps.csv"), index=False)
        print(f"📄 Duplicate timestamps saved to: {file_name}_duplicate_timestamps.csv")

    if conflicting_order:
        pd.DataFrame(conflicting_order).to_csv(os.path.join(ts_diag_dir, f"{file_name}_conflicting_activity_order.csv"), index=False)
        print(f"📄 Conflicting activity orders saved to: {file_name}_conflicting_activity_order.csv")
# Step X: Trace Start and End Validator
print("🔍 Validating trace start and end activities...")

trace_start_end_violations = []

from tqdm import tqdm
skip_threshold = None
skipped_traces = []
processed_trace_count = 0
trace_groups = df.groupby("case:concept:name")
for case_id, group in tqdm(trace_groups, desc="🔍 Checking start/end activities", unit="trace"):
    sorted_group = group.sort_values("parsed_timestamp")
    first_event = sorted_group.iloc[0]
    last_event = sorted_group.iloc[-1]

    first_activity = first_event["concept:name"].lower()
    last_activity = last_event["concept:name"].lower()

    starts_ok = "start" in first_activity
    ends_ok = "end" in last_activity

    if not (starts_ok and ends_ok):
        trace_start_end_violations.append({
            "case:concept:name": case_id,
            "first_activity": first_event["concept:name"],
            "last_activity": last_event["concept:name"],
            "first_timestamp": first_event["parsed_timestamp"],
            "last_timestamp": last_event["parsed_timestamp"],
            "starts_with_start": starts_ok,
            "ends_with_end": ends_ok
        })

if trace_start_end_violations:
    print(f"⚠️ Found {len(trace_start_end_violations)} traces with invalid start or end activities.")
    os.makedirs("reports/timestamp_violations", exist_ok=True)
    validator_path = os.path.join("reports/timestamp_violations", f"{file_name}_trace_start_end_violations.csv")
    pd.DataFrame(trace_start_end_violations).to_csv(validator_path, index=False)
    print(f"📄 Trace start/end violations saved to: {validator_path}")

    # ➕ Add synthetic events
    synthetic_events = []
    if len(trace_start_end_violations) > 15000:
        print(f"⚠️ Detected {len(trace_start_end_violations)} violations — applying optimized injection...")
        trace_grouped = df.groupby("case:concept:name")
        for violation in tqdm(trace_start_end_violations, desc="Injecting synthetic events", unit="event"):
            case_id = violation["case:concept:name"]
            if case_id not in trace_grouped.groups:
                continue
            group = trace_grouped.get_group(case_id).sort_values("parsed_timestamp")
 
            if not violation["starts_with_start"]:
                ts = group.iloc[0]["parsed_timestamp"] - pd.Timedelta(seconds=1)
                synthetic_events.append({
                    "case:concept:name": case_id,
                    "concept:name": "Synthetic Start",
                    "parsed_timestamp": ts,
                    "time:timestamp": ts.isoformat()
                })
 
            if not violation["ends_with_end"]:
                ts = group.iloc[-1]["parsed_timestamp"] + pd.Timedelta(seconds=1)
                synthetic_events.append({
                    "case:concept:name": case_id,
                    "concept:name": "Synthetic End",
                    "parsed_timestamp": ts,
                    "time:timestamp": ts.isoformat()
                })
    else:
        # original loop logic here
        for violation in tqdm(trace_start_end_violations, desc="Injecting synthetic events", unit="event"):
            case_id = violation["case:concept:name"]
            group = df[df["case:concept:name"] == case_id].sort_values("parsed_timestamp")
 
            if not violation["starts_with_start"]:
                synthetic_events.append({
                    "case:concept:name": case_id,
                    "concept:name": "Synthetic Start",
                    "parsed_timestamp": group.iloc[0]["parsed_timestamp"] - pd.Timedelta(seconds=1),
                    "time:timestamp": (group.iloc[0]["parsed_timestamp"] - pd.Timedelta(seconds=1)).isoformat()
                })
 
            if not violation["ends_with_end"]:
                synthetic_events.append({
                    "case:concept:name": case_id,
                    "concept:name": "Synthetic End",
                    "parsed_timestamp": group.iloc[-1]["parsed_timestamp"] + pd.Timedelta(seconds=1),
                    "time:timestamp": (group.iloc[-1]["parsed_timestamp"] + pd.Timedelta(seconds=1)).isoformat()
                })

    if synthetic_events:
        print(f"➕ Adding {len(synthetic_events)} synthetic start/end events.")
        synthetic_df = pd.DataFrame(synthetic_events)
        for col in df.columns:
            if col not in synthetic_df.columns:
                synthetic_df[col] = None
        if not synthetic_df.empty:
            synthetic_df.sort_values(by=["parsed_timestamp"], inplace=True)
        df = pd.concat([df, synthetic_df], ignore_index=True)
        df.sort_values(by=["parsed_timestamp"], inplace=True)
        df.reset_index(drop=True, inplace=True)
    
    # Final validator after synthetic events have been added
    print("🔍 Re-validating trace start and end activities after synthetic injection...")
    
    post_synthetic_violations = []
    
    trace_groups = df.groupby("case:concept:name")
    for case_id, group in tqdm(trace_groups, desc="🧠 Applying timestamp heuristics", unit="trace"):
        sorted_group = group.sort_values("parsed_timestamp")
        first_event = sorted_group.iloc[0]
        last_event = sorted_group.iloc[-1]
    
        first_activity = first_event["concept:name"].lower()
        last_activity = last_event["concept:name"].lower()
    
        starts_ok = first_activity in ["synthetic start", "start trip"]
        ends_ok = last_activity in ["synthetic end", "end trip"]
    
        if not (starts_ok and ends_ok):
            post_synthetic_violations.append({
                "case:concept:name": case_id,
                "first_activity": first_event["concept:name"],
                "last_activity": last_event["concept:name"],
                "first_timestamp": first_event["parsed_timestamp"],
                "last_timestamp": last_event["parsed_timestamp"],
                "starts_with_start_or_synthetic": starts_ok,
                "ends_with_end_or_synthetic": ends_ok
            })
    
    print(f"Number of traces failing final validation: {len(post_synthetic_violations)}")
    if post_synthetic_violations:
        print(f"⚠️ Still found {len(post_synthetic_violations)} traces without valid start or end after synthetic additions.")
        os.makedirs("reports/timestamp_violations", exist_ok=True)
        validator_path = os.path.join("reports/timestamp_violations", f"{file_name}_post_synthetic_start_end_violations.csv")
        pd.DataFrame(post_synthetic_violations).to_csv(validator_path, index=False)
        print(f"📄 Post-synthetic trace start/end violations saved to: {validator_path}")
    else:
        print("✅ All traces now have valid start and end events after synthetic additions.")

    # ➕ Final fix for any remaining violations after post-synthetic validation
    if post_synthetic_violations:
        print("➕ Adding synthetic events for remaining violations...")
        final_synthetic_events = []
        from tqdm import tqdm
        for violation in tqdm(post_synthetic_violations, desc="➕ Adding final synthetic events", unit="trace"):
            case_id = violation["case:concept:name"]
            group = df[df["case:concept:name"] == case_id].sort_values("parsed_timestamp")

        if not violation["starts_with_start_or_synthetic"]:
            ts = group.iloc[0]["parsed_timestamp"] - pd.Timedelta(seconds=1)
            final_synthetic_events.append({
                "case:concept:name": case_id,
                "concept:name": "Synthetic Start",
                "parsed_timestamp": ts,
                "time:timestamp": ts.isoformat()
            })

        if not violation["ends_with_end_or_synthetic"]:
            ts = group.iloc[-1]["parsed_timestamp"] + pd.Timedelta(seconds=1)
            final_synthetic_events.append({
                "case:concept:name": case_id,
                "concept:name": "Synthetic End",
                "parsed_timestamp": ts,
                "time:timestamp": ts.isoformat()
            })

        # Ensure time:timestamp is properly set for all synthetic events
        for ev in final_synthetic_events:
            if not ev.get("time:timestamp") and ev.get("parsed_timestamp"):
                ev["time:timestamp"] = ev["parsed_timestamp"].isoformat()

        final_df = pd.DataFrame(final_synthetic_events)
        for col in df.columns:
            if col not in final_df.columns:
                final_df[col] = None
        if not final_df.empty:
            final_df.sort_values(by=["case:concept:name", "parsed_timestamp"], inplace=True)
            df = pd.concat([df, final_df], ignore_index=True)
            df.sort_values(by=["case:concept:name", "parsed_timestamp"], inplace=True)
            df.reset_index(drop=True, inplace=True)
        print(f"✅ Final synthetic events added for {len(final_synthetic_events)} entries.")

# Step 1: Identify and clean the activity column
activity_col = "concept:name"
if activity_col in df.columns:
    print("🎯 Cleaning activity column: concept:name")
    df[activity_col] = (
        df[activity_col]
        .astype(str)
        .str.strip()
        .str.replace("_", " ", regex=False)
        .str.lower()
        .str.title()
    )
    

    # Check for missing activity names
    missing_activities = df[df[activity_col].isna() | (df[activity_col].str.strip() == "")]
    if not missing_activities.empty:
        print(f"⚠️ Found {len(missing_activities)} events with missing activity names. They will be dropped.")
        os.makedirs("reports/missing_activities", exist_ok=True)
        missing_log_path = os.path.join("reports/missing_activities", f"{file_name}_missing_activities.csv")
        missing_activities.to_csv(missing_log_path, index=False)
        df = df[~df.index.isin(missing_activities.index)]
else:
    print("❌ concept:name column not found in log!")
    sys.exit(1)

df["original_activity"] = df[activity_col]

def normalize_activity_verb_phrases(activity):
    original = activity
    activity = activity.lower()
    activity = re.sub(r'\b(final\s*)?approve(d|s)?\b', 'approve', activity)
    activity = re.sub(r'\b(submit(ted)?|send)\b', 'submit', activity)
    activity = re.sub(r'\b(request(ed)?\s*payment|submit\s*payment\s*request)\b', 'submit payment request', activity)
    normalized = activity.strip().title()
    if not hasattr(normalize_activity_verb_phrases, "counter"):
        normalize_activity_verb_phrases.counter = 0
    if normalize_activity_verb_phrases.counter < 5:
        print(f"Normalized '{original}' to '{normalized}'")
        normalize_activity_verb_phrases.counter += 1
    return normalized

df[activity_col] = df[activity_col].apply(normalize_activity_verb_phrases)

os.makedirs("reports", exist_ok=True)
mapping_df = df[["original_activity", activity_col]].drop_duplicates()
mapping_log_path = os.path.join("reports", f"{file_name}_normalized_mappings.csv")
mapping_df.to_csv(mapping_log_path, index=False)
print(f"📄 Logged original-to-normalized activity mappings to: {mapping_log_path}")

normalized_log_path = os.path.join("reports", f"{file_name}_normalized_activities.csv")
df[[activity_col]].drop_duplicates().to_csv(normalized_log_path, index=False)
print(f"📄 Logged normalized activities to: {normalized_log_path}")

def find_strictly_similar_activities(df, activity_col, case_id_col="case:concept:name"):
    print("\n🔍 Looking for strictly similar activities...")

    # Step 1: Create a verb-object extraction via simple regex/split
    def extract_verb_object(label):
        label = label.lower().strip()
        tokens = label.split()
        if len(tokens) < 2:
            return None, None
        verb = tokens[0]
        obj = " ".join(tokens[1:])
        return verb, obj

    # Step 2: Predefined synonym map for verbs
    verb_synonyms = {
        "submit": {"submit", "send", "file"},
        "approve": {"approve", "authorize", "final", "finalapprove"},
        "request": {"request", "ask", "apply"},
        "reject": {"reject", "decline", "refuse"},
        "save": {"save", "store"},
    }

    # Reverse lookup for synonym matching
    def get_standard_verb(v):
        for standard, synonyms in verb_synonyms.items():
            if v in synonyms:
                return standard
        return v

    from collections import defaultdict
    candidate_pairs = []
    activity_verb_object = {}

    for act in df[activity_col].unique():
        v, o = extract_verb_object(act)
        if not v or not o:
            continue
        std_v = get_standard_verb(v)
        key = (std_v, o.strip())
        activity_verb_object[act] = key

    # Compare each pair
    activities = list(activity_verb_object.keys())
    for i in range(len(activities)):
        for j in range(i + 1, len(activities)):
            a1, a2 = activities[i], activities[j]
            v1, o1 = activity_verb_object[a1]
            v2, o2 = activity_verb_object[a2]

            # Same verb and object match (exact or fuzzy)
            if v1 == v2 and (o1 == o2 or SequenceMatcher(None, o1, o2).ratio() > 0.92):
                candidate_pairs.append((a1, a2))

    if candidate_pairs:
        print("📌 Strictly similar activity candidates (based on verb/object match):")
        for p1, p2 in candidate_pairs:
            print(f" - '{p1}' ≈ '{p2}'")
    else:
        print("✅ No strong pairs of similar activities found.")

    return candidate_pairs

find_strictly_similar_activities(df, activity_col)


activity_counts = df[activity_col].value_counts().reset_index()
activity_counts.columns = ['Activity', 'Frequency']
total_activities = activity_counts['Frequency'].sum()
activity_counts['Percentage'] = activity_counts['Frequency'] / total_activities * 100

if isinstance(log, list) and hasattr(log[0], "attributes"):
    original_trace_count = len(set(trace.attributes.get("concept:name") for trace in log))
else:
    original_trace_count = df["case:concept:name"].nunique()
cleaned_trace_count = df["case:concept:name"].nunique()


print(activity_counts.to_string(index=False, formatters={'Percentage': '{:.2f}%'.format}))

# Step: Identify rare activities
rare_threshold_percent = 0.0
rare_activities = activity_counts[activity_counts['Percentage'] < rare_threshold_percent]
print(f"\n📉 Found {len(rare_activities)} rare activities below {rare_threshold_percent}% threshold.")

# Extract verb-object pairs from rare activities
from collections import defaultdict
rare_clusters = defaultdict(list)

def extract_verb_object(label):
    label = label.lower().strip()
    tokens = label.split()
    if len(tokens) < 2:
        return None, None
    verb = tokens[0]
    obj = " ".join(tokens[1:])
    return verb, obj

for act in rare_activities['Activity']:
    verb, obj = extract_verb_object(act)
    if verb and obj:
        obj_main = obj.split()[0]
        rare_clusters[(verb, obj_main)].append(act)

# Prepare prompt for LLM subclustering
def prompt_llm_for_subclusters(clustered_dict):
    import subprocess, json
    prompt = "Group the following low-frequency event names into subclusters with short semantic labels.\nReturn a JSON like:\n{\n  'Other Declaration Rejections': [...],\n  'Other Permit Rejections': [...]\n}\n\nActivities:\n"
    for k, vals in clustered_dict.items():
        if len(vals) > 1:
            prompt += f"\n# Group ({k[0]}, {k[1]}):\n- " + "\n- ".join(vals) + "\n"

    try:
        result = subprocess.run(["ollama", "run", "mistral"],
                                input=prompt,
                                capture_output=True,
                                text=True,
                                timeout=40)
        print("🧠 LLM Raw Output for subclustering:\n", result.stdout)
        match = re.search(r'\{.*?\}', result.stdout, re.DOTALL)
        if match:
            raw_json = match.group(0).replace("'", '"')
            return json.loads(raw_json)
    except Exception as e:
        print(f"⚠️ LLM subclustering failed: {e}")
    return {}

llm_subclusters = prompt_llm_for_subclusters(rare_clusters)

# Apply LLM-based replacements if available
activity_subcluster_map = {}
for new_label, original_events in llm_subclusters.items():
    for orig in original_events:
        activity_subcluster_map[orig] = new_label

df[activity_col] = df[activity_col].apply(lambda x: activity_subcluster_map.get(x, x))

# Save mapping
rare_mapping_path = os.path.join("reports", f"{file_name}_rare_event_subclusters.json")
with open(rare_mapping_path, "w") as f:
    json.dump(activity_subcluster_map, f, indent=2)
print(f"📄 Saved rare activity subcluster mapping to: {rare_mapping_path}")
human_readable_subclusters_path = os.path.join("reports", f"{file_name}_rare_event_subclusters_readable.txt")
with open(human_readable_subclusters_path, "w") as f:
    for new_label, original_events in llm_subclusters.items():
        adjusted_label = new_label if new_label.lower().startswith("other") else f"Other {new_label}"
        f.write(f"{adjusted_label}:\n")
        for event in original_events:
            f.write(f"  - {event}\n")
        f.write("\n")
print(f"📄 Human-readable subcluster mapping saved to: {human_readable_subclusters_path}")

# Placeholder for semantic enrichment of events (e.g., org:role or org:resource)
# Future enhancement: enrich events with organizational metadata to allow advanced filtering.

# Detect repetitive loops in traces
print("🔁 Detecting self-loops or short loops within traces...")
from collections import Counter
loop_counts = Counter()
for _, trace_df in df.groupby("case:concept:name"):
    trace_acts = trace_df[activity_col].tolist()
    for i in range(1, len(trace_acts)):
        if trace_acts[i] == trace_acts[i-1]:
            loop_counts[trace_acts[i]] += 1

if loop_counts:
    print("🔁 Self-loop activity counts:")
    for act, count in loop_counts.items():
        print(f"  - {act}: {count}")
    os.makedirs("reports/loop_patterns", exist_ok=True)
    loop_path = os.path.join("reports/loop_patterns", f"{file_name}_self_loops.csv")
    pd.DataFrame(loop_counts.items(), columns=["Activity", "Loop Count"]).to_csv(loop_path, index=False)
    print(f"📄 Self-loop report saved to: {loop_path}")
else:
    print("✅ No immediate self-loops detected.")

print("🔄 Detecting looping patterns like A → B → A ...")
loop_patterns = Counter()
for _, trace_df in df.groupby("case:concept:name"):
    trace_acts = trace_df.sort_values("parsed_timestamp")[activity_col].tolist()
    for i in range(len(trace_acts) - 2):
        if trace_acts[i] == trace_acts[i + 2] and trace_acts[i] != trace_acts[i + 1]:
            loop_patterns[(trace_acts[i], trace_acts[i + 1], trace_acts[i + 2])] += 1

if loop_patterns:
    print("🔄 A → B → A loop patterns detected:")
    for (a1, a2, a3), count in loop_patterns.items():
        print(f"  - {a1} → {a2} → {a3}: {count} occurrences")
    os.makedirs("reports/loop_patterns", exist_ok=True)
    loop_aba_path = os.path.join("reports/loop_patterns", f"{file_name}_aba_loops.csv")
    pd.DataFrame(
        [(a1, a2, a3, count) for (a1, a2, a3), count in loop_patterns.items()],
        columns=["A", "B", "A Again", "Count"]
    ).to_csv(loop_aba_path, index=False)
    print(f"📄 A → B → A loop patterns saved to: {loop_aba_path}")
else:
    print("✅ No A → B → A loop patterns detected.")

# Trace variant analysis
print("📚 Analyzing trace variants...")
from pm4py.statistics.traces.generic.pandas import case_statistics
variants_count = case_statistics.get_variant_statistics(df, parameters={"case_id_key": "case:concept:name", "activity_key": activity_col})

for v in variants_count:
    v["count"] = v.pop("occurrences", 0)
variants_count = sorted(variants_count, key=lambda x: x["count"], reverse=True)
print("📌 Top 5 Most Frequent Trace Variants:")
for variant in variants_count[:5]:
    if variant['count'] > 0:
        print(f" - {variant['variant']} (cases: {variant['count']})")

os.makedirs("reports/trace_variants", exist_ok=True)
variant_path = os.path.join("reports/trace_variants", f"{file_name}_trace_variants.csv")
pd.DataFrame(variants_count).to_csv(variant_path, index=False)
print(f"📄 Trace variant report saved to: {variant_path}")

# Trace complexity scoring
print("📐 Calculating trace complexity metrics...")

from math import log2
from collections import Counter

variant_counts = Counter()
trace_lengths = []

for _, group in df.groupby("case:concept:name"):
    variant = tuple(group.sort_values("parsed_timestamp")[activity_col].tolist())
    variant_counts[variant] += 1
    trace_lengths.append(len(variant))

# Entropy (Shannon entropy over trace variants)
total = sum(variant_counts.values())
entropy = -sum((count/total) * log2(count/total) for count in variant_counts.values() if count > 0)

# Top N variant coverage
sorted_variants = variant_counts.most_common()
top_5_coverage = sum(count for _, count in sorted_variants[:5]) / total * 100

avg_trace_length = sum(trace_lengths) / len(trace_lengths)

print(f"🧠 Trace Entropy: {entropy:.2f}")
print(f"📊 Unique Variants: {len(variant_counts)}")
print(f"🥇 Top 5 Variant Coverage: {top_5_coverage:.2f}%")
print(f"📏 Average Trace Length: {avg_trace_length:.2f}")
print("🔍 Checking for short traces (≤1 activity)...")
short_traces = df.groupby("case:concept:name").filter(lambda x: len(x) <= 1)
if not short_traces.empty:
    print(f"⚠️ Found {short_traces['case:concept:name'].nunique()} traces with ≤1 event.")
    os.makedirs("reports/short_traces", exist_ok=True)
    short_trace_path = os.path.join("reports/short_traces", f"{file_name}_short_traces.csv")
    short_traces.to_csv(short_trace_path, index=False)
    print(f"📄 Short traces saved to: {short_trace_path}")
    # Optional removal (uncomment to apply)
    # df = df[~df["case:concept:name"].isin(short_traces["case:concept:name"])]
else:
    print("✅ No short traces detected.")

print("🤖 LLM-Based Rare Variant Clustering...")

from collections import defaultdict

# Identify rare variants
variant_df = pd.DataFrame(variant_counts.items(), columns=["variant", "count"])
rare_variant_threshold = variant_df["count"].quantile(0.05)
rare_variants_df = variant_df[variant_df["count"] <= rare_variant_threshold].reset_index(drop=True)
rare_variant_map = {i+1: variant for i, variant in enumerate(rare_variants_df["variant"])}
inverse_map = {tuple(v): i for i, v in rare_variant_map.items()}

# Format for prompt
variant_strings = [f"{i}. {' → '.join(v)}" for i, v in rare_variant_map.items()]
prompt = (
    "You are given a set of rare process trace variants. "
    "Group them into semantically meaningful clusters and suggest a label for each. "
    "Avoid overgeneralization.\n\nTrace Variants:\n" +
    "\n".join(variant_strings) +
    "\n\nReturn a JSON like:\n{\n  'Partial Declaration': [1, 3],\n  'Rejection Retry': [2],\n}"
)

try:
    result = subprocess.run(
        ["ollama", "run", "mistral"],
        input=prompt,
        capture_output=True,
        text=True,
        timeout=40
    )
    print("🧠 LLM Raw Output:\n", result.stdout)
    match = re.search(r'\{.*?\}', result.stdout, re.DOTALL)
    if match:
        raw = match.group(0)
        try:
            cluster_result = json.loads(raw.replace("'", '"'))
        except json.JSONDecodeError as e:
            print("⚠️ JSON parse error:", e)
            print("⚠️ Raw output:", raw)
            cluster_result = {}
    else:
        cluster_result = {}
except Exception as e:
    print(f"⚠️ LLM clustering failed: {e}")
    cluster_result = {}

# Build readable cluster assignments
trace_cluster_map = {}
for label, ids in cluster_result.items():
    for i in ids:
        trace_cluster_map[tuple(rare_variant_map.get(i, []))] = label

# Tag each trace with its LLM cluster label if available
cluster_labels = []
for case_id, group in df.groupby("case:concept:name"):
    variant = tuple(group.sort_values("parsed_timestamp")[activity_col].tolist())
    label = trace_cluster_map.get(variant, None)
    cluster_labels.extend([label] * len(group))

df["variant_cluster_label"] = cluster_labels

noise_labels = {"Partial Declaration", "Rejection Retry"}  # expand if more are known
if exclude_noise:
    initial_trace_count = df["case:concept:name"].nunique()
    df = df[~df["variant_cluster_label"].isin(noise_labels)]
    final_trace_count = df["case:concept:name"].nunique()
    print(f"🚫 Removed {initial_trace_count - final_trace_count} traces based on LLM noise labels.")

# Preview CSV
cluster_preview = []
for variant, label in trace_cluster_map.items():
    cluster_preview.append({
        "Cluster Label": label,
        "Variant": " → ".join(variant)
    })

if cluster_preview:
    os.makedirs("reports/rare_variant_clustering", exist_ok=True)
    with open(os.path.join("reports/rare_variant_clustering", f"{file_name}_clusters.json"), "w") as f:
        json.dump(cluster_result, f, indent=2)

    with open(os.path.join("reports/rare_variant_clustering", f"{file_name}_clusters_readable.txt"), "w") as f:
        for label, ids in cluster_result.items():
            f.write(f"{label}:\n")
            for i in ids:
                f.write(f"  - {' → '.join(rare_variant_map.get(i, []))}\n")
            f.write("\n")

    pd.DataFrame(cluster_preview).to_csv(
        os.path.join("reports/rare_variant_clustering", f"{file_name}_cluster_preview.csv"), index=False
    )

    # Optionally tag anomalies with semantic cluster
    if "anomalies" not in locals():
        anomalies = []
    for anomaly in anomalies:
        variant = tuple(df[df["case:concept:name"] == anomaly["case:concept:name"]].sort_values("parsed_timestamp")[activity_col].tolist())
        if variant in trace_cluster_map:
            anomaly["cluster_label"] = trace_cluster_map[variant]

    pd.DataFrame(anomalies).to_csv(
        os.path.join("reports/anomalies", f"{file_name}_anomaly_audit_log.csv"), index=False
    )
    print("📄 Rare variant clustering reports saved.")
print("🚨 Anomaly Detection: Identifying rare, long, and short traces...")

anomalies = []

# Rare trace variants
variant_df = pd.DataFrame(variant_counts.items(), columns=["variant", "count"])
rare_threshold = variant_df["count"].quantile(0.05)
rare_variants = set(variant_df[variant_df["count"] <= rare_threshold]["variant"])

for case_id, group in df.groupby("case:concept:name"):
    variant = tuple(group.sort_values("parsed_timestamp")[activity_col].tolist())
    if variant in rare_variants:
        anomalies.append({"case:concept:name": case_id, "reason": "rare_variant", "length": len(group)})

# Long traces
trace_lengths_series = pd.Series(trace_lengths)
long_threshold = trace_lengths_series.quantile(0.99)
for case_id, group in df.groupby("case:concept:name"):
    if len(group) > long_threshold:
        anomalies.append({"case:concept:name": case_id, "reason": "long_trace", "length": len(group)})

# Short traces (already detected, but marked here for completeness)
for case_id, group in df.groupby("case:concept:name"):
    if len(group) <= 1:
        anomalies.append({"case:concept:name": case_id, "reason": "short_trace", "length": len(group)})

if anomalies:
    print(f"⚠️ Detected {len(anomalies)} anomalous traces.")
    os.makedirs("reports/anomalies", exist_ok=True)
    anomaly_path = os.path.join("reports/anomalies", f"{file_name}_anomalous_traces.csv")
    pd.DataFrame(anomalies).to_csv(anomaly_path, index=False)
    print(f"📄 Anomalous traces saved to: {anomaly_path}")
else:
    print("✅ No anomalies detected.")

os.makedirs("reports/trace_complexity", exist_ok=True)
trace_stats_path = os.path.join("reports/trace_complexity", f"{file_name}_trace_complexity_summary.txt")
with open(trace_stats_path, "w") as f:
    f.write(f"Trace Entropy: {entropy:.2f}\n")
    f.write(f"Unique Variants: {len(variant_counts)}\n")
    f.write(f"Top 5 Variant Coverage: {top_5_coverage:.2f}%\n")
    f.write(f"Average Trace Length: {avg_trace_length:.2f}\n")

print(f"📄 Trace complexity summary saved to: {trace_stats_path}")

# Inter-event duration analysis
print("⏳ Computing inter-event durations...")
print("⏳ Computing inter-event durations & detecting anomalies...")
from tqdm import tqdm
from collections import defaultdict

duration_violations = []
trace_duration_flags = defaultdict(lambda: {"long_gaps": 0, "zero_gaps": 0, "neg_durations": 0})
duration_anomalies = []

trace_groups = df.groupby("case:concept:name")
print("📊 Evaluating trace duration anomaly thresholds...")
for case_id, group in tqdm(trace_groups, desc="⏳ Flagging duration anomalies"):
    sorted_group = group.sort_values("parsed_timestamp")
    diffs = sorted_group["parsed_timestamp"].diff().dt.total_seconds()

    for idx, dur in zip(sorted_group.index[1:], diffs[1:]):
        if dur == 0:
            trace_duration_flags[case_id]["zero_gaps"] += 1
        elif dur < 0:
            trace_duration_flags[case_id]["neg_durations"] += 1
        elif dur > 60 * 60 * 24 * 30:
            trace_duration_flags[case_id]["long_gaps"] += 1

        if dur < 0 or dur > 60 * 60 * 24 * 30:
            duration_violations.append({
                "case:concept:name": case_id,
                "activity": df.loc[idx, activity_col],
                "duration_sec": dur
            })

# Aggregate anomalous traces
for case_id, counts in trace_duration_flags.items():
    total_flags = sum(counts.values())
    if total_flags >= 3 or counts["long_gaps"] >= 2:
        duration_anomalies.append({
            "case:concept:name": case_id,
            **counts
        })

# Save violations
os.makedirs("reports/duration_violations", exist_ok=True)

if duration_violations:
    dur_violation_path = os.path.join("reports/duration_violations", f"{file_name}_inter_event_outliers.csv")
    pd.DataFrame(duration_violations).to_csv(dur_violation_path, index=False)
    print(f"📄 Duration violations saved to: {dur_violation_path}")
else:
    print("✅ No inter-event duration violations found.")

if duration_anomalies:
    auto_dur_anom_path = os.path.join("reports/duration_violations", f"{file_name}_duration_anomaly_traces.csv")
    pd.DataFrame(duration_anomalies).to_csv(auto_dur_anom_path, index=False)
    print(f"📄 Automated duration anomaly flags saved to: {auto_dur_anom_path}")
else:
    print("✅ No duration-based anomaly traces flagged.")


# Running advanced timestamp heuristics...
print("🧠 Running advanced timestamp heuristics...")
trace_groups = df.groupby("case:concept:name")
trace_groups = tqdm(trace_groups, desc="🧠 Applying advanced timestamp heuristics", unit="trace")
zero_gap_events = []
duplicate_ts = []
same_ts_conflict = []
very_large_gaps = []
for case_id, group in trace_groups:
    if skip_threshold is not None and len(group) > skip_threshold:
        skipped_traces.append(case_id)
        continue
    processed_trace_count += 1

    sorted_group = group.sort_values("parsed_timestamp")
    timestamps = sorted_group["parsed_timestamp"].tolist()
    activities = sorted_group[activity_col].tolist()

    for i in range(1, len(timestamps)):
        gap = (timestamps[i] - timestamps[i - 1]).total_seconds()
        if gap == 0:
            zero_gap_events.append({
                "case:concept:name": case_id,
                "timestamp": timestamps[i],
                "activity_1": activities[i - 1],
                "activity_2": activities[i]
            })
            df.loc[sorted_group.index[i], "parsed_timestamp"] += pd.Timedelta(seconds=1)
        if gap > 60 * 60 * 24 * 365 * 10:
            very_large_gaps.append({
                "case:concept:name": case_id,
                "gap_seconds": gap,
                "timestamp_1": timestamps[i - 1],
                "timestamp_2": timestamps[i],
                "activity_1": activities[i - 1],
                "activity_2": activities[i]
            })

zero_gap_events = []
duplicate_ts = []
same_ts_conflict = []
very_large_gaps = []

# Role Inference and Ordering for Duplicate Timestamps Handling
if "org:role" not in df.columns:
    def query_llm_for_role_column(columns, sample_values):
        prompt = f"""You are given a list of event log column names and sample values. Choose the column that most likely represents the role or job title of the actor involved in each activity.
 
Columns:
{columns}
 
Sample values:
{json.dumps(sample_values, indent=2)}
 
Return your answer as a JSON object like:
{{"role_column": "your_best_guess_here"}}"""
 
        try:
            result = subprocess.run(["ollama", "run", "mistral"],
                                    input=prompt,
                                    capture_output=True,
                                    text=True,
                                    timeout=20)
            match = re.search(r'\{.*?\}', result.stdout, re.DOTALL)
            if match:
                response_json = json.loads(match.group(0))
                return response_json.get("role_column", None)
        except Exception as e:
            print(f"⚠️ LLM role column inference failed: {e}")
        return None
 
        sample_values = df.sample(min(len(df), 5)).to_dict(orient='records')
        suggested_role_col = query_llm_for_role_column(list(df.columns), sample_values)
        if suggested_role_col and suggested_role_col in df.columns:
            df["org:role"] = df[suggested_role_col]
            print(f"✅ Added 'org:role' based on column: {suggested_role_col}")
 
    if "org:role" in df.columns:
        roles = df["org:role"].dropna().unique().tolist()
 
        def query_llm_for_role_ordering(roles):
            prompt = f"""You are given a list of roles involved in business process execution. Order these roles from lowest rank (e.g., initiator) to highest (e.g., final approver or decision maker). Return as a list.
 
Roles:
{roles}
 
Return your answer as a JSON list like:
["Employee", "Supervisor", "Director"]
"""
            try:
                result = subprocess.run(["ollama", "run", "mistral"],
                                        input=prompt,
                                        capture_output=True,
                                        text=True,
                                        timeout=20)
                match = re.search(r'\[.*?\]', result.stdout, re.DOTALL)
                if match:
                    return json.loads(match.group(0))
            except Exception as e:
                print(f"⚠️ LLM role order inference failed: {e}")
            return roles  # fallback
 
        role_order = query_llm_for_role_ordering(roles)
        role_rank_map = {role: i for i, role in enumerate(role_order)}
    else:
        role_rank_map = {}
    

        trace_lengths = df.groupby("case:concept:name").size()
        if len(trace_lengths) > 150000:
            skip_threshold = np.percentile(trace_lengths, 99.5)
            print(f"⚙️ Large log detected. Will skip traces longer than {skip_threshold:.0f} events.")
        else:
            skip_threshold = None  # do not skip traces for small logs

        skipped_traces = []
        processed_trace_count = 0
        for case_id, group in trace_groups:
            if skip_threshold is not None and len(group) > skip_threshold:
                skipped_traces.append(case_id)
                continue
            processed_trace_count += 1



        sorted_group = group.sort_values("parsed_timestamp")
        timestamps = sorted_group["parsed_timestamp"].tolist()
        activities = sorted_group[activity_col].tolist()
 
        for i in range(1, len(timestamps)):
            gap = (timestamps[i] - timestamps[i - 1]).total_seconds()
            if gap == 0:
                zero_gap_events.append({
                    "case:concept:name": case_id,
                    "timestamp": timestamps[i],
                    "activity_1": activities[i - 1],
                    "activity_2": activities[i]
                })
                # Introduce 1-second delta to preserve order
                df.loc[sorted_group.index[i], "parsed_timestamp"] += pd.Timedelta(seconds=1)
            if gap > 60 * 60 * 24 * 365 * 10:  # over 10 years
                very_large_gaps.append({
                    "case:concept:name": case_id,
                    "gap_seconds": gap,
                    "timestamp_1": timestamps[i - 1],
                    "timestamp_2": timestamps[i],
                    "activity_1": activities[i - 1],
                    "activity_2": activities[i]
                })
 
        # Duplicate timestamps
        dup_ts = sorted_group["parsed_timestamp"].duplicated(keep=False)
        if dup_ts.any():
            same_ts_indices = sorted_group[dup_ts].index.tolist()
            grouped_same_ts = sorted_group.loc[same_ts_indices].groupby("parsed_timestamp")
    
            for ts, group_ts in grouped_same_ts:
                starts = group_ts[activity_col].str.contains("start", case=False, na=False)
                ends = group_ts[activity_col].str.contains("end", case=False, na=False)
    
                if starts.sum() == 1:
                    # One is start, others are not
                    non_start_idx = group_ts[~starts].index
                    for i, idx in enumerate(non_start_idx, start=1):
                        df.loc[idx, "parsed_timestamp"] += pd.Timedelta(seconds=i)
                elif starts.sum() > 1:
                    starts_group = group_ts[starts]
                    if "case:concept:name" in starts_group.columns:
                        case_ids = starts_group["case:concept:name"].tolist()
                        if not use_llm_timestamp:
                            print("ℹ️ Skipping LLM-based timestamp ranking due to --no-llm-timestamp flag.")
                            for i, cid in enumerate(case_ids, start=1):
                                idx = starts_group[starts_group["case:concept:name"] == cid].index
                                if not idx.empty:
                                    df.loc[idx[0], "parsed_timestamp"] += pd.Timedelta(seconds=i)
                            continue
                        prompt = (
                            "You are given a list of case IDs. Rank them from earliest to latest based on context.\n"
                            "Only return a JSON list with the sorted case IDs, like this:\n"
                            '["ID1", "ID2", "ID3"]\n\n'
                            f"Case IDs:\n{json.dumps(case_ids)}"
                        )
                        try:
                            result = subprocess.run(["ollama", "run", "mistral"],
                                                    input=prompt,
                                                    capture_output=True,
                                                    text=True,
                                                    timeout=20)
                            match = re.search(r'\[.*?\]', result.stdout, re.DOTALL)
                            if match:
                                try:
                                    ranked_ids = json.loads(match.group(0))
                                except json.JSONDecodeError as e:
                                    print(f"⚠️ JSON parse error from LLM: {e}")
                                    ranked_ids = case_ids
                                    os.makedirs("logs", exist_ok=True)
                                    with open("logs/llm_failures.log", "a") as f:
                                        f.write(f"Prompt:\n{prompt}\nResponse:\n{result.stdout}\nError:\n{str(e)}\n\n")
                                for i, cid in enumerate(ranked_ids):
                                    idx = starts_group[starts_group["case:concept:name"] == cid].index
                                    if not idx.empty:
                                        df.loc[idx[0], "parsed_timestamp"] += pd.Timedelta(seconds=i)
                        except Exception as e:
                            print(f"⚠️ LLM case ranking failed: {e}")
                            for i, idx in enumerate(starts_group.index, start=1):
                                df.loc[idx, "parsed_timestamp"] += pd.Timedelta(seconds=i)
    
                # Handle middle events (non-start/end)
                middle_events = group_ts[~(starts | ends)]
                if not middle_events.empty and "org:role" in df.columns and role_rank_map:
                    middle_sorted = middle_events.sort_values(by="org:role", key=lambda x: x.map(role_rank_map).fillna(-1))
                    for i, idx in enumerate(middle_sorted.index):
                        df.loc[idx, "parsed_timestamp"] += pd.Timedelta(seconds=i)
    
                # Handle end timestamps
                if ends.sum() == 1:
                    end_idx = group_ts[ends].index
                    df.loc[end_idx, "parsed_timestamp"] += pd.Timedelta(seconds=len(group_ts))
                elif ends.sum() > 1:
                    ends_group = group_ts[ends]
                    if "case:concept:name" in ends_group.columns:
                        case_ids = ends_group["case:concept:name"].tolist()
                        if not use_llm_timestamp:
                            print("ℹ️ Skipping LLM-based timestamp ranking due to --no-llm-timestamp flag.")
                            for i, cid in enumerate(case_ids, start=1):
                                idx = ends_group[ends_group["case:concept:name"] == cid].index
                                if not idx.empty:
                                    df.loc[idx[0], "parsed_timestamp"] += pd.Timedelta(seconds=len(group_ts) + i)
                            continue
                        prompt = (
                            "You are given a list of case IDs. Rank them from earliest to latest based on context.\n"
                            "Only return a JSON list with the sorted case IDs, like this:\n"
                            '["ID1", "ID2", "ID3"]\n\n'
                            f"Case IDs:\n{json.dumps(case_ids)}"
                        )
                        try:
                            result = subprocess.run(["ollama", "run", "mistral"],
                                                    input=prompt,
                                                    capture_output=True,
                                                    text=True,
                                                    timeout=20)
                            match = re.search(r'\[.*?\]', result.stdout, re.DOTALL)
                            if match:
                                try:
                                    ranked_ids = json.loads(match.group(0))
                                except json.JSONDecodeError as e:
                                    print(f"⚠️ JSON parse error from LLM: {e}")
                                    ranked_ids = case_ids
                                    os.makedirs("logs", exist_ok=True)
                                    with open("logs/llm_failures.log", "a") as f:
                                        f.write(f"Prompt:\n{prompt}\nResponse:\n{result.stdout}\nError:\n{str(e)}\n\n")
                                for i, cid in enumerate(ranked_ids):
                                    idx = ends_group[ends_group["case:concept:name"] == cid].index
                                    if not idx.empty:
                                        df.loc[idx[0], "parsed_timestamp"] += pd.Timedelta(seconds=len(group_ts) + i)
                        except Exception as e:
                            print(f"⚠️ LLM end-case ranking failed: {e}")
                            for i, idx in enumerate(ends_group.index, start=1):
                                df.loc[idx, "parsed_timestamp"] += pd.Timedelta(seconds=len(group_ts) + i)

# Save all heuristics to reports
if "role_rank" in df.columns:
    df.drop(columns=["role_rank"], inplace=True)
os.makedirs("reports/timestamp_heuristics", exist_ok=True)

if zero_gap_events:
    pd.DataFrame(zero_gap_events).to_csv(f"reports/timestamp_heuristics/{file_name}_zero_time_gaps.csv", index=False)
    print(f"⚠️ Found {len(zero_gap_events)} zero-time gaps.")

if very_large_gaps:
    pd.DataFrame(very_large_gaps).to_csv(f"reports/timestamp_heuristics/{file_name}_large_time_gaps.csv", index=False)
    print(f"⚠️ Found {len(very_large_gaps)} very large time gaps (>10y).")

if duplicate_ts:
    pd.DataFrame(duplicate_ts).to_csv(f"reports/timestamp_heuristics/{file_name}_duplicate_timestamps.csv", index=False)
    print(f"⚠️ Found {len(duplicate_ts)} duplicate timestamps.")

if same_ts_conflict:
    pd.DataFrame(same_ts_conflict).to_csv(f"reports/timestamp_heuristics/{file_name}_same_ts_conflict.csv", index=False)
    print(f"⚠️ Found {len(same_ts_conflict)} traces with same timestamp but conflicting activity order.")
else:
    print("✅ No advanced timestamp anomalies detected.")

### Moved DFG extraction and comparison block (after rare subclustering and label replacement)
print("📊 Extracting Directly-Follows Graph (DFG) before cleaning...")
# Ensure 'time:timestamp' is in datetime format for DFG discovery
df["time:timestamp"] = pd.to_datetime(df["time:timestamp"], errors="coerce")
from pm4py.algo.discovery.dfg import algorithm as dfg_algorithm
dfg_before = dfg_algorithm.apply(df, parameters={"case_id_key": "case:concept:name", "activity_key": "original_activity"})

dfg_before_path = os.path.join("reports", f"{file_name}_dfg_before_cleaning.csv")
pd.DataFrame([{"From": k[0], "To": k[1], "Frequency": v} for k, v in dfg_before.items()]).to_csv(dfg_before_path, index=False)

print("📊 Extracting Directly-Follows Graph (DFG) after cleaning...")
dfg_after = dfg_algorithm.apply(df, parameters={"case_id_key": "case:concept:name", "activity_key": activity_col})
 
# DFG-based noise filtering: Identify low-frequency terminal activities
from collections import defaultdict

print("🧹 Evaluating contextual noise via DFG...")

in_degrees = defaultdict(int)
out_degrees = defaultdict(int)
for (src, tgt), freq in dfg_after.items():
    out_degrees[src] += 1
    in_degrees[tgt] += 1

potential_noise = []
low_freq_threshold = 0.5  # activities under 0.5% frequency
freq_map = dict(zip(activity_counts['Activity'], activity_counts['Percentage']))

for act in df[activity_col].unique():
    freq = freq_map.get(act, 0)
    if freq < low_freq_threshold and (in_degrees[act] == 0 or out_degrees[act] == 0):
        potential_noise.append(act)

if potential_noise:
    print("🧹 Potential DFG-based Noise Activities:")
    for act in potential_noise:
        print(f"  - {act} (in: {in_degrees[act]}, out: {out_degrees[act]}, freq: {freq_map.get(act, 0):.2f}%)")

    # Save to report
    os.makedirs("reports/contextual_noise", exist_ok=True)
    noise_path = os.path.join("reports/contextual_noise", f"{file_name}_dfg_noise_candidates.csv")
    pd.DataFrame({
        "Activity": potential_noise,
        "In-Degree": [in_degrees[a] for a in potential_noise],
        "Out-Degree": [out_degrees[a] for a in potential_noise],
        "Frequency (%)": [freq_map.get(a, 0) for a in potential_noise]
    }).to_csv(noise_path, index=False)
    print(f"📄 Contextual noise report saved to: {noise_path}")
else:
    print("✅ No DFG-based noise candidates detected.")

if exclude_noise and potential_noise:
    print("🚫 Excluding DFG-based noise activities from the log...")
    df = df[~df[activity_col].isin(potential_noise)]


dfg_after_path = os.path.join("reports", f"{file_name}_dfg_after_cleaning.csv")
pd.DataFrame([{"From": k[0], "To": k[1], "Frequency": v} for k, v in dfg_after.items()]).to_csv(dfg_after_path, index=False)

def compare_dfgs(dfg1, dfg2):
    s1 = set(dfg1.keys())
    s2 = set(dfg2.keys())
    only_in_before = s1 - s2
    only_in_after = s2 - s1
    changed_freq = [(k, dfg1[k], dfg2[k]) for k in s1 & s2 if dfg1[k] != dfg2[k]]

    print(f"\n🔍 DFG Comparison Summary:")
    print(f" - Transitions only in original: {len(only_in_before)}")
    print(f" - Transitions only in cleaned:  {len(only_in_after)}")
    print(f" - Transitions with changed frequency: {len(changed_freq)}")

    if only_in_before:
        print("⚠️ Transitions lost during cleaning:")
        for f, t in only_in_before:
            print(f"  - {f} → {t} (was {dfg1[(f, t)]})")

    if only_in_after:
        print("➕ Transitions newly introduced:")
        for f, t in only_in_after:
            print(f"  - {f} → {t} (now {dfg2[(f, t)]})")

    if changed_freq:
        print("🔁 Transitions with changed frequency:")
        for (f, t), v1, v2 in changed_freq:
            print(f"  - {f} → {t}: {v1} → {v2}")

compare_dfgs(dfg_before, dfg_after)

strengthened = [(k, dfg_before[k], dfg_after[k]) for k in dfg_before if k in dfg_after and dfg_after[k] > dfg_before[k]]
if strengthened:
    print("\n💪 Transitions strengthened due to normalization:")
    for (f, t), before, after in strengthened:
        print(f"  - {f} → {t}: {before} → {after}")
    strengthened_path = os.path.join("reports", f"{file_name}_transitions_strengthened.csv")
    pd.DataFrame([{"From": f, "To": t, "Before": b, "After": a} for (f, t), b, a in strengthened]).to_csv(strengthened_path, index=False)
    print(f"📄 Strengthened transitions saved to: {strengthened_path}")
else:
    print("\nℹ️ No transitions were strengthened after cleaning.")

print("\n📋 Checking for missing values in the DataFrame...")
main_columns = ["case:concept:name", "concept:name", "time:timestamp"]
missing_summary = df[main_columns].isnull().sum()
total_rows = len(df)

for col in main_columns:
    missing_count = missing_summary[col]
    if missing_count > 0:
        percent = (missing_count / total_rows) * 100
        print(f"⚠️ Column '{col}' has {missing_count} missing values ({percent:.2f}%)")
if missing_summary.sum() == 0:
    print("✅ No missing values detected in the key columns.")

if output_path:
    xes_path = output_path
    csv_path = os.path.splitext(output_path)[0] + ".csv"
else:
    csv_path = os.path.join(output_dir, f"{file_name}_cleaned.csv")
    xes_path = os.path.join(output_dir, f"{file_name}_cleaned.xes")

df.to_csv(csv_path, index=False)
from pm4py.objects.conversion.log import converter as log_converter
log_from_df = log_converter.apply(df, variant=log_converter.Variants.TO_EVENT_LOG, parameters={"case_id_key": "case:concept:name"})
pm4py.write_xes(log_from_df, xes_path)

### Moved Trace Count Comparison block (moved here)
print(f"\n📌 Trace Count Comparison:")
print(f" - Original traces: {original_trace_count}")
print(f" - Traces after cleaning: {cleaned_trace_count}")
if original_trace_count != cleaned_trace_count:
    trace_diff_path = os.path.join("reports", f"{file_name}_trace_diff_summary.txt")
    with open(trace_diff_path, "w") as f:
        f.write(f"Trace Count Mismatch:\n")
        f.write(f"Original: {original_trace_count}\n")
        f.write(f"Cleaned:  {cleaned_trace_count}\n")
    print(f"📄 Trace count diff saved to: {trace_diff_path}")
    print("⚠️ Trace count mismatch detected!")
else:
    print("✅ All traces preserved.")

print("\n📊 Activity Frequency Analysis:")
activity_counts = df[activity_col].value_counts().reset_index()
activity_counts.columns = ['Activity', 'Frequency']
total_activities = activity_counts['Frequency'].sum()
activity_counts['Percentage'] = activity_counts['Frequency'] / total_activities * 100

# Save to reports
activity_freq_path = os.path.join("reports", f"{file_name}_activity_frequencies.csv")
activity_counts.to_csv(activity_freq_path, index=False)
print(f"📄 Activity frequency report saved to: {activity_freq_path}")

import matplotlib.pyplot as plt

# Subcluster visual summary (if any)
if llm_subclusters:
    plt.figure(figsize=(10, 5))
    cluster_names = list(llm_subclusters.keys())
    cluster_sizes = [len(events) for events in llm_subclusters.values()]
    plt.barh(cluster_names, cluster_sizes)
    plt.xlabel("Number of Events Grouped")
    plt.title("Rare Activity Subclusters")
    plt.tight_layout()
    visual_path = os.path.join("reports", f"{file_name}_rare_event_subclusters_bar.png")
    plt.savefig(visual_path)
    print(f"📊 Rare subcluster chart saved to: {visual_path}")

print(f"✅ Cleaned log saved to:\n- {csv_path}\n- {xes_path}")
if skip_threshold is not None and skipped_traces:
    print(f"⚠️ Skipped {len(skipped_traces)} traces during advanced timestamp heuristics due to size threshold.")

if processed_trace_count == 0:
    print("⚠️ No traces were processed in advanced timestamp heuristics. Skipping anomaly detection.")
else:
    print("✅ Advanced timestamp heuristics completed.")
