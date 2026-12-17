"""
End-to-end data / ML pipeline (requirement 3 of Part IV).

    landing --> bronze --> silver --> ODS upsert --> re-train --> champion/challenger --> re-score --> refresh views

1. Ingest every new file in lake/landing (fingerprint, version, validate, quarantine).
2. Upsert the ODS from the new Silver rows:
     insurance_cost  -> edm.Customer (new members) + health.Health_Risk_Profile (new assessment)
     clinical_notes  -> health.Unstructured_Medical_Document (path + hash + NLP risk terms)
3. Re-train only the models whose source data changed:
     insurance_cost  -> cost_model, chronic_risk_model, risk_segmentation
     clinical_notes  -> note_specialty_classifier
4. Promote a challenger only if it beats (or ties) the champion and passes the fairness gate.
5. Re-score every customer with the active models (bulk upsert into ml.Customer_Risk_Score).
6. Refresh the materialized views the app reads, and record the run in ml.Pipeline_Run.
Each run is idempotent: a file that was already ingested (same SHA-256) is skipped.
"""
from __future__ import annotations

import hashlib
import logging
import traceback
from datetime import date, datetime, timedelta, timezone

import pandas as pd
from sqlalchemy import func, insert, select, text

from app.db import session_scope
from app.models import (Customer, DatasetVersion, HealthRiskProfile, LoadLog, MedicalDocument, PipelineRun)
from . import lake, registry, train
from .nlp import extract_terms
from .scoring import ModelStore, batch_score

log = logging.getLogger("ml_module.pipeline")
RETRAIN = {"insurance_cost": ["cost_model", "chronic_risk_model", "risk_segmentation"],
           "clinical_notes": ["note_specialty_classifier"]}
FIRST = ["James", "Mary", "Robert", "Patricia", "John", "Jennifer", "Michael", "Linda", "David", "Elizabeth", "William",
         "Barbara", "Richard", "Susan", "Joseph", "Jessica", "Thomas", "Sarah", "Charles", "Karen", "Daniel", "Nancy",
         "Matthew", "Lisa", "Anthony", "Betty", "Mark", "Sandra", "Steven", "Ashley", "Priya", "Wei", "Carlos", "Fatima"]
LAST = ["Smith", "Johnson", "Williams", "Brown", "Jones", "Garcia", "Miller", "Davis", "Rodriguez", "Martinez", "Lopez",
        "Wilson", "Anderson", "Thomas", "Taylor", "Moore", "Jackson", "Martin", "Lee", "Perez", "Thompson", "White",
        "Harris", "Clark", "Lewis", "Robinson", "Walker", "Young", "Allen", "King", "Patel", "Chen", "Nguyen", "Kim"]


def _h(s: str) -> int:
    return int(hashlib.sha256(s.encode()).hexdigest()[:12], 16)


def demo_identity(legacy_id: str, age: int, gender: str, as_of: date) -> dict:
    """The Kaggle file has no names or birth dates; the ODS needs them (Part I rule A2).
    Deterministic demo identities are derived from the member id (clearly not real people)."""
    h = _h(legacy_id)
    return {"first_name": FIRST[h % len(FIRST)], "last_name": LAST[(h // 97) % len(LAST)],
            "middle_initial": chr(65 + (h // 7) % 26), "dob": as_of - timedelta(days=int(age) * 365 + 30 + h % 330),
            "gender": "M" if gender == "Male" else "F", "email": f"{legacy_id.lower()}@example.org"}


# ------------------------------------------------------------ ODS upserts
def upsert_members(session, rows: pd.DataFrame, as_of: date) -> tuple[int, int]:
    """New members -> Customer; every changed member -> a new Health_Risk_Profile assessment."""
    if rows.empty:
        return 0, 0
    existing = dict(session.execute(select(Customer.legacy_id, Customer.customer_id)
                                    .where(Customer.legacy_id.in_(rows["customer_id"].tolist()))).all())
    new = rows[~rows["customer_id"].isin(existing)]
    if len(new):
        payload = []
        for r in new.itertuples():
            ident = demo_identity(r.customer_id, r.age, r.gender, as_of)
            payload.append({"party_type": "PERSON", "last_name": ident["last_name"], "first_name": ident["first_name"],
                            "middle_initial": ident["middle_initial"], "dob": ident["dob"], "gender": ident["gender"],
                            "email": ident["email"], "legacy_id": r.customer_id, "preferred_language": "EN",
                            "start_date": as_of})
        # ORM bulk INSERT ... RETURNING: one statement per batch, gets the generated keys back
        for i in range(0, len(payload), 2000):
            got = session.execute(insert(Customer).returning(Customer.legacy_id, Customer.customer_id),
                                  payload[i:i + 2000]).all()
            existing.update(dict(got))
    # one assessment per member per day (re-running on the same day replaces it)
    session.execute(text("DELETE FROM health.health_risk_profile WHERE assessmentdate = :d AND customerid = ANY(:ids)"),
                    {"d": as_of, "ids": [existing[c] for c in rows["customer_id"]]})
    hrp = [{"customer_id": existing[r.customer_id], "assessment_date": as_of, "data_source": "INS_FEED",
            "bmi": r.bmi, "smoker_status": "CURRENT" if r.smoker else "NEVER",
            "exercise_level": {0: "LOW", 1: "MODERATE", 2: "HIGH"}[int(r.exercise_num)],
            "alcohol_per_week": r.alcohol_consumption_per_week, "sleep_hours": r.sleep_hours,
            "stress_level": r.stress_level, "systolic_bp": int(r.systolic_bp), "diastolic_bp": int(r.diastolic_bp),
            "cholesterol": int(r.cholesterol), "diabetes": bool(r.diabetes), "chronic_disease_count": int(r.chronic_diseases),
            "doctor_visits": int(r.doctor_visits_per_year), "hospitalizations": int(r.hospitalizations_last_year),
            "annual_medical_cost": r.annual_medical_cost_usd, "annual_income": r.annual_income_usd,
            "occupation": r.occupation, "marital_status": r.marital_status, "dependents": int(r.children),
            "region": r.region, "coverage_level": r.insurance_plan} for r in rows.itertuples()]
    for i in range(0, len(hrp), 2000):
        session.execute(insert(HealthRiskProfile), hrp[i:i + 2000])   # ORM bulk insert (executemany)
    return len(new), len(hrp)


def upsert_notes(session, notes: pd.DataFrame) -> tuple[int, int]:
    """Link new notes to customers, run the NLP extractor, store metadata + lake path."""
    if notes.empty:
        return 0, 0
    refs = notes["customer_ref"].dropna().unique().tolist() if "customer_ref" in notes else []
    ids = dict(session.execute(select(Customer.legacy_id, Customer.customer_id)
                               .where(Customer.legacy_id.in_(refs))).all()) if refs else {}
    seen = set(session.scalars(select(MedicalDocument.content_hash)
                               .where(MedicalDocument.content_hash.in_(notes["content_hash"].tolist()))).all())
    payload = []
    for r in notes.itertuples():
        cid = ids.get(getattr(r, "customer_ref", None))
        if cid is None or r.content_hash in seen:
            continue
        payload.append({"customer_id": cid, "data_lake_path": f"silver/clinical_notes/{r.note_file}",
                        "file_size": len(str(r.transcription).encode()), "content_hash": r.content_hash,
                        "specialty": r.medical_specialty, "title": str(getattr(r, "sample_name", "") or "")[:200],
                        "description": str(getattr(r, "description", "") or "")[:1000], "document_date": date.today(),
                        "risk_terms": extract_terms(r.transcription), "processing_status": "PARSED"})
    for i in range(0, len(payload), 1000):
        session.execute(insert(MedicalDocument), payload[i:i + 1000])
    return len(payload), len(notes) - len(payload)


# ---------------------------------------------------------------- training
def retrain(session, run_id: int, models: list[str], versions: dict) -> tuple[list, list, list]:
    trained, promoted, notes = [], [], []
    ins = lake.load_silver("insurance_cost")
    nts = lake.load_silver("clinical_notes")
    for name in models:
        df = nts if name == "note_specialty_classifier" else ins
        if df.empty:
            continue
        fit = {"cost_model": train.train_cost, "chronic_risk_model": train.train_chronic,
               "risk_segmentation": train.train_segments, "note_specialty_classifier": train.train_specialty}[name]
        model, metrics = fit(df)
        champ_row, champ = registry.load_active(session, name)
        champ_metrics = train.evaluate(name, champ, df) if champ is not None else None
        if champ_metrics and name == "chronic_risk_model":
            champ_metrics["fairness_four_fifths"] = champ_row.fairness
        version, ok, reason = registry.register(session, name, model, metrics, run_id, versions, champ_metrics)
        trained.append(f"{name} {version}")
        if ok:
            promoted.append(f"{name} {version}")
        notes.append(f"{name} {version}: {reason}")
        log.info("%s %s -> %s", name, version, reason)
    return trained, promoted, notes


# ------------------------------------------------------------------- main
def run(trigger: str = "MANUAL", force_retrain: bool = False) -> dict:
    lake.ensure_layout()
    with session_scope() as s:
        run_row = PipelineRun(trigger=trigger, started_at=datetime.now(timezone.utc), status="RUNNING")
        s.add(run_row)
        s.flush()
        run_id = run_row.run_id
    summary = {"run_id": run_id, "datasets_changed": [], "messages": []}
    staging = lake.Staging()
    try:
        with session_scope() as s:
            changed, new_rows = [], {}
            versions = {}
            for ds, files in lake.pending_files().items():
                for f in files:
                    last = s.scalar(select(func.max(DatasetVersion.version_no)).where(DatasetVersion.dataset_name == ds)) or 0
                    known = set(s.scalars(select(DatasetVersion.fingerprint).where(DatasetVersion.dataset_name == ds)))
                    res = lake.ingest_file(ds, f, last + 1, known, staging)
                    if res.duplicate_file:
                        summary["messages"].append(f"{ds}: {f.name} already ingested (same SHA-256) - skipped")
                        continue
                    s.add(DatasetVersion(dataset_name=ds, version_no=last + 1, fingerprint=res.fingerprint,
                                         bronze_path=res.bronze_path, rows_total=res.rows_total, rows_new=res.rows_new,
                                         rows_rejected=res.rows_rejected, landed_at=datetime.now(timezone.utc)))
                    s.add(LoadLog(target_table=f"silver/{ds}", source_path=res.bronze_path, source_zone="BRONZE",
                                  rows_read=res.rows_total, rows_loaded=res.rows_total - res.rows_rejected,
                                  rows_rejected=res.rows_rejected, started_at=datetime.now(timezone.utc),
                                  finished_at=datetime.now(timezone.utc), status="OK"))
                    s.flush()
                    new_rows.setdefault(ds, []).append(res.new_rows)
                    if ds not in changed:
                        changed.append(ds)
                    summary["messages"].append(f"{ds}: {f.name} -> v{last + 1}, {res.rows_total} rows, "
                                               f"{res.rows_new} new, {res.rows_rejected} quarantined")
            for ds in lake.DATASETS:
                v = s.scalar(select(func.max(DatasetVersion.version_no)).where(DatasetVersion.dataset_name == ds))
                if v:
                    versions[ds] = v
            # ODS upserts
            members = notes_loaded = 0
            if "insurance_cost" in new_rows:
                rows = pd.concat(new_rows["insurance_cost"]).drop_duplicates("customer_id", keep="last")
                n_new, n_hrp = upsert_members(s, rows, date.today())
                s.add(LoadLog(target_table="edm.customer + health.health_risk_profile", source_path="silver/insurance_cost",
                              source_zone="SILVER", rows_read=len(rows), rows_loaded=n_hrp, rows_rejected=0,
                              started_at=datetime.now(timezone.utc), finished_at=datetime.now(timezone.utc), status="OK"))
                summary["messages"].append(f"ODS: {n_new} new customers, {n_hrp} health assessments written")
            if "clinical_notes" in new_rows:
                notes_df = pd.concat(new_rows["clinical_notes"])
                notes_loaded, unlinked = upsert_notes(s, notes_df)
                s.add(LoadLog(target_table="health.unstructured_medical_document", source_path="silver/clinical_notes",
                              source_zone="SILVER", rows_read=len(notes_df), rows_loaded=notes_loaded,
                              rows_rejected=unlinked, started_at=datetime.now(timezone.utc),
                              finished_at=datetime.now(timezone.utc), status="OK"))
                summary["messages"].append(f"ODS: {notes_loaded} clinical notes linked and parsed, {unlinked} not linked")
            # which models to (re)train
            todo = []
            for ds in changed:
                todo += [m for m in RETRAIN[ds] if m not in todo]
            for m in sum(RETRAIN.values(), []):          # first run / missing champion / forced
                if m not in todo and (force_retrain or registry.active(s, m) is None):
                    todo.append(m)
            trained, promoted, notes = retrain(s, run_id, todo, versions) if todo else ([], [], [])
            summary["messages"] += notes
            scored = 0
            if changed or promoted:
                s.flush()
                ModelStore._key = None               # force reload of champions in this process
                if all(registry.active(s, m) for m in ("cost_model", "chronic_risk_model", "risk_segmentation")):
                    scored = batch_score(s)
                    summary["messages"].append(f"scored {scored} customers")
            for mv in ("analytics.mv_customer_risk_snapshot", "analytics.mv_underwriting_queue"):
                s.execute(text(f"REFRESH MATERIALIZED VIEW {mv}"))
            run_obj = s.get(PipelineRun, run_id)
            run_obj.finished_at = datetime.now(timezone.utc)
            run_obj.status = "OK" if (changed or trained) else "NO_CHANGE"
            run_obj.datasets_changed, run_obj.models_trained, run_obj.models_promoted = changed, trained, promoted
            run_obj.customers_scored, run_obj.notes_processed = scored, notes_loaded
            run_obj.message = "\n".join(summary["messages"])[:2000]
            summary.update(status=run_obj.status, datasets_changed=changed, trained=trained, promoted=promoted,
                           scored=scored)
        staging.commit()                   # database committed -> make the lake changes final
    except Exception as e:
        staging.rollback()                 # database rolled back -> undo the lake changes too  # record the failure; the transaction above was rolled back
        log.exception("pipeline failed")
        with session_scope() as s:
            r = s.get(PipelineRun, run_id)
            r.status, r.finished_at = "FAILED", datetime.now(timezone.utc)
            r.message = (f"{type(e).__name__}: {e}\n" + traceback.format_exc())[:2000]
        summary.update(status="FAILED", error=str(e))
    return summary
