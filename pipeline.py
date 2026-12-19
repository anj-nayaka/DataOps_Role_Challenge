"""
Prenatal Imaging Data Pipeline
Origin Medical Research Lab -- Clinical Data Engineering

Ingests patient/study metadata and fetal biometry measurements, cleans and
normalizes key fields, merges the two sources into one analysis-ready
table, and produces a summary report + a visualization comparing clinics.

Run:
    python pipeline.py

Inputs (same folder):
    patient_studies.csv
    fetal_biometry.csv

Output:
    analysis_ready.csv
    clinic_summary.png
    biometry_zscores_by_clinic.csv
    biometry_zscores.png
"""

import json
import re

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

STUDIES_PATH = "patient_studies.csv"
BIOMETRY_PATH = "fetal_biometry.csv"


def load_data(studies_path, biometry_path):
    studies = pd.read_csv(studies_path)
    biometry = pd.read_csv(biometry_path)
    return studies, biometry

def normalize_study_id(raw):
    """'stu00415 ' / 'STU-00415 ' / 'STU00415' -> 'STU-00415'"""
    if pd.isna(raw):
        return np.nan
    s = str(raw).strip().upper().replace(" ", "")
    m = re.match(r"STU-?(\d+)$", s)
    return f"STU-{int(m.group(1)):05d}" if m else np.nan

RISK_MAP = {"y": True, "yes": True, "1": True, "high": True,
            "n": False, "no": False, "0": False, "low": False, "normal": False}

def normalize_risk_flag(raw):
    if pd.isna(raw):
        return np.nan
    return RISK_MAP.get(str(raw).strip().lower(), np.nan)  # unknown label -> NaN, not a guess

def normalize_outcome(raw):
    if pd.isna(raw):
        return np.nan
    key = re.sub(r"[^a-z]", "", str(raw).lower())   # "Live Birth " / "live_birth" -> "livebirth"
    return {"livebirth": "Live birth", "stillbirth": "Stillbirth"}.get(key, str(raw).strip())


def parse_notes(notes_raw):
    """Returns (dict, status): status is one of
    'empty', 'free_text', 'ok', 'repaired', 'unparseable'."""
    if pd.isna(notes_raw):
        return {}, "empty"
    text = str(notes_raw).strip()
    if not text.startswith("{"):
        return {}, "free_text"
    try:
        return json.loads(text), "ok"
    except json.JSONDecodeError:
        pass
    repaired = re.sub(r",\s*}", "}", text)
    if not repaired.endswith("}"):
        repaired += "}"
    try:
        return json.loads(repaired), "repaired"
    except json.JSONDecodeError:
        return {}, "unparseable"


# Plausible range for GA at an ultrasound scan, in weeks
GA_MIN_WEEKS, GA_MAX_WEEKS = 4, 45
# Plain numbers above this are assumed to be days (no pregnancy reaches 45+ weeks)
GA_DAYS_CUTOFF = 45


def normalize_gestational_age(ga_raw):
    """
    Convert the many gestational-age formats we receive into decimal weeks:
        "24w3d"    -> 24.43
        "24.4"     -> 24.4
        "26 weeks" -> 26.0
        "167"      -> 23.86  (bare numbers > 45 are treated as days)
    Values outside a plausible range return NaN.
    """
    if pd.isna(ga_raw):
        return np.nan

    ga_str = str(ga_raw).strip().lower()
    weeks = np.nan

    match = re.match(r"(\d+)w(\d+)d", ga_str)
    if match:
        w, d = int(match.group(1)), int(match.group(2))
        weeks = w + d / 7          # was d // 7, which always gave 0
    else:
        match = re.match(r"(\d+)\s*weeks?", ga_str)
        if match:
            weeks = float(match.group(1))
        else:
            try:
                value = float(ga_str)
                weeks = value / 7 if value > GA_DAYS_CUTOFF else value
            except ValueError:
                return np.nan

    if not (GA_MIN_WEEKS <= weeks <= GA_MAX_WEEKS):
        return np.nan              # e.g. -4: impossible, don't guess
    return round(weeks, 2)


def normalize_device_manufacturer(name_raw):
    """Collapse manufacturer name variants down to a canonical label."""
    if pd.isna(name_raw):
        return "Unknown"
    name = re.sub(r"[^a-z ]", "", str(name_raw).lower()).strip()  # "G.E. Healthcare" -> "ge healthcare"
    first_word = name.split()[0] if name else ""
    mapping = {
        "ge": "GE Healthcare",
        "philips": "Philips",
        "samsung": "Samsung",
        "canon": "Canon Medical",
    }
    return mapping.get(first_word, str(name_raw).strip().title())


def clean_studies(studies):
    studies = studies.copy()
    studies["study_id"] = studies["study_id"].apply(normalize_study_id)

    # drop exact duplicates BEFORE adding the dict column (dicts can't be compared)
    n_before = len(studies)
    studies = studies.drop_duplicates()
    print(f"Dropped {n_before - len(studies)} exact duplicate study rows")

    studies["gestational_age_weeks"] = studies["gestational_age_at_scan"].apply(
        normalize_gestational_age
    )
    parsed = studies["notes"].apply(parse_notes)
    studies["delivery_context"] = parsed.str[0]
    studies["notes_parse_status"] = parsed.str[1]
    print("Notes parse status:", studies["notes_parse_status"].value_counts().to_dict())

    # Dates: 4 formats in the file. Source uses month-first (e.g. 11/27/2025).
    studies["scan_date_parsed"] = pd.to_datetime(
        studies["scan_date"], format="mixed", utc=True, errors="coerce"
    ).dt.tz_localize(None).dt.normalize()
    studies["scan_date_display"] = studies["scan_date_parsed"].dt.strftime("%d/%m/%Y")
    print("Unparsed scan dates:", studies["scan_date_parsed"].isna().sum())

    # Birth weight: values under 10 are clearly kg, convert to grams
    bw = pd.to_numeric(studies["birth_weight_g"], errors="coerce")
    n_kg = (bw < 10).sum()
    studies["birth_weight_g"] = np.where(bw < 10, bw * 1000, bw)
    print(f"Converted {n_kg} birth weights from kg to g")

    # Risk flag and outcome: one consistent label each
    studies["is_high_risk"] = studies["risk_flag"].apply(normalize_risk_flag)
    studies["outcome_clean"] = studies["outcome"].apply(normalize_outcome)
    print("Risk flag:", studies["is_high_risk"].value_counts(dropna=False).to_dict())
    print("Outcome:", studies["outcome_clean"].value_counts(dropna=False).to_dict())

    # Maternal age: outside 12 to 60 is a data-entry error, so set NaN
    age = pd.to_numeric(studies["maternal_age"], errors="coerce")
    bad_age = ~age.between(12, 60) & age.notna()
    print(f"Set {bad_age.sum()} impossible maternal ages to NaN")
    studies["maternal_age"] = age.where(~bad_age)
    return studies


def clean_biometry(biometry):
    biometry = biometry.copy()
    biometry["study_id"] = biometry["study_id"].apply(normalize_study_id)
    biometry["device_manufacturer_clean"] = biometry["device_manufacturer"].apply(
        normalize_device_manufacturer
    )
    print(biometry["device_manufacturer_clean"].value_counts())
    return biometry


def merge_datasets(studies, biometry):
    """Join clinical metadata with the corresponding imaging measurements."""
    merged = studies.merge(biometry, on="study_id", how="left")
    return merged


def flag_high_risk(merged, clinic_thresholds):
    """
    Flag a study as high risk if its gestational age falls below the
    clinic-specific threshold for early anomaly review.

    Vectorized: one merge plus a column comparison, instead of a
    row-by-row loop. Scales to the ~500K-study archive.
    """
    merged = merged.merge(clinic_thresholds, on="clinic_id", how="left")
    merged["early_review_flag"] = (
        merged["gestational_age_weeks"] < merged["min_ga_weeks"]
    ).fillna(False)
    return merged.drop(columns="min_ga_weeks")

def summarize_by_clinic(merged):
    merged = merged.drop_duplicates("study_id")   # one row per study, so multi-image studies aren't counted multiple times
    summary = (
        merged.groupby("clinic_id")
        .agg(
            n_studies=("study_id", "nunique"),
            avg_gestational_age=("gestational_age_weeks", "mean"),
            avg_bpd_mm=("bpd_mm", "mean"),
            pct_flagged=("early_review_flag", "mean"),
        )
        .reset_index()
    )
    return summary


def plot_clinic_summary(summary, out_path="clinic_summary.png"):
    fig, ax = plt.subplots(figsize=(8, 5))
    ax.bar(summary["clinic_id"], summary["avg_gestational_age"])
    ax.set_ylabel("Avg. gestational age at scan (weeks)")
    ax.set_title("Average Gestational Age at Scan by Clinic")
    fig.tight_layout()
    fig.savefig(out_path)
    plt.close(fig)

# --- Added metric: fetal biometry z-scores --------------------------------
# Reference: INTERGROWTH-21st fetal growth standards
# Papageorghiou et al., "International standards for fetal growth based on
# serial ultrasound measurements", The Lancet 2014; 384: 869-79, Table 2.
# GA in exact weeks; the standards are valid from 14 to 40 weeks.
IG21_GA_RANGE = (14, 40)
BIOMETRY = ["bpd_mm", "hc_mm", "ac_mm", "fl_mm"]
# AC is excluded from flagging: its values are ~1/3 of the standard at every GA
# (see check_ac_units). Scored until the data source confirms the unit.
SCORED_Z = ["bpd_z", "hc_z", "fl_z"]
Z_GROWTH_CONCERN = 2   # |z| > 2: outside ~3rd-97th centile, worth a clinical look
Z_LIKELY_ERROR = 4     # |z| > 4: more likely a data-entry error than a real baby


def ig21_reference(measure, ga):
    """Expected (mean_mm, sd_mm) for a biometry measure at gestational age ga (weeks)."""
    ln = np.log(ga)
    if measure == "hc_mm":
        mean = -28.2849 + 1.69267 * ga**2 - 0.397485 * ga**2 * ln
        sd = 1.98735 + 0.0136772 * ga**3 - 0.00726264 * ga**3 * ln + 0.000976253 * ga**3 * ln**2
    elif measure == "bpd_mm":
        mean = 5.60878 + 0.158369 * ga**2 - 0.00256379 * ga**3
        sd = np.exp(0.101242 + 0.00150557 * ga**3 - 0.000771535 * ga**3 * ln
                    + 0.0000999638 * ga**3 * ln**2)
    elif measure == "ac_mm":
        mean = -81.3243 + 11.6772 * ga - 0.000561865 * ga**3
        sd = -4.36302 + 0.121445 * ga**2 - 0.0130256 * ga**3 + 0.00282143 * ga**3 * ln
    elif measure == "fl_mm":
        mean = -39.9616 + 4.32298 * ga - 0.0380156 * ga**2
        sd = np.exp(0.605843 - 42.0014 * ga**-2 + 0.00000917972 * ga**3)
    else:
        raise ValueError(f"Unknown measure: {measure}")
    return mean, sd


def _scorable_ga(merged):
    lo, hi = IG21_GA_RANGE
    return merged["gestational_age_weeks"].where(merged["gestational_age_weeks"].between(lo, hi))


def add_biometry_zscores(merged):
    """
    z = (measured - expected mean at this GA) / expected SD at this GA.
    z = 0 is exactly typical. GA outside 14-40 weeks or a missing value gives NaN.
    """
    merged = merged.copy()
    ga = _scorable_ga(merged)
    for m in BIOMETRY:
        mean, sd = ig21_reference(m, ga)
        merged[m.replace("_mm", "_z")] = ((pd.to_numeric(merged[m], errors="coerce") - mean) / sd).round(2)
    merged["max_abs_z"] = merged[SCORED_Z].abs().max(axis=1)
    return merged


def check_ac_units(merged):
    """
    Evidence check only, no data is changed. If ac_mm were a diameter,
    then ac_mm * pi would be the circumference. Compare both against the standard.
    """
    ga = _scorable_ga(merged)
    mean, sd = ig21_reference("ac_mm", ga)
    ac = pd.to_numeric(merged["ac_mm"], errors="coerce")
    as_recorded = ((ac - mean) / sd).mean()
    if_diameter = ((ac * np.pi - mean) / sd).mean()
    print("\nAC unit check (mean z vs INTERGROWTH-21st):")
    print(f"  ac_mm as recorded:         {as_recorded:6.2f}")
    print(f"  ac_mm x pi (if diameter):  {if_diameter:6.2f}")
    print("  AC excluded from flags until the unit is confirmed with the data source.")


def biometry_zscores_by_clinic(merged):
    """
    Per clinic, one count per study (a study counts if any of its measurement rows does):
      - % of studies with BPD/HC/FL between 2 and 4 SD from typical (possible growth concern)
      - % beyond 4 SD (probable data-entry error, to review)
      - mean z for each measure (a clinic far from 0 may measure differently)
    """
    per_study = (
        merged.dropna(subset=["max_abs_z"])
        .groupby(["clinic_id", "study_id"])["max_abs_z"].max()
        .reset_index()
    )
    per_study["growth_concern"] = per_study["max_abs_z"].between(
        Z_GROWTH_CONCERN, Z_LIKELY_ERROR, inclusive="right")
    per_study["likely_error"] = per_study["max_abs_z"] > Z_LIKELY_ERROR

    table = per_study.groupby("clinic_id").agg(
        n_studies_scored=("study_id", "nunique"),
        pct_2_to_4sd=("growth_concern", "mean"),
        pct_beyond_4sd=("likely_error", "mean"),
    )
    pct = ["pct_2_to_4sd", "pct_beyond_4sd"]
    table[pct] = (table[pct] * 100).round(1)
    mean_z = merged.groupby("clinic_id")[SCORED_Z].mean().round(2).add_prefix("mean_")
    return table.join(mean_z).reset_index()


def plot_biometry_zscores(merged, out_path="biometry_zscores.png"):
    """BPD, HC and FL z-scores against gestational age, with +/-2 and +/-4 bands."""
    labels = {"bpd_z": "BPD", "hc_z": "HC", "fl_z": "FL"}
    fig, axes = plt.subplots(1, 3, figsize=(14, 4.5), sharey=True)
    for ax, z in zip(axes, SCORED_Z):
        d = merged.dropna(subset=[z])
        ax.axhspan(-Z_GROWTH_CONCERN, Z_GROWTH_CONCERN, color="#2ca25f", alpha=0.12)
        for y in (-Z_LIKELY_ERROR, Z_LIKELY_ERROR):
            ax.axhline(y, color="#d7301f", linestyle="--", linewidth=1)
        ax.axhline(0, color="grey", linewidth=0.8)
        ax.scatter(d["gestational_age_weeks"], d[z], s=12, alpha=0.7, color="#3182bd")
        ax.set_title(labels[z])
        ax.set_xlabel("Gestational age (weeks)")
    axes[0].set_ylabel("z-score vs INTERGROWTH-21st")
    fig.suptitle("Fetal measurements vs international standard  "
                 "(green: within ±2 SD, red dashed: ±4 SD)")
    fig.tight_layout()
    fig.savefig(out_path, dpi=150)
    plt.close(fig)


def main():
    studies, biometry = load_data(STUDIES_PATH, BIOMETRY_PATH)
    print(f"Loaded {len(studies)} study records and {len(biometry)} biometry records.")

    studies = clean_studies(studies)
    biometry = clean_biometry(biometry)

    merged = merge_datasets(studies, biometry)
    print(f"Merged dataset has {len(merged)} rows.")

    no_biometry = merged.loc[merged["device_manufacturer_clean"].isna(), "study_id"].nunique()
    print(f"Studies with no biometry: {no_biometry}")

    clinic_thresholds = pd.DataFrame(
        {
            "clinic_id": ["CLN-01", "CLN-02", "CLN-03", "CLN-04", "CLN-05", "CLN-06", "CLN-07"],
            "min_ga_weeks": [18, 20, 18, 22, 20, 18, 20],
        }
    )
    merged = flag_high_risk(merged, clinic_thresholds)
    merged = add_biometry_zscores(merged)

    summary = summarize_by_clinic(merged)
    print("\nClinic summary:")
    print(summary.to_string(index=False))

    merged.to_csv("analysis_ready.csv", index=False)
    plot_clinic_summary(summary)
    print("\nWrote analysis_ready.csv and clinic_summary.png")

    print("\nBiometry z-scores, all measurement rows (typical babies: mean ~0, std ~1):")
    print(merged[["bpd_z", "hc_z", "ac_z", "fl_z"]].describe().round(2))
    check_ac_units(merged)

    zsum = biometry_zscores_by_clinic(merged)
    print("\nBiometry z-scores by clinic (BPD, HC, FL):")
    print(zsum.to_string(index=False))
    zsum.to_csv("biometry_zscores_by_clinic.csv", index=False)
    plot_biometry_zscores(merged)
    print("\nWrote biometry_zscores_by_clinic.csv and biometry_zscores.png")


if __name__ == "__main__":
    main()