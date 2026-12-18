# Insurance Quote-to-Policy: an ML-driven database application

NYU CSCI-GA 2433-001 Database Systems, Fall 2026 (Prof. Jean-Claude Franchitti)
Team: Sharanya Chaudhuri, Denise Thuong

[![Open in GitHub Codespaces](https://github.com/codespaces/badge.svg)](https://codespaces.new/sharanyachaudhuri/dbma?quickstart=1)

**Try the live app in your browser:** click the button above. GitHub starts your own copy of the app with its PostgreSQL 16 database, builds the demo data, trains the models and opens the website (port 8000), which takes a few minutes the first time. It needs a free GitHub account and uses that account's free monthly Codespaces hours. A showcase with screenshots is at https://sharanyachaudhuri.github.io/dbma/

The final project built in four parts:

| Folder | Part | Contents |
|---|---|---|
| `part1_er_model/` | I | Business case, conceptual ER model (report + diagrams) |
| `part2_hybrid_logical_model/` | II | Hybrid (relational + document + lake) logical model |
| `part3_physical_design_ml/` | III | PostgreSQL physical design (partitions, indexes, MVs, jobs), use cases, ML notebook |
| `part4_application/` | IV | Workflow web app (FastAPI + SQLAlchemy ORM), ML module with automatic re-training, tests, screenshots |
| `data/` | - | Public datasets used for training (see the Part III report for sources) |

## Run Part IV locally

Requires PostgreSQL 16 (with `pg_trgm`) and Python 3.11+.

```bash
pip install -r requirements.txt
export PGHOST=localhost PGPORT=5432 PGUSER=postgres          # your server
export DATABASE_URL="postgresql+psycopg://postgres@localhost:5432/insurance_app"

cd part4_application
bash scripts/reset_demo.sh        # builds the database (Part III DDL + Part IV additions),
                                  # lands the initial data files and runs the first ML pipeline
uvicorn app.main:app --port 8000  # open http://localhost:8000
```

In a second terminal, start the data-lake watcher so the models re-train when new files land:

```bash
cd part4_application
python -m ml_module watch          # polls lake/landing/*; or: python -m ml_module run | status
cp demo_batches/members_2026_q4_update.csv lake/landing/insurance_cost/
```

You can also upload a file on the **ML pipeline** page of the app.

## Tests, screenshots, benchmarks

```bash
python -m pytest -v tests                 # end-to-end workflow through the web layer
python scripts/screenshot_tour.py         # app must be running; writes docs/screenshots/
python scripts/benchmarks.py              # ORM and query optimizations, writes docs/benchmarks.md
```

## Part IV layout

```
part4_application/
  app/          FastAPI routes (main.py), workflow services (services.py), ORM models (models.py), templates
  ml_module/    data lake (lake.py), feature mapping (features.py), NLP (nlp.py), training (train.py),
                champion/challenger registry (registry.py), scoring (scoring.py), pipeline + watcher
  db/           SQL run after the Part III DDL (build_database.sh gives the order), reference data
  scripts/      reset_demo.sh, make_demo_batches.py, screenshot_tour.py, benchmarks.py
  tests/        pytest end-to-end tests
  docs/         screenshots, benchmark results, test output
```
