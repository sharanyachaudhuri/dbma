"""
Training and evaluation of the challenger models (Part III models, real data).

Every function trains on the stable train split of the Silver data and returns
the fitted model plus metrics measured on the stable test split, so the
registry can compare a challenger with the current champion on the same rows.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from sklearn.cluster import KMeans
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import HistGradientBoostingClassifier, HistGradientBoostingRegressor, RandomForestRegressor
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LinearRegression, LogisticRegression
from sklearn.metrics import accuracy_score, average_precision_score, f1_score, mean_absolute_error, r2_score, \
    roc_auc_score, silhouette_score
from sklearn.model_selection import KFold, cross_val_score
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler

from .features import CAT, CAT_RISK, NUM_COST, NUM_RISK, SEGMENT, stable_split
from .nlp import make_specialty_classifier, specialty_training_set

SEED = 42


def _prep(num, cat, scale=False):
    numt = Pipeline([("imp", SimpleImputer(strategy="median"))] + ([("sc", StandardScaler())] if scale else []))
    return ColumnTransformer([("num", numt, num), ("cat", OneHotEncoder(handle_unknown="ignore"), cat)])


def split(df: pd.DataFrame, key: str):
    test = stable_split(df[key])
    return df[~test.values], df[test.values]


# ----------------------------------------------------------- Model A: cost
def train_cost(df: pd.DataFrame):
    tr, te = split(df, "customer_id")
    X, y = tr[NUM_COST + CAT], tr["annual_medical_cost_usd"]
    cands = {"LinearRegression": Pipeline([("p", _prep(NUM_COST, CAT, True)), ("m", LinearRegression())]),
             "RandomForest": Pipeline([("p", _prep(NUM_COST, CAT)), ("m", RandomForestRegressor(
                 200, min_samples_leaf=3, n_jobs=-1, random_state=SEED))]),
             "HistGradientBoosting": Pipeline([("p", _prep(NUM_COST, CAT)), ("m", HistGradientBoostingRegressor(
                 max_iter=400, learning_rate=0.05, l2_regularization=1.0, random_state=SEED))])}
    cv = {n: -cross_val_score(m, X, y, cv=KFold(3, shuffle=True, random_state=SEED),
                              scoring="neg_mean_absolute_error").mean() for n, m in cands.items()}
    best = min(cv, key=cv.get)                              # selected on cross-validation only
    model = cands[best].fit(X, y)
    pred_tr = model.predict(X)
    # cut points of predicted cost used for the risk tiers (40th / 80th / 95th percentile)
    model.tier_cuts_ = {q: float(np.quantile(pred_tr, q)) for q in (0.40, 0.80, 0.95)}
    attach_explainer(model, X)
    metrics = evaluate_cost(model, te)
    metrics.update({"algorithm": best, "cv_mae_by_algorithm": {k: round(v, 1) for k, v in cv.items()},
                    "train_rows": len(tr), "test_rows": len(te)})
    return model, metrics


def attach_explainer(model, X):
    """Per-applicant explanation for linear models: contribution of each input =
    coefficient x (applicant value - training average), summed over the one-hot
    columns that belong to the same original field. For tree models the app falls
    back to the model's global permutation importance."""
    if not isinstance(model.named_steps["m"], LinearRegression):
        model.explainer_ = None
        return
    pre = model.named_steps["p"]
    names = list(NUM_COST) + [f"{c}" for c, cats in zip(CAT, pre.named_transformers_["cat"].categories_) for _ in cats]
    Xt = pre.transform(X)
    Xt = Xt.toarray() if hasattr(Xt, "toarray") else Xt
    model.explainer_ = {"mean": np.asarray(Xt.mean(axis=0)).ravel(), "coef": model.named_steps["m"].coef_.ravel(),
                        "groups": names}


def explain_cost(model, X1) -> list[dict]:
    exp = getattr(model, "explainer_", None)
    if not exp:
        return []
    xt = model.named_steps["p"].transform(X1)
    xt = (xt.toarray() if hasattr(xt, "toarray") else xt).ravel()
    contrib = pd.Series(exp["coef"] * (xt - exp["mean"])).groupby(exp["groups"]).sum()
    top = contrib.reindex(contrib.abs().sort_values(ascending=False).index).head(3)
    return [{"feature": k, "effect_usd": round(float(v), 0)} for k, v in top.items()]


def evaluate_cost(model, te):
    pred = model.predict(te[NUM_COST + CAT])
    return {"metric": "TEST_MAE_USD", "value": round(float(mean_absolute_error(te["annual_medical_cost_usd"], pred)), 2),
            "secondary": "TEST_R2", "secondary_value": round(float(r2_score(te["annual_medical_cost_usd"], pred)), 4),
            "higher_is_better": False}


# ------------------------------------------------- Model B: chronic risk
def train_chronic(df: pd.DataFrame):
    tr, te = split(df, "customer_id")
    X, y = tr[NUM_RISK + CAT_RISK], tr["multimorbidity"]
    cands = {"LogisticRegression": Pipeline([("p", _prep(NUM_RISK, CAT_RISK, True)),
                                             ("m", LogisticRegression(max_iter=3000, C=0.5))]),
             "HistGradientBoosting": Pipeline([("p", _prep(NUM_RISK, CAT_RISK)), ("m", HistGradientBoostingClassifier(
                 max_iter=300, learning_rate=0.04, max_depth=4, l2_regularization=1.0, random_state=SEED))])}
    cv = {n: cross_val_score(m, X, y, cv=KFold(3, shuffle=True, random_state=SEED), scoring="roc_auc").mean()
          for n, m in cands.items()}
    best = max(cv, key=cv.get)
    model = cands[best].fit(X, y)
    model.flag_threshold_ = float(np.quantile(model.predict_proba(X)[:, 1], 0.80))   # top-20% = flagged
    metrics = evaluate_chronic(model, te)
    metrics.update({"algorithm": best, "cv_auc_by_algorithm": {k: round(v, 4) for k, v in cv.items()},
                    "train_rows": len(tr), "test_rows": len(te)})
    return model, metrics


def evaluate_chronic(model, te):
    p = model.predict_proba(te[NUM_RISK + CAT_RISK])[:, 1]
    y = te["multimorbidity"]
    flag = p >= model.flag_threshold_
    fair = {}
    for g in ("gender", "region"):          # four-fifths rule: lowest / highest flag rate across groups
        rates = pd.Series(flag).groupby(te[g].values).mean()
        fair[g] = round(float(rates.min() / rates.max()), 3) if rates.max() > 0 else None
    return {"metric": "TEST_AUC", "value": round(float(roc_auc_score(y, p)), 4),
            "secondary": "TEST_PR_AUC", "secondary_value": round(float(average_precision_score(y, p)), 4),
            "higher_is_better": True, "fairness_four_fifths": fair}


# ------------------------------------------------ Model C: segmentation
def train_segments(df: pd.DataFrame, k: int = 4):
    scaler = StandardScaler().fit(df[SEGMENT])
    Z = scaler.transform(df[SEGMENT])
    km = KMeans(k, n_init=20, random_state=SEED).fit(Z)
    sil = silhouette_score(Z, km.labels_, sample_size=min(3000, len(df)), random_state=SEED)
    # order segments by median cost so that segment 0 is always the cheapest group
    med = pd.Series(df["annual_medical_cost_usd"].values).groupby(km.labels_).median().sort_values()
    bundle = {"scaler": scaler, "kmeans": km, "order": {int(c): i for i, c in enumerate(med.index)}, "features": SEGMENT}
    return bundle, {"metric": "SILHOUETTE", "value": round(float(sil), 4), "secondary": "K", "secondary_value": k,
                    "higher_is_better": True, "algorithm": f"KMeans(k={k})", "train_rows": len(df)}


def evaluate_segments(bundle, df):
    Z = bundle["scaler"].transform(df[SEGMENT])
    sil = silhouette_score(Z, bundle["kmeans"].predict(Z), sample_size=min(3000, len(df)), random_state=SEED)
    return {"metric": "SILHOUETTE", "value": round(float(sil), 4), "higher_is_better": True}


# ------------------------------------------- Model E: specialty classifier
def train_specialty(notes: pd.DataFrame):
    spec = specialty_training_set(notes)
    tr, te = split(spec, "content_hash")
    model = make_specialty_classifier().fit(tr["transcription"], tr["medical_specialty"])
    metrics = evaluate_specialty(model, te)
    metrics.update({"algorithm": "TF-IDF + LogisticRegression", "classes": sorted(spec["medical_specialty"].unique()),
                    "train_rows": len(tr), "test_rows": len(te)})
    return model, metrics


def evaluate_specialty(model, te):
    """Accuracy on ALL current test notes: a class the model has never seen counts as an error,
    so a champion trained before a new specialty arrived is penalised for it."""
    pred = model.predict(te["transcription"])
    return {"metric": "TEST_ACCURACY", "value": round(float(accuracy_score(te["medical_specialty"], pred)), 4),
            "secondary": "TEST_MACRO_F1",
            "secondary_value": round(float(f1_score(te["medical_specialty"], pred, average="macro")), 4),
            "higher_is_better": True, "n_classes": int(te["medical_specialty"].nunique())}


def evaluate(model_name: str, model, df: pd.DataFrame) -> dict:
    """Score an existing (champion) model on the current test split."""
    if model_name == "cost_model":
        return evaluate_cost(model, split(df, "customer_id")[1])
    if model_name == "chronic_risk_model":
        return evaluate_chronic(model, split(df, "customer_id")[1])
    if model_name == "risk_segmentation":
        return evaluate_segments(model, df)
    if model_name == "note_specialty_classifier":
        spec = specialty_training_set(df)
        return evaluate_specialty(model, split(spec, "content_hash")[1])
    raise KeyError(model_name)
