# Fixes, step by step

Each step below is one commit.

## 1. Crash on malformed notes
**Found:** `parse_notes` sends every note starting with `{` to `json.loads()`. 160 notes start with `{`, and they come in three forms:
- Valid: `{"twin": false, "presentation": "breech"}`
- Trailing comma: `{"twin": false, "presentation": "breech",}`
- Missing closing brace: `{"twin": false, "presentation": "breech"`

`json.loads` is strict, so one bad note stopped the whole pipeline.

**Fix:** try strict parsing first. If it fails, remove a trailing comma, add a missing `}` and try again. Each note gets a status: `empty`, `free_text`, `ok`, `repaired` or `unparseable`.

**Result:** 22 notes repaired, none lost.

**Isn't this hardcoding?** Partly. It repairs the two patterns seen in this data. A new kind of error won't crash the pipeline and won't disappear silently either: it is marked `unparseable` so someone can look at it.

## 2. Impossible gestational ages
**Found:** after the crash fix, clinic averages showed 44, 51 and 66 weeks. A full-term pregnancy is about 40 weeks, so the data was still wrong. The largest raw values were 265 and 240, which make sense as days (37.9 and 34.3 weeks).

**Fix (`normalize_gestational_age`):**
- Plain numbers above 45 are treated as days and divided by 7. No pregnancy reaches 45 weeks, and the data has a clear gap between the two groups (weeks up to 37.7, days from 62).
- `d // 7` changed to `d / 7`. Integer division turned "24w3d" into 24.0 instead of 24.43.
- Values outside 4 to 45 weeks (for example -4) become NaN.

**Result:** every clinic averages 23 to 25 weeks, which is typical for mid-pregnancy scans.

## 3. Only 384 of 438 biometry rows merged
**Found:** study IDs in the biometry file were inconsistent: stray spaces (`"STU-00415 "`), lowercase (`"stu-00415"`) and missing dashes (`"STU00013"`). The inner join silently dropped every one. The studies file also had 6 exact duplicate rows, and `n_studies` counted measurements instead of studies.

**Fix:** one function normalizes every ID to `STU-00000` in both files. Exact duplicates are dropped, and `n_studies` uses `nunique`.

**Result:** all 438 biometry rows join.

## 4. Manufacturer names
**Found:** 14 spellings for 4 companies (`GE`, `ge healthcare`, `G.E. Healthcare`, `PHILIPS`...). The old check `"ge" in name` missed "G.E." and would wrongly match any future name containing "ge".

**Fix:** remove punctuation, lowercase, and map on the first word.

**Result:** exactly 4 manufacturers.

## 5. Other columns
| Column | Problem | Fix | Result |
|--------|---------|-----|--------|
| `scan_date` | 4 formats; `errors="coerce"` blanked 224 of 456 | `format="mixed"`, read as US month-first, shown as DD/MM/YYYY | 0 unparsed |
| `birth_weight_g` | Some values in kg (3.62) | Values under 10 multiplied by 1000 | 31 converted to grams |
| `risk_flag` | 10 labels from two schemes (y/yes/1/N/no/0 and Low/Normal/High) | Mapped to True/False | Unknown labels become NaN |
| `outcome` | `Live Birth `, `live_birth`, `LiveBirth`... | Letters only, then mapped | `Live birth` / `Stillbirth` |
| `maternal_age` | Ages of 3 and 130 | Outside 12 to 60 becomes NaN | 6 values |

The 50 blank risk flags and 115 blank outcomes were already blank in the raw file, so no label was missed. A blank outcome most likely means the baby has not been born yet.

## 6. Studies without biometry
**Found:** `n_studies` summed to 430, but there are 450 unique studies.

**Fix:** `how="left"` in `merge_datasets`, plus a printed count.

**Result:** 20 studies with no biometry are now kept and counted. In clinical data a missing scan is information and should stay visible.

## 7. Slow `flag_high_risk`
**Found:** the docstring says the job will run on about 500K studies. The function looped over every row with `.iloc`, and for each row looped over every clinic.

**Fix:** one merge attaches each clinic's threshold to every row, then a single comparison sets the flag. Missing values give False, as before.

**Check:** I ran the old and new versions side by side. The flags were identical.

## 8. Added metric: fetal biometry z-scores
- **Why:** I wanted a metric that connects data quality with patient care. A growth measurement
  only reassures a family if it is accurate, so I compared every measurement with a published standard.
- **First attempt:** anatomy-scan timing (% of scans at 18-22 weeks). I dropped it because without a
  scan-type column a "late" scan could just be a growth scan, so it could not say anything about care.
- **Other options I considered:** a data-quality score per clinic, and a care-gap metric. I rejected
  the care gap because missing measurements in this file do not prove a mother is not being monitored.
- **How:** INTERGROWTH-21st equations (Lancet 2014, Table 2) give the typical value and spread at each GA.
  `z = (value - typical) / spread`, only for GA 14-40 weeks. A study counts once, using its largest |z|.
- **Result:** every clinic had 90-95% of studies beyond +/-2 SD. That is not believable, so I looked closer.

## 9. AC column is probably a diameter
- **Found:** AC z-scores averaged -12.9. Average `ac_mm` is 66 mm while HC is 225 mm. In real babies
  AC and HC are about the same size.
- **Check:** `check_ac_units` multiplies AC by pi without changing the data. The mean z becomes +2.0.
- **Decision:** flag it, do not convert. AC is left out of the z-score flags until the unit is confirmed.

## 10. Measurements do not match real growth
- **Found:** the z-score chart shows the same downward slope in BPD, HC and FL (+8 SD early, -5 SD late).
- **Meaning:** the measurements grow more slowly with GA than real babies. Likely how the synthetic
  data was generated. No clinic stands out.
- **Takeaway:** the metric works as a plausibility check. On this data it shows the source does not
  follow real fetal growth, which is what you want to catch before anyone uses it.