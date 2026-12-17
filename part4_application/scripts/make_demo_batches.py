"""
Splits the real Part II files into an INITIAL load and a later UPDATE batch, so the
demo can show the pipeline re-training when new unstructured data arrives.

  lake/landing/insurance_cost/members_2026_initial.csv   rows 1-6,000
  lake/landing/clinical_notes/mtsamples_initial.csv      notes 1-4,000
  demo_batches/members_2026_q4_update.csv                rows 6,001-7,500 (+ 300 updated existing members)
  demo_batches/mtsamples_new_notes.csv                   notes 4,001-4,999

MTSamples notes are anonymous; for the demo each note gets a `customer_ref`
pointing to a random member (seeded), so underwriters can see notes per customer.
"""
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
APP = Path(__file__).resolve().parents[1]
rng = np.random.default_rng(42)
ins = pd.read_csv(ROOT / "data" / "medical_insurance_cost.csv")
notes = pd.read_csv(ROOT / "data" / "mtsamples.csv")
land = APP / "lake" / "landing"
demo = APP / "demo_batches"
for d in (land / "insurance_cost", land / "clinical_notes", demo):
    d.mkdir(parents=True, exist_ok=True)

init, later = ins.iloc[:6000], ins.iloc[6000:].copy()
# 300 existing members come back with a new assessment (older, a few more doctor visits)
upd = init.sample(300, random_state=1).copy()
upd["age"] = (upd["age"] + 1).clip(upper=65)
upd["doctor_visits_per_year"] = upd["doctor_visits_per_year"] + rng.integers(0, 3, len(upd))
later = pd.concat([later, upd])
init.to_csv(land / "insurance_cost" / "members_2026_initial.csv", index=False)
later.to_csv(demo / "members_2026_q4_update.csv", index=False)

n_init = notes.iloc[:4000].copy(); n_new = notes.iloc[4000:].copy()
n_init["customer_ref"] = rng.choice(init["customer_id"].values, len(n_init))
n_new["customer_ref"] = rng.choice(ins["customer_id"].values, len(n_new))
n_init.to_csv(land / "clinical_notes" / "mtsamples_initial.csv", index=False)
n_new.to_csv(demo / "mtsamples_new_notes.csv", index=False)
print(f"initial: {len(init)} members, {len(n_init)} notes in landing; update batch: {len(later)} members, {len(n_new)} notes")
