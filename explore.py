import pandas as pd
df = pd.read_csv("analysis_ready.csv")
print(df.sort_values("gestational_age_weeks", ascending=False)[["gestational_age_at_scan","gestational_age_weeks"]].head(15))