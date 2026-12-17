"""
Data-lake zones on disk (the same Bronze/Silver/Gold design as Part II/III; on
Azure the root would be an ADLS Gen2 container or a Unity Catalog volume).

  landing/<dataset>/        drop zone: new files arrive here (upload page, ADF copy, scp ...)
  bronze/<dataset>/         immutable copy of every landed file, prefixed with its version
  silver/<dataset>.parquet  cleaned, de-duplicated, cumulative table used for training
  silver/clinical_notes/    one .txt file per note (the database stores only the path)
  quarantine/               rows that failed validation, with the reason
  processed/<dataset>/      landed files after ingestion (landing is emptied)
  models/<model>/<ver>.joblib  model artifacts referenced by ml.Model_Registry
"""
from __future__ import annotations

import hashlib
import shutil
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

import pandas as pd

from app.config import LAKE_DIR
from .features import clean_insurance

DATASETS = ("insurance_cost", "clinical_notes")


def zone(*parts) -> Path:
    p = Path(LAKE_DIR).joinpath(*parts)
    p.parent.mkdir(parents=True, exist_ok=True)
    return p


def ensure_layout():
    for d in DATASETS:
        for z in ("landing", "bronze", "processed"):
            (Path(LAKE_DIR) / z / d).mkdir(parents=True, exist_ok=True)
    for z in ("silver/clinical_notes", "quarantine", "models"):
        (Path(LAKE_DIR) / z).mkdir(parents=True, exist_ok=True)


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


class Staging:
    """Makes the file side of a run transactional with the database side.

    Silver tables are written to *.pending.parquet and landed files stay in landing
    until commit(); rollback() discards the pending files, so a failed run leaves the
    lake as it was and the same files are picked up again by the next run."""
    def __init__(self):
        self.pending: list[Path] = []
        self.to_move: list[tuple[Path, Path]] = []
        self.created: list[Path] = []

    def commit(self):
        for p in self.pending:
            if p.exists():
                p.replace(p.with_name(p.name.replace(".pending", "")))
        for src, dst in self.to_move:
            if src.exists():
                shutil.move(str(src), dst)
        self.pending, self.to_move, self.created = [], [], []

    def rollback(self):
        for p in self.pending + self.created:
            p.unlink(missing_ok=True)
        self.pending, self.to_move, self.created = [], [], []


def pending_files() -> dict[str, list[Path]]:
    ensure_layout()
    return {d: sorted(p for p in (Path(LAKE_DIR) / "landing" / d).glob("*.csv")) for d in DATASETS}


@dataclass
class IngestResult:
    dataset: str
    file: str
    fingerprint: str
    bronze_path: str
    rows_total: int = 0
    rows_new: int = 0
    rows_rejected: int = 0
    duplicate_file: bool = False
    new_rows: pd.DataFrame = field(default_factory=pd.DataFrame)


def _silver(dataset: str, staging: "Staging") -> Path:
    p = zone("silver", f"{dataset}.pending.parquet")
    if p not in staging.pending:
        staging.pending.append(p)
    return p


def ingest_file(dataset: str, path: Path, version_no: int, known_fingerprints: set[str], staging: "Staging") -> IngestResult:
    """Landing -> Bronze -> Silver for one file. Returns what changed."""
    fp = sha256(path)
    res = IngestResult(dataset, path.name, fp, "")
    if fp in known_fingerprints:                       # same file landed twice: nothing to do
        res.duplicate_file = True
        staging.to_move.append((path, zone("processed", dataset, f"dup_{datetime.now():%Y%m%d%H%M%S}_{path.name}")))
        return res
    bronze = zone("bronze", dataset, f"v{version_no:03d}__{path.name}")
    shutil.copy2(path, bronze)                         # immutable raw copy for audit / replay
    staging.created.append(bronze)
    res.bronze_path = str(bronze.relative_to(LAKE_DIR))
    raw = pd.read_csv(bronze)
    res.rows_total = len(raw)
    if dataset == "insurance_cost":
        clean, rejected = clean_insurance(raw)
        old = load_silver("insurance_cost")
        old = old if len(old) else pd.DataFrame(columns=clean.columns)
        silver_path = _silver("insurance_cost", staging)
        is_new = ~clean["customer_id"].isin(old["customer_id"]) if len(old) else pd.Series(True, index=clean.index)
        cols = [c for c in clean.columns]
        changed = (clean.merge(old[cols].astype(clean.dtypes.to_dict(), errors="ignore") if len(old) else old,
                               how="left", indicator=True)["_merge"].eq("left_only").values
                   if len(old) else pd.Series(True, index=clean.index).values)          # new or updated rows
        merged = pd.concat([old, clean]).drop_duplicates(subset="customer_id", keep="last")
        merged.to_parquet(silver_path, index=False)
        res.rows_new = int(is_new.sum())
        res.new_rows = clean[changed]
    else:  # clinical_notes (MTSamples format + optional customer_ref for the demo linkage)
        notes = raw.dropna(subset=["transcription"]).copy()
        rejected = raw[raw["transcription"].isna()].assign(reject_reason="empty transcription")
        notes["medical_specialty"] = notes["medical_specialty"].astype(str).str.strip()
        notes["content_hash"] = notes["transcription"].map(lambda t: hashlib.sha256(str(t).encode()).hexdigest())
        # MTSamples files the same note under several specialties: keep ONE row per unique text,
        # remember all labels, and use the most specific one (not 'Surgery', 'Radiology', ...) as the class
        agg = notes.groupby("content_hash", sort=False).agg(
            all_specialties=("medical_specialty", lambda s: "; ".join(dict.fromkeys(s))),
            **{c: (c, "first") for c in notes.columns if c not in ("content_hash",)}).reset_index()
        agg["medical_specialty"] = agg["all_specialties"].map(_specific_label)
        old = load_silver("clinical_notes")
        old = old if len(old) else pd.DataFrame(columns=list(agg.columns) + ["note_file"])
        fresh = agg[~agg["content_hash"].isin(old["content_hash"])].copy()
        start = len(old)
        fresh["note_file"] = [f"MTS-{start + i + 1:05d}.txt" for i in range(len(fresh))]
        for f, t in zip(fresh["note_file"], fresh["transcription"]):   # one text file per note (Part II design)
            zone("silver", "clinical_notes", f).write_text(str(t), encoding="utf-8")
        pd.concat([old, fresh]).to_parquet(_silver("clinical_notes", staging), index=False)
        res.rows_new = len(fresh)
        res.new_rows = fresh
    if len(rejected):
        q = zone("quarantine", f"{dataset}_v{version_no:03d}.csv")
        rejected.to_csv(q, index=False)
        staging.created.append(q)
    res.rows_rejected = len(rejected)
    staging.to_move.append((path, zone("processed", dataset, path.name)))
    return res


GENERIC = {"Surgery", "Radiology", "General Medicine", "Consult - History and Phy.", "SOAP / Chart / Progress Notes",
           "Discharge Summary", "Letters", "Office Notes", "Emergency Room Reports", "IME-QME-Work Comp etc."}


def _specific_label(labels: str) -> str:
    parts = labels.split("; ")
    return next((p for p in parts if p not in GENERIC), parts[0])


def load_silver(dataset: str) -> pd.DataFrame:
    """Silver table as seen by the current run (pending version first, if any)."""
    for name in (f"{dataset}.pending.parquet", f"{dataset}.parquet"):
        p = Path(LAKE_DIR) / "silver" / name
        if p.exists():
            return pd.read_parquet(p)
    return pd.DataFrame()
