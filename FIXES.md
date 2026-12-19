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

## 8. Added metric: anatomy-scan timing
**Options considered:**
- Data quality score per clinic: useful, but purely operational.
- Head size against gestational age: clinically strong, but needs a reference growth chart.
- Patients without biometry flagged as needing monitoring: rejected, because missing data in this extract does not prove a mother is unmonitored.
- Anatomy-scan timing: chosen.

**Why it matters:** the 18 to 22 week scan is when most fetal anomalies (heart defects, spina bifida, cleft lip) are found. A scan in that window gives the family reassurance, or time for counselling, further tests and delivery planning. Too early, and organs like the heart can't be fully assessed. Too late, and options narrow; in India the MTP Act limit is 24 weeks for most cases.

**How:** one row per study. The cleaned GA is grouped as early (<18w), in window (18 to 22w), late (>22w) or unknown, then shown as a percentage per clinic.

**Result:** 17 to 30% of studies fall in the window. CLN-07 is highest (30.5%) and CLN-06 lowest (16.9%). The metric depends on the GA fix in step 2. With the old bugs, it would have been meaningless.

**Limitation:** a late scan is not necessarily a missed anatomy scan. It may be a third-trimester growth scan, with the anatomy scan done elsewhere. The data has no scan-type column.

## 9. Summary counted images, not studies
**Found:** biometry has one row per image, and `pct_flagged` averaged over rows. A study with 3 images counted 3 times, so clinics that take more images looked riskier.

**Fix:** `drop_duplicates("study_id")` at the start of `summarize_by_clinic`.

**Result:** small changes in 5 clinics (CLN-04 went from 27.1% to 27.5%). The gap would grow with more images per study.

**Trade-off:** `avg_bpd_mm` now uses the first image of each study.