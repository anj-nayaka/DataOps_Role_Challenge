import pandas as pd
s = pd.read_csv("patient_studies.csv")
print(s["risk_flag"].value_counts(dropna=False))
print(s["outcome"].value_counts(dropna=False))