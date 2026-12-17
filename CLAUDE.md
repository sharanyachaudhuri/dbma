# Context for Claude Code: NYU Database Systems final project (Part IV)

## Who and what
- Course: NYU CSCI-GA 2433-001 Database Systems, Fall 2026, Prof. Jean-Claude Franchitti.
- Team: Sharanya Chaudhuri (N10873298) and Denise Thuong.
- **Due: Friday 12/18/2026, end of day.**
- The project has four parts. Parts I-III are finished: ER model, hybrid logical model, and PostgreSQL physical design + ML.
- **Part IV is also built and tested.** It is a website called **Quote-to-Policy**: FastAPI + SQLAlchemy 2.0 ORM + Jinja2 pages on PostgreSQL 16, plus an ML module that re-trains models when new data files land.
- **Do not rebuild the app.** Your job is to get it running on this computer, let us try it, fix anything platform-specific, and finish the submission (see "What is left").

## What the website does
| Page | URL | Purpose |
|---|---|---|
| Dashboard | `/` | Counts, quote pipeline, risk tiers, active models |
| Customers | `/customers`, `/customers/new`, `/customers/{id}` | Search, register, 360 view |
| New quote | `/quotes/new?customer_id=N` | Plan + riders + health questionnaire; the ML models price it |
| Quote | `/quotes/{id}/{date}` | Price breakdown, top factors; Accept, then Issue policy |
| Underwriting | `/underwriting` | Referred (HIGH / VERY_HIGH) quotes; approve or decline with a reason |
| Policy | `/policies/...` | Parties, benefits, invoice, commissions |
| ML pipeline | `/admin/pipeline` | Upload a CSV, which runs ingest, re-training, promotion and re-scoring; shows the model registry |

The footer of every page shows how many SQL statements the page ran.

## Repository layout
```
part1_er_model/  part2_hybrid_logical_model/  part3_physical_design_ml/   earlier parts (do not change)
part4_application/
  app/            main.py (routes), services.py (workflow, one transaction per action), models.py (ORM), templates/, static/
  ml_module/      lake.py, features.py, nlp.py, train.py, registry.py, scoring.py, pipeline.py, __main__.py (CLI)
  db/             09_part4_column_changes.sql, 10_part4_additions.sql, 20_reference_data.sql, build_database.sh
  scripts/        reset_demo.sh, make_demo_batches.py, screenshot_tour.py, benchmarks.py
  tests/          test_workflow.py (6 end-to-end tests, all passing)
  docs/           screenshots/, diagrams/, benchmarks.md, test_results.txt
data/             real public datasets (insurance cost, BRFSS, CDC PLACES, MTSamples)
report/           chaudhuri_thuong_final-project_fa26.docx + build_report.js (regenerates it)
requirements.txt  README.md
```

## How to run it (tested on Linux with PostgreSQL 16 and Python 3.13)
1. **Prerequisites:**
   - PostgreSQL 16 with the `pg_trgm` extension. The standard installer includes it. On Mac use Postgres.app or `brew install postgresql@16`; on Windows use the EDB installer.
   - Python 3.11+.
   - Node is only needed to rebuild the report.
2. **Install the Python packages:** `pip install -r requirements.txt`
3. **Point the tools at the database.** Adjust the user, password and port to match the local install:
   ```bash
   export PGHOST=localhost PGPORT=5432 PGUSER=postgres PGPASSWORD=...
   export DATABASE_URL="postgresql+psycopg://postgres:PASSWORD@localhost:5432/insurance_app"
   ```
   `app/config.py` reads `DATABASE_URL`. Its default (`/tmp` socket, port 5433) only fits the original dev machine.
4. **Build the demo.** From `part4_application/`, run `bash scripts/reset_demo.sh`. This:
   - drops and recreates the database `insurance_app`;
   - runs the DDL in the order given in `db/build_database.sh` (Part III 01-03 → Part IV 09 → Part III 04-05 → Part IV 10);
   - loads the reference data;
   - creates the demo files in `lake/landing` and `demo_batches/`;
   - runs the first ML pipeline: 6,000 members, 4 models v1. This takes about 20 s.
5. **Start the website** from `part4_application/`: `uvicorn app.main:app --port 8000`, then open http://localhost:8000
6. **Optional:** in a second terminal run `python -m ml_module watch`. Copy `demo_batches/members_2026_q4_update.csv` into `lake/landing/insurance_cost/` and the models re-train. Uploading the file on the ML pipeline page does the same.
7. **Tests:** run `python -m pytest -v tests` from `part4_application/`. They run against the running database and add a few test customers.

### Platform notes and likely problems
- **Windows:** the shell scripts need Git Bash or WSL. Alternatively, run the steps from `scripts/reset_demo.sh` and `db/build_database.sh` by hand with `psql -f`. Keep that order: Part IV `09` must run before Part III `04`, because ALTER fails once views depend on those columns.
- **pg_cron:** Part III file `06` (pg_cron jobs) is intentionally skipped. pg_cron is not needed, and UC12 has a button instead.
- **Part III `05`** may need superuser for `CREATE EXTENSION pg_trgm`.
- **Demo state:** if a pipeline run fails midway, the database and the lake files are rolled back together. Run `bash scripts/reset_demo.sh` again to start clean.
- **Screenshots:** `scripts/screenshot_tour.py` uses Playwright with `--chrome /usr/bin/google-chrome`. Pass the local Chrome path, or run `python -m playwright install chromium` and drop that flag. It expects a fresh demo (run reset first) and the server on port 8000.

## Facts that must stay true (the report quotes them)
- The tier and pricing rules live in `ml_module/scoring.py`:
  - VERY_HIGH if predicted cost ≥ the 95th percentile;
  - HIGH if ≥ the 80th percentile or chronic probability ≥ 0.5;
  - MEDIUM if ≥ the 40th percentile;
  - loadings: LOW -5%, MEDIUM 0, HIGH +15%, VERY_HIGH +35%.
- Commission is 20% for the agent plus a 5% coordinator override. Quotes are valid for 30 days.
- Champion/challenger tolerances and the fairness gate (four-fifths ratio may not drop by more than 0.05) are in `ml_module/registry.py`.
- The MTSamples notes are linked to demo members at random, and member names are synthetic. The report discloses both.

## What is left to do before submission
1. **GitHub.** Create the repo `dbma` on the team's GitHub account (empty, no README), then push:
   ```bash
   git remote add origin https://github.com/<username>/dbma.git
   git branch -M main
   git push -u origin main
   ```
   `.gitignore` already excludes `part4_application/lake/` and `demo_batches/`, which are generated.
2. **Put the real GitHub link in the report.** Run `cd report && GITHUB_URL=https://github.com/<username>/dbma node build_report.js` (requires `npm install docx` once). This regenerates `report/chaudhuri_thuong_final-project_fa26.docx` with the link on the title page and in section 9. Commit and push again.
3. **Build the submission zip** `chaudhuri_thuong_final-project_fa26.zip`. It contains the Word report plus the code: the repository contents without `.git`, `lake/`, `demo_batches/` and `__pycache__`.
4. *(Optional)* If you run the app locally, you may retake screenshots with `scripts/screenshot_tour.py`. The report already has 17 from a clean run, so this is not required.
