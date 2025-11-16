import pandas as pd

raw = pd.read_csv("data/raw/RequestForPayment.csv")
cleaned = pd.read_csv("data/processed/RequestForPayment_cleaned.csv")

raw_names = set(raw["concept:name"].unique())
cleaned_names = set(cleaned["concept:name"].unique())

print("Only in raw:", raw_names - cleaned_names)
print("Only in cleaned:", cleaned_names - raw_names)
print("Common:", raw_names & cleaned_names)