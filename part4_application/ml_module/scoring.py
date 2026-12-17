"""
Scoring with the ACTIVE (champion) models.

* score_applicant(): one applicant at quote time (UC5) - called by the web app.
* batch_score(): every customer in the ODS after a pipeline run - one set-based
  read, vectorized prediction, one bulk upsert into ml.Customer_Risk_Score.
Models are cached in memory and reloaded automatically when the registry's
active versions change (e.g. after the pipeline promotes a re-trained model).
"""
from __future__ import annotations

import threading
from datetime import date

import numpy as np
import pandas as pd
from sqlalchemy import select, text
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sklearn.ensemble import IsolationForest

from app.models import CustomerRiskScore, ModelRegistry
from . import registry
from .features import ANOMALY, CAT, CAT_RISK, NUM_COST, NUM_RISK, ODS_SQL, SEGMENT, ods_to_model_frame
from .train import explain_cost

LOADING = {"LOW": -5.0, "MEDIUM": 0.0, "HIGH": 15.0, "VERY_HIGH": 35.0}
PROB_HIGH = 0.50
MODELS = ("cost_model", "chronic_risk_model", "risk_segmentation")


class ModelStore:
    _lock = threading.Lock()
    _key = None
    _models: dict = {}
    _rows: dict = {}

    @classmethod
    def get(cls, session):
        key = tuple(session.execute(select(ModelRegistry.model_name, ModelRegistry.model_version)
                                    .where(ModelRegistry.is_active).order_by(ModelRegistry.model_name)).all())
        if key != cls._key:                      # registry changed (or first call): reload champions
            with cls._lock:
                models, rows = {}, {}
                for name in MODELS + ("note_specialty_classifier",):
                    row, m = registry.load_active(session, name)
                    if m is not None:
                        models[name], rows[name] = m, row
                cls._models, cls._rows, cls._key = models, rows, key
        return cls._models, cls._rows


def tier_for(pred_cost: float, prob: float, cuts: dict) -> str:
    if pred_cost >= cuts[0.95]:
        return "VERY_HIGH"
    if pred_cost >= cuts[0.80] or prob >= PROB_HIGH:
        return "HIGH"
    if pred_cost >= cuts[0.40]:
        return "MEDIUM"
    return "LOW"


def score_frame(models: dict, X: pd.DataFrame) -> pd.DataFrame:
    cost_m, risk_m, seg = models["cost_model"], models["chronic_risk_model"], models["risk_segmentation"]
    out = pd.DataFrame(index=X.index)
    out["pred_cost"] = cost_m.predict(X[NUM_COST + CAT]).clip(min=0)
    out["chronic_prob"] = risk_m.predict_proba(X[NUM_RISK + CAT_RISK])[:, 1]
    seg_in = X[SEGMENT].copy()
    seg_in["annual_medical_cost_usd"] = seg_in["annual_medical_cost_usd"].fillna(out["pred_cost"])   # new applicants
    raw_seg = seg["kmeans"].predict(seg["scaler"].transform(seg_in))
    out["segment"] = [seg["order"][int(s)] for s in raw_seg]
    out["tier"] = [tier_for(c, p, cost_m.tier_cuts_) for c, p in zip(out["pred_cost"], out["chronic_prob"])]
    return out


def score_applicant(session, customer, hrp) -> dict:
    from .features import from_ods
    models, rows = ModelStore.get(session)
    if not all(m in models for m in MODELS):
        raise RuntimeError("No active models yet - run the ML pipeline first (python -m ml_module run)")
    X = from_ods(customer, hrp)
    r = score_frame(models, X).iloc[0]
    drivers = explain_cost(models["cost_model"], X[NUM_COST + CAT])
    return {"predicted_cost": round(float(r.pred_cost), 2), "chronic_prob": round(float(r.chronic_prob), 4),
            "segment": int(r.segment), "tier": r.tier, "loading_pct": LOADING[r.tier],
            "decision": "AUTO_APPROVE" if r.tier in ("LOW", "MEDIUM") else "REFER",
            "model_version": f"cost {rows['cost_model'].model_version} / risk {rows['chronic_risk_model'].model_version}",
            "cost_model_version": rows["cost_model"].model_version,
            "top_factors": {"cost_drivers": drivers, "bmi": float(hrp.bmi), "smoker": hrp.smoker_status,
                            "chronic_count": hrp.chronic_disease_count, "segment": int(r.segment),
                            "chronic_prob": round(float(r.chronic_prob), 3)}}


def batch_score(session) -> int:
    """Re-score every customer with the active models and upsert today's scores."""
    models, rows = ModelStore.get(session)
    db = pd.read_sql(text(ODS_SQL), session.connection())
    if db.empty:
        return 0
    X = ods_to_model_frame(db)
    s = score_frame(models, X)
    # Model D (cost anomalies) is unsupervised and re-fitted on every batch: 1% most unusual members
    has_cost = X["annual_medical_cost_usd"].notna()
    anomaly = pd.Series(False, index=X.index)
    if has_cost.sum() > 100:
        A = X[has_cost].assign(cost_ratio_log=np.log(X.loc[has_cost, "annual_medical_cost_usd"] /
                                                     s.loc[has_cost, "pred_cost"].clip(lower=100)))
        iso = IsolationForest(n_estimators=200, contamination=0.01, random_state=42).fit(A[ANOMALY])
        anomaly[has_cost] = iso.predict(A[ANOMALY]) == -1
    ver = rows["cost_model"].model_version
    today = date.today()
    payload = [{"customerid": int(c), "scoredate": today, "modelname": "cost_model", "modelversion": ver,
                "predictedannualcostusd": round(float(pc), 2), "chronicriskprobability": round(float(p), 4),
                "risksegment": int(g), "risktier": t,
                "topfactors": {"chronic_prob": round(float(p), 3), "segment": int(g), "cost_anomaly": bool(a),
                               "risk_model": rows["chronic_risk_model"].model_version}}
               for c, pc, p, g, t, a in zip(X["customer_pk"], s["pred_cost"], s["chronic_prob"], s["segment"],
                                            s["tier"], anomaly)]
    tbl = CustomerRiskScore.__table__
    for i in range(0, len(payload), 2000):          # bulk upsert in chunks (executemany, one round trip each)
        stmt = pg_insert(tbl).values(payload[i:i + 2000])
        stmt = stmt.on_conflict_do_update(index_elements=["customerid", "scoredate", "modelname"],
                                          set_={c: stmt.excluded[c] for c in ("modelversion", "predictedannualcostusd",
                                                                              "chronicriskprobability", "risksegment",
                                                                              "risktier", "topfactors")})
        session.execute(stmt)
    return len(payload)
