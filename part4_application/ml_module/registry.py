"""
Model registry backed by the ml.Model_Registry table (Part III) and artifact
files in the lake. Implements champion / challenger promotion:

* the challenger and the current champion are scored on the SAME test rows;
* the challenger is promoted only if it is better, or within a small tolerance
  (a fresher model trained on more data wins ties);
* for the chronic-risk model the four-fifths fairness ratios may not get
  noticeably worse than the champion's (fairness gate);
* every decision (promoted or not, and why) is stored in PromotionDecision.
Old versions stay in the registry and on disk, so a rollback is one UPDATE.
"""
from __future__ import annotations

from datetime import date, datetime, timezone
from pathlib import Path

import joblib
from sqlalchemy import select, update

from app.config import LAKE_DIR
from app.models import ModelRegistry

TOLERANCE = {"cost_model": 0.02, "chronic_risk_model": 0.005, "risk_segmentation": 0.02,
             "note_specialty_classifier": 0.01}   # relative for MAE, absolute for AUC / silhouette / accuracy
FAIRNESS_MAX_DROP = 0.05


def artifact_path(name: str, version: str) -> Path:
    p = Path(LAKE_DIR) / "models" / name / f"{version}.joblib"
    p.parent.mkdir(parents=True, exist_ok=True)
    return p


def active(session, name: str):
    return session.scalar(select(ModelRegistry).where(ModelRegistry.model_name == name, ModelRegistry.is_active))


def load_active(session, name: str):
    row = active(session, name)
    return (row, joblib.load(Path(LAKE_DIR) / row.artifact_path)) if row else (None, None)


def next_version(session, name: str) -> str:
    n = len(session.scalars(select(ModelRegistry.model_version).where(ModelRegistry.model_name == name)).all())
    return f"v{n + 1}"


def decide(name: str, challenger: dict, champion: dict | None) -> tuple[bool, str]:
    if champion is None:
        return True, "first version: promoted"
    c, k = challenger["value"], champion["value"]
    tol = TOLERANCE[name]
    if challenger["higher_is_better"]:
        better = c >= k - tol
        cmp = f"{challenger['metric']} {c:.4f} vs champion {k:.4f} (tolerance -{tol})"
    else:
        better = c <= k * (1 + tol)
        cmp = f"{challenger['metric']} {c:,.2f} vs champion {k:,.2f} (tolerance +{tol:.0%})"
    if not better:
        return False, "kept champion: " + cmp
    cf, kf = challenger.get("fairness_four_fifths"), champion.get("fairness_four_fifths")
    if cf and kf:
        for g, v in cf.items():
            if v is not None and kf.get(g) is not None and v < kf[g] - FAIRNESS_MAX_DROP:
                return False, f"blocked by fairness gate: four-fifths ratio for {g} fell from {kf[g]} to {v}; " + cmp
    return True, "promoted: " + cmp


def register(session, name: str, model, metrics: dict, run_id: int, dataset_versions: dict,
             champion_metrics: dict | None) -> tuple[str, bool, str]:
    version = next_version(session, name)
    path = artifact_path(name, version)
    joblib.dump(model, path)
    promote, reason = decide(name, metrics, champion_metrics)
    if promote:   # deactivate first: the partial unique index allows one active version per model
        session.execute(update(ModelRegistry).where(ModelRegistry.model_name == name).values(is_active=False))
        session.flush()
    session.add(ModelRegistry(
        model_name=name, model_version=version, algorithm=str(metrics.get("algorithm"))[:120], trained_on=date.today(),
        training_rows=metrics.get("train_rows"), metric_name=metrics["metric"], metric_value=metrics["value"],
        secondary_metric_name=metrics.get("secondary"), secondary_metric_value=metrics.get("secondary_value"),
        artifact_path=str(path.relative_to(LAKE_DIR)), is_active=promote, run_id=run_id,
        trained_at=datetime.now(timezone.utc), dataset_versions=dataset_versions, promotion_decision=reason[:300],
        fairness=metrics.get("fairness_four_fifths")))
    session.flush()
    return version, promote, reason
