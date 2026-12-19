# Prenatal Ultrasound Pipeline: Bug Fixes and Improvements

This pipeline cleans two clinic data files (patient studies and fetal biometry), merges them, flags early-review cases and produces a per-clinic summary. The original script crashed and, once running, produced clinically impossible results. This repo contains my fixes, one commit per step.

## How to run
```
pip install pandas numpy matplotlib seaborn
python pipeline.py
```

## Outputs
- `analysis_ready.csv`: cleaned, merged data
- `clinic_summary.png`: per-clinic summary chart
- `anatomy_scan_timing.csv`: my added metric

## Summary of fixes
| # | Problem | Effect | Fix |
|---|---------|--------|-----|
| 1 | Malformed JSON in notes | Pipeline crashed | Tolerant parser, 22 notes repaired, status column |
| 2 | GA in days read as weeks; `//` dropped days | Clinic averages up to 66 weeks | Values over 45 treated as days; `/` instead of `//` |
| 3 | Inconsistent study IDs; duplicate rows | 54 biometry rows failed to join | Normalized IDs, dropped 6 duplicates |
| 4 | 14 spellings of 4 manufacturers | Split and wrong groups | Punctuation removed, first-word mapping |
| 5 | Mixed formats in date, weight, risk, outcome, age | 224 dates blank, kg mixed with g | Each column standardized |
| 6 | Inner join | 20 studies silently dropped | Left join, count printed |
| 7 | Row-by-row loop in `flag_high_risk` | Too slow for 500K studies | Rewritten as a merge, output verified identical |
| 8 | `pct_flagged` counted images, not studies | Clinics with more images looked riskier | One row per study in the summary |

Full details for each step: [FIXES.md](FIXES.md)

## Added metric: anatomy-scan timing
The share of studies per clinic scanned before, within or after the 18 to 22 week window, when most fetal anomalies are detected. Result: only 17 to 30% fall in the window. Details and limitations are in FIXES.md.

## Assumptions
- Plain GA numbers above 45 are days. The data splits cleanly: weeks are 37.7 or below, days are 62 or above.
- Dates are US month-first (11/27/2025 only works that way). They are shown as DD/MM/YYYY.
- "Low" and "Normal" risk both mean not high risk. To be confirmed with the clinics.
- Impossible values (GA of -4, maternal age of 3 or 130) are set to NaN, not guessed.

## Scaling to 500K studies
- `flag_high_risk` is now vectorized.
- Validate each file's columns and types when it arrives, and move bad rows to a quarantine file for review rather than dropping them.
- Process only new studies each night and store data as Parquet.
- Log row counts at each step (loaded, repaired, dropped, merged) and alert when they change sharply.

## Next steps
- Ask clinics to record scan type, so the timing metric can separate anatomy scans from growth scans.
- Add unit tests for each cleaning function.
