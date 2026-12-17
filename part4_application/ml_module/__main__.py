"""
Command line for the ML module.

  python -m ml_module run [--force]        run the pipeline once (MANUAL trigger)
  python -m ml_module watch [--interval N] poll lake/landing and run when files arrive (FILE_WATCH)
  python -m ml_module status               show active models and the last runs

On Azure the same entry points run as a Databricks job: `watch` is replaced by a
storage-event trigger (Event Grid on the landing container) and `run --trigger SCHEDULE`
by a nightly job, so no person has to start a re-training.
"""
import argparse
import json
import logging
import time

from sqlalchemy import select

from app.db import SessionLocal
from app.models import ModelRegistry, PipelineRun
from . import lake, pipeline

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")


def main():
    ap = argparse.ArgumentParser(prog="ml_module")
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    r.add_argument("--force", action="store_true", help="re-train every model even if no data changed")
    r.add_argument("--trigger", default="MANUAL", choices=["INITIAL", "MANUAL", "SCHEDULE"])
    w = sub.add_parser("watch")
    w.add_argument("--interval", type=int, default=30)
    w.add_argument("--once", action="store_true")
    sub.add_parser("status")
    a = ap.parse_args()

    if a.cmd == "run":
        print(json.dumps(pipeline.run(a.trigger, force_retrain=a.force), indent=2, default=str))
    elif a.cmd == "watch":
        logging.info("watching %s/landing every %ss", lake.LAKE_DIR, a.interval)
        while True:
            if any(lake.pending_files().values()):
                print(json.dumps(pipeline.run("FILE_WATCH"), indent=2, default=str))
            if a.once:
                break
            time.sleep(a.interval)
    else:
        with SessionLocal() as s:
            for m in s.scalars(select(ModelRegistry).order_by(ModelRegistry.model_name, ModelRegistry.trained_at)):
                print(f"{'*' if m.is_active else ' '} {m.model_name:28s} {m.model_version:4s} {m.metric_name}={m.metric_value}"
                      f"  {m.promotion_decision}")
            for run in s.scalars(select(PipelineRun).order_by(PipelineRun.run_id.desc()).limit(5)):
                print(f"run {run.run_id} {run.trigger} {run.status} changed={run.datasets_changed} promoted={run.models_promoted}")


if __name__ == "__main__":
    main()
