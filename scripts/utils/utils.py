import os
import pandas as pd
import pm4py

# ---------------------- File Handling Utilities ----------------------

def load_xes_log(filepath):
    """
    Load XES event log file.
    """
    if not os.path.exists(filepath):
        raise FileNotFoundError(f"File '{filepath}' does not exist.")
    log = pm4py.read_xes(filepath)
    print(f"Loaded XES log from '{filepath}' with {len(log)} events.")
    return log

def load_csv_log(filepath):
    """
    Load CSV event log file.
    """
    if not os.path.exists(filepath):
        raise FileNotFoundError(f"File '{filepath}' does not exist.")
    df = pd.read_csv(filepath)
    print(f"Loaded CSV log from '{filepath}' with {len(df)} rows.")
    return df

def save_csv(df, output_path, index=False):
    """
    Save DataFrame to CSV.
    """
    df.to_csv(output_path, index=index)
    print(f"Data saved to '{output_path}'")

def save_xes(log, output_path):
    """
    Save event log to XES format.
    """
    pm4py.write_xes(log, output_path)
    print(f"Event log saved as XES to '{output_path}'")

# ---------------------- Common Data Transformations ----------------------

def standardize_event_names(log_df, event_column="concept:name"):
    """
    Lowercase and strip event names for consistency.
    """
    log_df[event_column] = log_df[event_column].str.lower().str.strip()
    print("Event names standardized (lowercased and stripped).")
    return log_df

def convert_timestamps(log_df, timestamp_column="time:timestamp"):
    """
    Convert timestamp column to pandas datetime.
    """
    log_df[timestamp_column] = pd.to_datetime(log_df[timestamp_column], errors='coerce')
    print(f"Timestamps in column '{timestamp_column}' converted to datetime.")
    return log_df

# ---------------------- Directory Helpers ----------------------

def create_directories():
    """
    Ensure required directories exist.
    """
    dirs = ["data/raw", "data/processed", "output/graphs", "output/relations"]
    for directory in dirs:
        os.makedirs(directory, exist_ok=True)
    print("Ensured required directories exist:", ", ".join(dirs))

# ---------------------- Event Cluster Mapping ----------------------

def get_default_cluster_map():
    """
    Default mapping for event clustering.
    """
    return {
        "permit submitted by employee": "Permit Submission",
        "permit final_approved by supervisor": "Permit Approval",
        "permit approved by supervisor": "Permit Approval",
        "permit final_approved by director": "Permit Approval",
        "permit approved by pre_approver": "Permit Approval",
        "permit approved by administration": "Permit Approval",
        "permit approved by budget owner": "Permit Approval",
        "permit rejected by supervisor": "Permit Rejection",
        "permit rejected by pre_approver": "Permit Rejection",
        "permit rejected by administration": "Permit Rejection",
        "permit rejected by budget owner": "Permit Rejection",
        "permit rejected by employee": "Permit Rejection",
        "permit rejected by missing": "Permit Rejection",
        "request for payment submitted by employee": "Payment Request",
        "request for payment saved by employee": "Payment Request",
        "request for payment final_approved by supervisor": "Payment Approval",
        "request for payment approved by supervisor": "Payment Approval",
        "request for payment final_approved by director": "Payment Approval",
        "request for payment approved by pre_approver": "Payment Approval",
        "request for payment approved by administration": "Payment Approval",
        "request for payment approved by budget owner": "Payment Approval",
        "request for payment rejected by missing": "Payment Rejection",
        "request for payment rejected by pre_approver": "Payment Rejection",
        "request for payment rejected by employee": "Payment Rejection",
        "request for payment rejected by supervisor": "Payment Rejection",
        "request for payment rejected by administration": "Payment Rejection",
        "request for payment rejected by budget owner": "Payment Rejection",
        "request payment": "Payment Request",
        "payment handled": "Payment Handled"
    }

# ---------------------- Summary ----------------------

def print_unique_events(log_df, column="concept:name"):
    """
    Print summary of unique events.
    """
    unique_events = log_df[column].unique()
    print(f"\nTotal unique event types: {len(unique_events)}")
    for event in unique_events:
        print("-", event)