"""
One feature definition for training AND serving.

Training reads the Silver copy of the insurance file (Kaggle column names);
the app scores an applicant from the ODS (Customer + latest Health_Risk_Profile).
Both paths go through `to_model_frame`, so a model never sees differently
encoded inputs in production than it saw in training (no training/serving skew).
"""
from __future__ import annotations

import numpy as np
import pandas as pd

# ---- model inputs (same lists as the Part III notebook)
CAT = ["gender", "region", "occupation", "insurance_plan", "marital_status"]
NUM_COST = ["age", "bmi", "children", "smoker", "exercise_num", "annual_income_usd", "chronic_diseases", "diabetes",
            "doctor_visits_per_year", "hospitalizations_last_year", "alcohol_consumption_per_week", "cholesterol",
            "sleep_hours", "stress_level", "systolic_bp", "diastolic_bp"]
# chronic-risk model: only what is known at quote time (no cost, visits, stays, chronic count, diabetes flag)
NUM_RISK = ["age", "bmi", "children", "smoker", "exercise_num", "annual_income_usd", "alcohol_consumption_per_week",
            "cholesterol", "sleep_hours", "stress_level", "systolic_bp", "diastolic_bp"]
CAT_RISK = ["gender", "region", "occupation", "marital_status"]
SEGMENT = ["age", "bmi", "smoker", "exercise_num", "systolic_bp", "cholesterol", "stress_level", "chronic_diseases",
           "annual_medical_cost_usd"]
ANOMALY = ["cost_ratio_log", "chronic_diseases", "hospitalizations_last_year", "doctor_visits_per_year"]

EXERCISE = {"Low": 0, "Moderate": 1, "High": 2}
REQUIRED_RAW = ["customer_id", "age", "gender", "bmi", "children", "smoker", "region", "occupation", "annual_income_usd",
                "exercise_level", "chronic_diseases", "doctor_visits_per_year", "hospitalizations_last_year",
                "alcohol_consumption_per_week", "insurance_plan", "annual_medical_cost_usd", "blood_pressure", "diabetes",
                "cholesterol", "sleep_hours", "stress_level", "marital_status"]
RANGES = {"age": (18, 100), "bmi": (10, 80), "systolic_bp": (60, 260), "diastolic_bp": (30, 160),
          "annual_medical_cost_usd": (0.01, 1e7), "cholesterol": (50, 500), "stress_level": (1, 10),
          "sleep_hours": (0, 24), "children": (0, 20), "chronic_diseases": (0, 20)}


def clean_insurance(raw: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Silver rules from Part II. Returns (clean rows, rejected rows with a reason)."""
    missing = [c for c in REQUIRED_RAW if c not in raw.columns]
    if missing:
        raise ValueError(f"insurance file is missing columns: {missing}")
    df = raw.copy()
    bp = df["blood_pressure"].astype(str).str.extract(r"(\d+)\s*/\s*(\d+)").astype(float)
    df["systolic_bp"], df["diastolic_bp"] = bp[0], bp[1]
    for c in ["smoker", "diabetes"]:
        df[c] = (df[c].astype(str).str.strip().str.lower() == "yes").astype(int)
    df["exercise_num"] = df["exercise_level"].map(EXERCISE)
    reason = pd.Series("", index=df.index)
    reason[df["customer_id"].isna()] = "missing customer_id"
    reason[df["exercise_num"].isna() & (reason == "")] = "unknown exercise_level"
    for c, (lo, hi) in RANGES.items():
        bad = ~pd.to_numeric(df[c], errors="coerce").between(lo, hi)
        reason[bad & (reason == "")] = f"{c} out of range"
    rejected = df[reason != ""].assign(reject_reason=reason[reason != ""])
    clean = df[reason == ""].drop_duplicates()
    clean = clean.drop_duplicates(subset="customer_id", keep="last")          # latest record per member wins
    clean["multimorbidity"] = (clean["chronic_diseases"] >= 2).astype(int)
    return clean.reset_index(drop=True), rejected


# SQL that pulls the latest assessment of every customer in ONE set-based query
# (DISTINCT ON uses the index ix_hrp_customer_latest; no per-customer round trips).
ODS_SQL = """
SELECT DISTINCT ON (h.customerid)
       c.customerid, c.customerlegacyid, c.gender, c.custdob, h.assessmentdate, h.bmi, h.smokerstatus,
       h.exerciselevel, h.alcoholdrinksperweek, h.sleephoursperday, h.stresslevel, h.systolicbp, h.diastolicbp,
       h.cholesterolmgdl, h.diabetesflag, h.chronicdiseasecount, h.doctorvisitsperyear, h.hospitalizationslastyear,
       h.annualmedicalcostusd, h.annualincomeusd, h.occupation, h.maritalstatus, h.dependentcount, h.region,
       h.coveragelevel
FROM health.health_risk_profile h JOIN edm.customer c USING (customerid)
ORDER BY h.customerid, h.assessmentdate DESC
"""


def ods_to_model_frame(db: pd.DataFrame) -> pd.DataFrame:
    """Map ODS columns (Customer + Health_Risk_Profile) to the model's input columns."""
    dob = pd.to_datetime(db["custdob"])
    ref = pd.to_datetime(db["assessmentdate"])
    age = (ref.dt.year - dob.dt.year - ((ref.dt.month * 100 + ref.dt.day) < (dob.dt.month * 100 + dob.dt.day)))
    num = lambda c, d: pd.to_numeric(db[c], errors="coerce").fillna(d).astype(float)
    return pd.DataFrame({
        "customer_pk": db["customerid"].values,
        "customer_id": db["customerlegacyid"].fillna("C" + db["customerid"].astype(str)).values,
        "age": age.values, "gender": db["gender"].map({"M": "Male", "F": "Female"}).fillna("Female").values,
        "bmi": num("bmi", 27).values, "children": num("dependentcount", 0).values,
        "smoker": (db["smokerstatus"] == "CURRENT").astype(int).values,
        "region": db["region"].fillna("Central").values, "occupation": db["occupation"].fillna("Office Worker").values,
        "annual_income_usd": num("annualincomeusd", 0).values,
        "exercise_num": db["exerciselevel"].map({"NONE": 0, "LOW": 0, "MODERATE": 1, "HIGH": 2}).fillna(0).values,
        "chronic_diseases": num("chronicdiseasecount", 0).values,
        "diabetes": db["diabetesflag"].fillna(False).astype(int).values,
        "doctor_visits_per_year": num("doctorvisitsperyear", 0).values,
        "hospitalizations_last_year": num("hospitalizationslastyear", 0).values,
        "alcohol_consumption_per_week": num("alcoholdrinksperweek", 0).values,
        "insurance_plan": db["coveragelevel"].fillna("Standard").values,
        "cholesterol": num("cholesterolmgdl", 200).values, "sleep_hours": num("sleephoursperday", 7).values,
        "stress_level": num("stresslevel", 5).values, "systolic_bp": num("systolicbp", 120).values,
        "diastolic_bp": num("diastolicbp", 80).values, "marital_status": db["maritalstatus"].fillna("Single").values,
        "annual_medical_cost_usd": pd.to_numeric(db["annualmedicalcostusd"], errors="coerce").values,
    })


def from_ods(customer, hrp) -> pd.DataFrame:
    """Same mapping for one applicant held as ORM objects (used by the quote service)."""
    row = {"customerid": customer.customer_id, "customerlegacyid": customer.legacy_id, "gender": customer.gender,
           "custdob": customer.dob, "assessmentdate": hrp.assessment_date, "bmi": hrp.bmi,
           "smokerstatus": hrp.smoker_status, "exerciselevel": hrp.exercise_level,
           "alcoholdrinksperweek": hrp.alcohol_per_week, "sleephoursperday": hrp.sleep_hours,
           "stresslevel": hrp.stress_level, "systolicbp": hrp.systolic_bp, "diastolicbp": hrp.diastolic_bp,
           "cholesterolmgdl": hrp.cholesterol, "diabetesflag": hrp.diabetes,
           "chronicdiseasecount": hrp.chronic_disease_count, "doctorvisitsperyear": hrp.doctor_visits,
           "hospitalizationslastyear": hrp.hospitalizations, "annualmedicalcostusd": hrp.annual_medical_cost,
           "annualincomeusd": hrp.annual_income, "occupation": hrp.occupation, "maritalstatus": hrp.marital_status,
           "dependentcount": hrp.dependents, "region": hrp.region, "coveragelevel": hrp.coverage_level}
    return ods_to_model_frame(pd.DataFrame([row]))


def stable_split(ids: pd.Series, test_share: float = 0.2) -> pd.Series:
    """Deterministic train/test assignment by hashing the business key.

    A member stays in the same split in every re-training run, so champion and
    challenger are always compared on the same held-out members."""
    h = pd.util.hash_pandas_object(ids.astype(str), index=False).astype("uint64")
    return (h % 1000) < int(test_share * 1000)
