# Prenatal Ultrasound Pipeline: Bug Fixes and Improvements

This pipeline cleans two clinic data files (patient studies and fetal biometry), merges them, flags early-review cases and produces a per-clinic summary. The original script crashed and, once running, produced clinically impossible results. This repo contains my fixes, one commit per step.

## How to run
```
pip install pandas numpy matplotlib seaborn
python pipeline.py
```

## Outputs
- `analysis_ready.csv`: cleaned, merged data, including a z-score for each measurement
- `clinic_summary.png`: average gestational age at scan by clinic
- `biometry_zscores_by_clinic.csv`: added metric, per clinic
- `biometry_zscores.png`: added metric, BPD / HC / FL z-scores against gestational age
- `explore.py`: the checks I ran to verify each fix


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
| 8 | No check that measurements are realistic for the baby's age | Bad values pass silently | Z-scores against the INTERGROWTH-21st standard (added metric) |
| 9 | `ac_mm` about 1/3 of the expected size at every age | AC unusable | Flagged as a likely diameter, left out of scoring, not converted |

Full details for each step: [FIXES.md](FIXES.md)

## Added metric: fetal biometry z-scores
Each measurement (BPD, HC, AC, FL) is compared with the INTERGROWTH-21st international
standard for healthy pregnancies (Papageorghiou et al., *The Lancet* 2014; 384: 869-79, Table 2).
The paper gives the typical value and the normal spread at every gestational age from 14 to 40 weeks.

`z = (measured value - typical value at this GA) / normal spread at this GA`

- z = 0 is exactly typical; about 95% of healthy babies fall between -2 and +2.
- Per clinic: % of studies with a value between 2 and 4 SD from typical (possible growth concern),
  % beyond 4 SD (more likely a data-entry error), and the mean z for each measurement.

**Why this metric:** healthcare is an empathetic field. Behind each row is a family waiting
to hear their baby is growing well, and that reassurance depends on the measurements being right.
This check sits between data quality and clinical care: it catches values that cannot be real
before anyone draws conclusions from them.

**What it found:**
1. **AC is probably a diameter, not a circumference.** As recorded it is 13 SD below the standard
   on average. Multiplied by pi it is +2.0, close to the other measurements. I did not convert it,
   because that would be a guess. AC is left out of the flags until the data source confirms the unit.
2. **Measurements do not grow with GA the way real babies do.** BPD, HC and FL all show the same
   slope: about +8 SD at 15 weeks and -3 to -6 SD by 35 weeks. Real data would sit in a flat band
   around 0. As a result, 90-95% of studies in every clinic fall outside +/-2 SD.
3. **No clinic stands out.** Mean z-scores are similar across all seven, so the issue is the data
   source, not one site.

**Limitation:** the data is synthetic, so these results describe the dataset, not real babies.
I would not report any clinical finding from them. On real data, the same code would show
which measurements and which clinics need a closer look.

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
