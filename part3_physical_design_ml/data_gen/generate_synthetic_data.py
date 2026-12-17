"""
generate_synthetic_data.py
Creates SYNTHETIC test data with the same columns as our Part II sources,
so the physical design can be load-tested and the ML pipeline can run
end-to-end. Replace data/medical_insurance_cost.csv and data/clinical_notes/
with the real Kaggle / MTSamples files to retrain on real data.

Outputs (in ./data):
  medical_insurance_cost.csv   7,500 rows  (Health_Risk_Profile columns)
  clinical_notes/*.txt         600 notes   (MTSamples-style SOAP notes)
  load/*.csv                   bulk-load files for PostgreSQL perf testing
"""
import csv, hashlib, os, random, sys
from datetime import date, timedelta
import numpy as np
import pandas as pd

SEED = 42
rng = np.random.default_rng(SEED)
random.seed(SEED)
OUT = sys.argv[1] if len(sys.argv) > 1 else "data"
os.makedirs(f"{OUT}/load", exist_ok=True)
os.makedirs(f"{OUT}/clinical_notes", exist_ok=True)

# Five sample states (Part II scoped BRFSS/PLACES to 5 states)
STATES = {"02": ("AK", "Alaska", 30), "06": ("CA", "California", 58), "36": ("NY", "New York", 62),
          "39": ("OH", "Ohio", 88), "48": ("TX", "Texas", 120)}  # FIPS -> abbr, name, #counties used
STATE_RISK = {"AK": 0.0, "CA": -0.15, "NY": -0.05, "OH": 0.15, "TX": 0.20}

# ---------------------------------------------------------------- geography
geo_rows, counties = [], []
for sfips, (abbr, name, n) in STATES.items():
    geo_rows.append([sfips, "STATE", "", abbr, name, 0, 0, "", ""])
    for k in range(1, n + 1):
        cf = f"{sfips}{2*k-1:03d}"
        pop = int(rng.lognormal(10.5, 1.2))
        geo_rows.append([cf, "COUNTY", sfips, abbr, f"{name} County {k}", pop, int(pop * 0.77),
                         round(float(rng.uniform(25, 65)), 6), round(float(rng.uniform(-160, -70)), 6)])
        counties.append((cf, abbr, float(rng.normal(0, 0.25))))   # county-level latent risk
county_risk = {c: r for c, _, r in counties}
county_state = {c: s for c, s, _ in counties}

# ------------------------------------------------------- medical insurance cost
N = 7500
age = rng.integers(18, 80, N)
sex = rng.choice(["M", "F"], N)
cidx = rng.integers(0, len(counties), N)
geo = np.array([counties[i][0] for i in cidx])
state = np.array([counties[i][1] for i in cidx])
latent = np.array([counties[i][2] for i in cidx]) + np.array([STATE_RISK[s] for s in state])
income = np.round(rng.lognormal(10.9, 0.55, N), -2)
smoker = rng.choice(["NEVER", "FORMER", "CURRENT"], N, p=[0.62, 0.22, 0.16])
exercise = rng.choice(["NONE", "LOW", "MODERATE", "HIGH"], N, p=[0.22, 0.33, 0.30, 0.15])
ex_num = pd.Series(exercise).map({"NONE": 0, "LOW": 1, "MODERATE": 2, "HIGH": 3}).values
bmi = np.clip(rng.normal(27.5 + 0.9 * (1.5 - ex_num) + 0.03 * (age - 45) + 2 * latent, 5.2), 15, 60).round(1)
alcohol = np.clip(rng.gamma(1.4, 3.0, N), 0, 40).round(1)
sleep = np.clip(rng.normal(7.0, 1.1, N), 3, 11).round(1)
stress = np.clip(np.round(rng.normal(5, 2, N)), 1, 10).astype(int)
sbp = np.clip(rng.normal(112 + 0.45 * age + 0.6 * (bmi - 25) + 4 * (smoker == "CURRENT"), 13), 85, 210).round().astype(int)
dbp = np.clip(sbp * 0.62 + rng.normal(5, 7, N), 50, 130).round().astype(int)
chol = np.clip(rng.normal(165 + 0.6 * age + 1.2 * (bmi - 25), 32), 110, 360).round().astype(int)
sm_num = pd.Series(smoker).map({"NEVER": 0, "FORMER": 0.5, "CURRENT": 1}).values

def logistic(z): return 1 / (1 + np.exp(-z))
p_diab = logistic(-5.5 + 0.045 * age + 0.13 * (bmi - 25) + 0.25 * (2 - ex_num) * 0.5 + 0.6 * latent + 0.005 * (chol - 190))
diab = rng.random(N) < p_diab
p_chd = logistic(-7.85 + 0.07 * age + 0.9 * sm_num + 0.02 * (sbp - 120) + 0.008 * (chol - 190) + 0.6 * diab + 0.4 * latent)
chd = rng.random(N) < p_chd
heart = (rng.random(N) < logistic(-0.2 + 0.8 * sm_num)) & chd
other_chronic = rng.poisson(np.clip(0.15 + 0.012 * (age - 18) + 0.03 * (bmi - 25) + 0.15 * stress / 5, 0.01, None))
chronic = (diab.astype(int) + chd.astype(int) + other_chronic).clip(0, 8)
visits = rng.poisson(1.5 + 1.2 * chronic + 0.02 * age)
hosp = rng.poisson(0.05 + 0.25 * chronic + 0.4 * heart)
occupation = rng.choice(["Office", "Healthcare", "Construction", "Retail", "Education", "Transport", "Retired", "Unemployed"], N,
                        p=[0.25, 0.10, 0.10, 0.13, 0.10, 0.08, 0.16, 0.08])
marital = rng.choice(["SINGLE", "MARRIED", "DIVORCED", "WIDOWED"], N, p=[0.32, 0.48, 0.13, 0.07])
deps = np.where(marital == "MARRIED", rng.poisson(1.4, N), rng.poisson(0.4, N)).clip(0, 6)
log_cost = (7.2 + 0.018 * age + 0.75 * sm_num + 0.022 * (bmi - 25) + 0.32 * chronic + 0.10 * visits
            + 0.55 * hosp + 0.35 * heart + 0.15 * latent + 0.04 * deps - 0.05 * ex_num + rng.normal(0, 0.38, N))
cost = np.round(np.clip(np.exp(log_cost), 150, 300000), 2)   # cap extreme tail
start = date(2023, 1, 1)
adate = [start + timedelta(days=int(d)) for d in rng.integers(0, 365 * 3 + 300, N)]

med = pd.DataFrame({
    "customer_id": [f"C{100000 + i}" for i in range(N)], "assessment_date": adate, "age": age, "sex": sex,
    "state": state, "county_fips": geo, "bmi": bmi, "smoker_status": smoker, "exercise_level": exercise,
    "alcohol_drinks_per_week": alcohol, "sleep_hours_per_day": sleep, "stress_level": stress,
    "systolic_bp": sbp, "diastolic_bp": dbp, "cholesterol_mg_dl": chol, "diabetes": diab.astype(int),
    "heart_attack": heart.astype(int), "coronary_heart_disease": chd.astype(int), "chronic_disease_count": chronic,
    "doctor_visits_per_year": visits, "hospitalizations_last_year": hosp, "annual_income_usd": income,
    "occupation": occupation, "marital_status": marital, "dependent_count": deps, "annual_medical_cost_usd": cost})
# realistic dirt for the cleaning step: a few duplicates, missing values, numbers-as-text
dirty = med.copy()
dirty.loc[rng.choice(N, 60, replace=False), "bmi"] = np.nan
dirty.loc[rng.choice(N, 40, replace=False), "sleep_hours_per_day"] = np.nan
dirty = pd.concat([dirty, dirty.sample(25, random_state=1)], ignore_index=True)
dirty.to_csv(f"{OUT}/medical_insurance_cost.csv", index=False)
print("medical_insurance_cost.csv", len(dirty))

# ----------------------------------------------------------- clinical notes
SPECIALTIES = ["Cardiovascular / Pulmonary", "Endocrinology", "General Medicine", "Orthopedic", "Gastroenterology",
               "Neurology", "Nephrology", "Psychiatry / Psychology"]
RISK_SENT = {
    "diabetes": ["Patient has a history of type 2 diabetes mellitus, currently on metformin.",
                 "Hemoglobin A1c elevated at 8.2%, poorly controlled diabetes."],
    "hypertension": ["History of essential hypertension, on lisinopril.", "Blood pressure elevated today, hypertension noted."],
    "family_history": ["Family history significant for diabetes in mother and myocardial infarction in father.",
                       "Strong family history of coronary artery disease."],
    "obesity": ["Morbid obesity noted, BMI above 40.", "Patient is obese and was counseled on weight loss."],
    "smoking": ["Smokes one pack per day for 20 years.", "Current tobacco use, smoking cessation discussed."],
    "sedentary": ["Sedentary lifestyle, minimal physical activity.", "Patient reports no regular exercise."],
    "cardiac": ["Prior myocardial infarction with stent placement.", "Chest pain on exertion, rule out coronary artery disease."],
    "ckd": ["Chronic kidney disease stage 3, creatinine elevated.", "Renal insufficiency noted on labs."],
}
NEUTRAL = ["Patient presents for routine follow-up.", "Vital signs stable.", "No acute distress.",
           "Lungs clear to auscultation bilaterally.", "Abdomen soft, nontender.", "Will follow up in three months.",
           "Range of motion within normal limits.", "Patient tolerated the procedure well.", "Neurologically intact.",
           "Plan discussed with the patient who agrees."]
note_rows = []
sample_idx = rng.choice(N, 600, replace=False)
for j, i in enumerate(sample_idx):
    r = med.iloc[i]
    terms = []
    if r.diabetes: terms.append("diabetes")
    if r.systolic_bp >= 140: terms.append("hypertension")
    if r.bmi >= 35: terms.append("obesity")
    if r.smoker_status == "CURRENT": terms.append("smoking")
    if r.exercise_level == "NONE": terms.append("sedentary")
    if r.coronary_heart_disease or r.heart_attack: terms.append("cardiac")
    if r.chronic_disease_count >= 3 and rng.random() < 0.4: terms.append("ckd")
    if rng.random() < 0.3: terms.append("family_history")
    spec = "Cardiovascular / Pulmonary" if "cardiac" in terms else ("Endocrinology" if "diabetes" in terms and rng.random() < .6
                                                                    else str(rng.choice(SPECIALTIES[2:])))
    body = random.sample(NEUTRAL, 4) + [random.choice(RISK_SENT[t]) for t in terms]
    random.shuffle(body)
    text = (f"CustomerID: {r.customer_id}\nSPECIALTY: {spec}\nSUBJECTIVE: " + " ".join(body[: len(body) // 2]) +
            f"\nOBJECTIVE: BP {r.systolic_bp}/{r.diastolic_bp}. BMI {r.bmi}.\nASSESSMENT/PLAN: " + " ".join(body[len(body) // 2:]) + "\n")
    fn = f"MTS-{j + 1:05d}.txt"
    with open(f"{OUT}/clinical_notes/{fn}", "w") as f: f.write(text)
    note_rows.append([r.customer_id, fn, spec, hashlib.sha256(text.encode()).hexdigest(), len(text.encode()), r.assessment_date])
pd.DataFrame(note_rows, columns=["customer_id", "file", "specialty", "sha256", "bytes", "doc_date"]).to_csv(
    f"{OUT}/clinical_notes_index.csv", index=False)
print("clinical notes", len(note_rows))

# ------------------------------------------------- bulk-load files (scale test)
L = f"{OUT}/load"
def w(name, rows):
    with open(f"{L}/{name}.csv", "w", newline="") as f: csv.writer(f).writerows(rows)

NCUST, NACC, NBILL, NCON = 50000, 2000, 4000, 60000
w("health_geography", geo_rows)
MEASURES = [("DIABETES", "Diagnosed diabetes among adults", "Diabetes", "Health Outcomes"),
            ("CHD", "Coronary heart disease among adults", "Coronary Heart Disease", "Health Outcomes"),
            ("OBESITY", "Obesity among adults", "Obesity", "Health Outcomes"),
            ("CSMOKING", "Current cigarette smoking among adults", "Current Smoking", "Health Risk Behaviors"),
            ("LPA", "No leisure-time physical activity among adults", "Physical Inactivity", "Health Risk Behaviors"),
            ("BPHIGH", "High blood pressure among adults", "High Blood Pressure", "Health Outcomes"),
            ("HIGHCHOL", "High cholesterol among adults", "High Cholesterol", "Health Outcomes"),
            ("KIDNEY", "Chronic kidney disease among adults", "Chronic Kidney Disease", "Health Outcomes"),
            ("DEPRESSION", "Depression among adults", "Depression", "Health Outcomes"),
            ("CHECKUP", "Visits to doctor for routine checkup", "Annual Checkup", "Prevention")]
w("health_measure", [[m, n, s, c, "%"] for m, n, s, c in MEASURES])
BASE = {"DIABETES": 11, "CHD": 6.5, "OBESITY": 34, "CSMOKING": 14, "LPA": 25, "BPHIGH": 33, "HIGHCHOL": 35,
        "KIDNEY": 3.2, "DEPRESSION": 21, "CHECKUP": 75}
rhb = []
for cf, _, lr in counties:
    for m, *_ in MEASURES:
        for y in (2022, 2023, 2024, 2025):
            v = max(0.5, BASE[m] * (1 + 0.6 * lr + rng.normal(0, 0.06)) + 0.15 * (y - 2022))
            for t, adj in (("CRUDE", 0), ("AGE_ADJUSTED", -0.4)):
                vv = round(min(99, v + adj), 2)
                rhb.append([cf, m, y, t, vv, round(vv * .9, 2), round(vv * 1.1, 2), "PLACES"])
w("regional_health_benchmark", rhb)

LN = ["Smith", "Johnson", "Williams", "Brown", "Jones", "Garcia", "Miller", "Davis", "Rodriguez", "Martinez", "Hernandez",
      "Lopez", "Gonzalez", "Wilson", "Anderson", "Thomas", "Taylor", "Moore", "Jackson", "Martin", "Lee", "Perez", "Thompson",
      "White", "Harris", "Sanchez", "Clark", "Ramirez", "Lewis", "Robinson", "Walker", "Young", "Allen", "King", "Wright"]
FN = ["James", "Mary", "Robert", "Patricia", "John", "Jennifer", "Michael", "Linda", "David", "Elizabeth", "William", "Barbara",
      "Richard", "Susan", "Joseph", "Jessica", "Thomas", "Sarah", "Charles", "Karen", "Daniel", "Nancy", "Matthew", "Lisa"]
cust, akeys = [], set()
for i in range(1, NCUST + 1):
    dob = date(1945, 1, 1) + timedelta(days=int(rng.integers(0, 365 * 60)))
    ln_, fn_ = random.choice(LN), random.choice(FN)
    while (ln_, fn_, i % 26, dob) in akeys:      # respect the Customer alternate key
        dob += timedelta(days=1)
    akeys.add((ln_, fn_, i % 26, dob))
    cust.append(["PERSON", ln_, fn_, chr(65 + i % 26), "", dob, "", "", random.choice("MF"),
                 f"XXX-XX-{i % 10000:04d}", "SSN", f"C{100000 + i - 1}" if i <= N else f"L{i}", "EN", date(2015, 1, 1), ""])
w("customer", cust)
addr = [[i, date(2024, 1, 1), f"{i} Main St", "", "City", county_state[counties[i % len(counties)][0]], f"{i % 99999:05d}", ""]
        for i in range(1, NCUST + 1)]
w("customer_address", addr)
acc = [["COL" if i % 3 else "NY", f"Employer {i}", "", f"{i} Market St", "", "Town", random.choice(list(STATE_RISK)),
        f"{10000 + i}", "", int(rng.integers(5, 5000)), "ACTV", date(2020, 1, 1), f"G{i}", "", date(2010, 1, 1), "Mixed",
        False, False, "H"] for i in range(1, NACC + 1)]
w("account", acc)
bill = [[f"Billing {i}", "", f"{i} Pay St", "", "Town", random.choice(list(STATE_RISK)), f"{20000 + i}", f"G{i}", "", True,
         "ACTV", date(2020, 1, 1), "555-0100", date(2020, 1, 1)] for i in range(1, NBILL + 1)]
w("billing_account", bill)

PLANS = [("AH", "Accident", "ACC-Basic", ["ACC-Core", "ACC-Wellness"]),
         ("AH", "Accident", "ACC-Plus", ["ACC-Core", "ACC-Wellness", "ACC-Hospital"]),
         ("AH", "CriticalIllness", "CI-10K", ["CI-Core", "CI-Cancer"]),
         ("AH", "CriticalIllness", "CI-25K", ["CI-Core", "CI-Cancer", "CI-Heart"]),
         ("AH", "Hospital", "HI-Daily", ["HI-Core", "HI-ICU"]),
         ("LIFE", "Term", "Term-20", ["TERM-Core", "TERM-Waiver"]),
         ("LIFE", "Whole", "Whole-Basic", ["WL-Core", "WL-Child"])]
contracts, cpir, cben, cprem, bfbp, contract_ids = [], [], [], [], [], []
for k in range(1, NCON + 1):
    lob, ser, plan, riders = PLANS[k % len(PLANS)]
    cn = f"P{k:08d}"
    inforce = rng.random() < 0.3      # 70% history, 30% in force
    status = "ACTV" if inforce else random.choice(["LAPS", "TERM"])
    accid = int(rng.integers(1, NACC + 1)) if rng.random() < 0.7 else ""
    modal = round(float(rng.uniform(8, 120)), 2)
    contracts.append([lob, ser, plan, cn, accid, "COL", status, date(2024, 1, 1), "IND", "PAYRL", "", inforce, "", 0, "EN", modal, "", ""])
    cid = int(rng.integers(1, NCUST + 1))
    contract_ids.append((lob, ser, plan, cn, cid))
    cpir.append([lob, ser, plan, cn, cid, "OWNER"]); cpir.append([lob, ser, plan, cn, cid, "INSURED"])
    for rd in riders[: 1 + k % 2]:
        cben.append([lob, ser, plan, cn, rd, 1, date(2024, 1, 1), ""])
        cprem.append([lob, ser, plan, cn, rd, "BASE", round(modal * 12 / (1 + k % 2), 2), date(2024, 1, 1), date(2023, 12, 15)])
        bfbp.append([lob, ser, plan, cn, rd, cid])
w("contract", contracts); w("cpir", cpir); w("contract_benefit", cben); w("contract_premium", cprem); w("bfbp", bfbp)

inv, invd = [], []
by_bill = {}
for t in contract_ids:
    by_bill.setdefault(int(rng.integers(1, NBILL + 1)), []).append(t)
for b, cons in by_bill.items():
    for mth in range(24):
        due = date(2024 + mth // 12, mth % 12 + 1, 1)
        num = f"{b}-{mth:03d}"
        paid = "" if (mth >= 22 and rng.random() < .3) else due + timedelta(days=int(rng.integers(0, 20)))
        inv.append([b, num, "", paid, due, due - timedelta(days=15)])
        for ln, (lob, ser, plan, cn, cid) in enumerate(cons, 1):
            invd.append([b, num, ln, lob, ser, plan, cn, "", False, False, round(float(rng.uniform(8, 120)), 2)])
inv.sort(key=lambda r: r[5]); w("invoice", inv); w("invoice_detail", invd)

# Health_Risk_Profile: the 7,500 real-shaped rows + 2 older assessments for all 50k customers
hrp = []
for i, r in med.iterrows():
    hrp.append([i + 1, r.assessment_date, r.county_fips, "MED_COST", r.bmi, r.smoker_status, r.exercise_level,
                r.alcohol_drinks_per_week, r.sleep_hours_per_day, r.stress_level, r.systolic_bp, r.diastolic_bp,
                r.cholesterol_mg_dl, bool(r.diabetes), bool(r.heart_attack), bool(r.coronary_heart_disease),
                r.chronic_disease_count, r.doctor_visits_per_year, r.hospitalizations_last_year, r.annual_medical_cost_usd,
                r.annual_income_usd, r.occupation, r.marital_status, r.dependent_count])
for c in range(1, NCUST + 1):
    for y in ((2021, 2022) if c <= N else (2023, 2024)):   # history rows are older than the scored assessment
        hrp.append([c, date(y, int(rng.integers(1, 13)), int(rng.integers(1, 28))), counties[c % len(counties)][0], "BRFSS",
                    round(float(np.clip(rng.normal(28, 5), 15, 60)), 1), random.choice(["NEVER", "FORMER", "CURRENT"]),
                    random.choice(["NONE", "LOW", "MODERATE", "HIGH"]), 3, 7, 5, int(rng.integers(100, 160)),
                    int(rng.integers(60, 100)), int(rng.integers(150, 260)), False, False, False, int(rng.poisson(0.8)),
                    2, 0, round(float(rng.lognormal(8.5, 0.8)), 2), 50000, "Office", "MARRIED", 1])
seen = set(); hrp2 = []
for r in hrp:
    if (r[0], r[1]) not in seen: seen.add((r[0], r[1])); hrp2.append(r)
w("health_risk_profile", hrp2)

umd = [[int(med.index[med.customer_id == cid][0]) + 1, f"abfss://datalake@insdl.dfs.core.windows.net/silver/clinical-notes/{fn}",
        "txt", b, h, sp, f"{sp} note", f"Clinical note {fn}", d, "MTSAMPLES", "PHI", "LOADED"]
       for cid, fn, sp, h, b, d in note_rows]
w("umd", umd)

quotes = []
for q in range(40000):
    lob, ser, plan, _ = PLANS[q % len(PLANS)]
    qd = date(2026, 1, 1) + timedelta(days=int(rng.integers(0, 335)))
    st = random.choices(["PRICED", "REFERRED", "DECLINED", "EXPIRED", "ACCEPTED"], [20, 8, 5, 50, 17])[0]
    quotes.append([qd, int(rng.integers(1, NCUST + 1)), "", "", lob, ser, plan, st, 300, 10, 330, 4000,
                   random.choice(["LOW", "MEDIUM", "HIGH"]), "v1", "AUTO_APPROVE", qd + timedelta(days=30)])
w("quote", quotes)
print("load files written:", {k: len(v) for k, v in dict(customer=cust, contract=contracts, invoice=inv, invoice_detail=invd,
      health_risk_profile=hrp2, regional_health_benchmark=rhb, quote=quotes).items()})
