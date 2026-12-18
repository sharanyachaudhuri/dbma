"""
Quote-to-Policy web application (FastAPI + SQLAlchemy ORM + Jinja2 templates).

Run:  uvicorn app.main:app --port 8000      (from part4_application/)
Every page footer shows how many SQL statements the page needed and how long
they took - the N+1-free ORM loading strategy is visible on every screenshot.
"""
from __future__ import annotations

import shutil
import time
from contextvars import ContextVar
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path

from fastapi import BackgroundTasks, Depends, FastAPI, File, Form, Request, UploadFile
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from sqlalchemy import event, func, or_, select, text
from sqlalchemy.orm import Session, load_only, selectinload

from ml_module import lake, pipeline
from . import services
from .config import LAKE_DIR
from .db import SessionLocal, engine
from .models import (Contract, ContractBenefit, Customer, DatasetVersion, HealthRiskProfile, Invoice, LoadLog,
                     ManagerContract, MedicalDocument, ModelRegistry, PipelineRun, PremiumMgmtContract, ProductPlan,
                     Quote, UnderwritingQueueRow, ContractingPartyInRole)

HERE = Path(__file__).parent
app = FastAPI(title="Quote-to-Policy - CSCI-GA 2433 Final Project")
app.mount("/static", StaticFiles(directory=HERE / "static"), name="static")
templates = Jinja2Templates(directory=HERE / "templates")
templates.env.filters["money"] = lambda v: "" if v is None else f"${Decimal(v):,.2f}"
templates.env.filters["money0"] = lambda v: "" if v is None else f"${Decimal(v):,.0f}"
LABELS = {"exercise_num": "exercise level", "smoker": "smoking", "chronic_diseases": "chronic conditions",
          "bmi": "BMI", "age": "age", "children": "dependents", "annual_income_usd": "income", "diabetes": "diabetes",
          "doctor_visits_per_year": "doctor visits", "hospitalizations_last_year": "hospital stays",
          "alcohol_consumption_per_week": "alcohol", "systolic_bp": "blood pressure (systolic)",
          "diastolic_bp": "blood pressure (diastolic)", "insurance_plan": "current coverage level"}
templates.env.filters["label"] = lambda k: LABELS.get(k, str(k).replace("_", " "))
templates.env.filters["pct"] = lambda v: "" if v is None else f"{float(v) * 100:.1f}%"

# ---------------------------------------------------- per-request SQL meter
_stats: ContextVar[dict | None] = ContextVar("sql_stats", default=None)


@event.listens_for(engine, "before_cursor_execute")
def _before(conn, cursor, statement, params, context, executemany):
    conn.info["t0"] = time.perf_counter()


@event.listens_for(engine, "after_cursor_execute")
def _after(conn, cursor, statement, params, context, executemany):
    st = _stats.get()
    if st is not None:
        st["n"] += 1
        st["ms"] += (time.perf_counter() - conn.info.get("t0", time.perf_counter())) * 1000


@app.middleware("http")
async def sql_meter(request: Request, call_next):
    token = _stats.set({"n": 0, "ms": 0.0})
    request.state.sql = _stats.get()
    try:
        return await call_next(request)
    finally:
        _stats.reset(token)


def get_db():
    s = SessionLocal()
    try:
        yield s
        s.commit()
    except Exception:
        s.rollback()
        raise
    finally:
        s.close()


def render(request: Request, name: str, **ctx):
    return templates.TemplateResponse(request, name, {"sql": request.state.sql, "today": date.today(), **ctx})


def back(url: str, msg: str = "", kind: str = "ok"):
    sep = "&" if "?" in url else "?"
    return RedirectResponse(f"{url}{sep}msg={msg}&kind={kind}" if msg else url, status_code=303)


# ------------------------------------------------------------- dashboard
@app.get("/", response_class=HTMLResponse)
def dashboard(request: Request, db: Session = Depends(get_db)):
    counts = dict(db.execute(select(Quote.status, func.count()).group_by(Quote.status)).all())
    kpi = {"customers": db.scalar(select(func.count()).select_from(Customer)),
           "policies": db.scalar(select(func.count()).select_from(Contract).where(Contract.in_force)),
           "notes": db.scalar(select(func.count()).select_from(MedicalDocument)),
           "premium": db.scalar(select(func.sum(Quote.quoted_annual_premium)).where(Quote.status == "BOUND")) or 0}
    models = db.scalars(select(ModelRegistry).where(ModelRegistry.is_active).order_by(ModelRegistry.model_name)).all()
    last_run = db.scalar(select(PipelineRun).order_by(PipelineRun.run_id.desc()).limit(1))
    recent = db.scalars(select(Quote).options(selectinload(Quote.customer).load_only(Customer.first_name, Customer.last_name))
                        .order_by(Quote.quote_id.desc()).limit(8)).all()
    tiers = dict(db.execute(text("SELECT risktier, count(*) FROM analytics.mv_customer_risk_snapshot "
                                 "WHERE risktier IS NOT NULL GROUP BY 1")).all())
    return render(request, "dashboard.html", counts=counts, kpi=kpi, models=models, last_run=last_run, recent=recent,
                  tiers=tiers)


# ------------------------------------------------------------- customers
@app.get("/customers", response_class=HTMLResponse)
def customers(request: Request, q: str = "", after: int = 0, db: Session = Depends(get_db)):
    stmt = select(Customer).options(load_only(Customer.customer_id, Customer.first_name, Customer.last_name,
                                              Customer.dob, Customer.gender, Customer.legacy_id))
    q = " ".join(q.split())   # trim and collapse inner spaces, so "  Ashley   King " finds Ashley King
    if q.isdigit():
        stmt = stmt.where(Customer.customer_id == int(q))
    elif q:   # case-insensitive ILIKE '%x%'; the last-name match is served by the trigram GIN index ix_customer_lastname_trgm
        like = f"%{q}%"
        full_name = func.concat_ws(" ", Customer.first_name, Customer.last_name)   # concat_ws skips a NULL first name
        stmt = stmt.where(or_(Customer.last_name.ilike(like), Customer.first_name.ilike(like),
                              full_name.ilike(like), Customer.legacy_id.ilike(like)))
    # keyset pagination: WHERE id > last_seen ORDER BY id LIMIT 25 (constant cost, unlike OFFSET)
    rows = db.scalars(stmt.where(Customer.customer_id > after).order_by(Customer.customer_id).limit(25)).all()
    return render(request, "customers.html", rows=rows, q=q, next_after=rows[-1].customer_id if len(rows) == 25 else None)


@app.get("/customers/new", response_class=HTMLResponse)
def customer_new(request: Request):
    return render(request, "customer_new.html")


@app.post("/customers/new")
def customer_create(first_name: str = Form(...), last_name: str = Form(...), dob: date = Form(...),
                    gender: str = Form(...), email: str = Form(""), address1: str = Form(...), city: str = Form(...),
                    state: str = Form(...), zip_code: str = Form(...), db: Session = Depends(get_db)):
    try:
        c = services.register_customer(db, first_name=first_name, last_name=last_name, dob=dob, gender=gender,
                                       email=email, address1=address1, city=city, state=state, zip_code=zip_code)
    except services.WorkflowError as e:
        return back("/customers/new", str(e), "err")
    return back(f"/quotes/new?customer_id={c.customer_id}", f"Customer #{c.customer_id} registered - now get a quote")


@app.get("/customers/{cid}", response_class=HTMLResponse)
def customer_detail(cid: int, request: Request, db: Session = Depends(get_db)):
    # One query per relationship (selectinload), never one per row: 7 statements for the whole 360 view
    c = db.scalars(select(Customer).where(Customer.customer_id == cid).options(
        selectinload(Customer.addresses),
        selectinload(Customer.assessments),
        selectinload(Customer.quotes).selectinload(Quote.riders),
        selectinload(Customer.risk_scores),
        selectinload(Customer.notes).load_only(MedicalDocument.document_id, MedicalDocument.specialty,
                                               MedicalDocument.title, MedicalDocument.risk_terms,
                                               MedicalDocument.document_date, MedicalDocument.customer_id),
        selectinload(Customer.party_roles).selectinload(ContractingPartyInRole.contract))).one_or_none()
    if c is None:
        return back("/customers", "Customer not found", "err")
    policies = {(p.contract.line_of_business, p.contract.series_name, p.contract.plan_name, p.contract.contract_number):
                p.contract for p in c.party_roles}
    return render(request, "customer_detail.html", c=c, policies=list(policies.values()))


# ----------------------------------------------------------------- quotes
@app.get("/quotes/new", response_class=HTMLResponse)
def quote_new(request: Request, customer_id: int, db: Session = Depends(get_db)):
    c = db.scalars(select(Customer).where(Customer.customer_id == customer_id)
                   .options(selectinload(Customer.assessments))).one_or_none()
    if c is None:
        return back("/customers", "Customer not found", "err")
    plans = db.scalars(select(ProductPlan).options(selectinload(ProductPlan.riders))
                       .order_by(ProductPlan.line_of_business, ProductPlan.series_name, ProductPlan.plan_name)).all()
    agents = db.scalars(select(ManagerContract).where(ManagerContract.role == "AGENT")).all()
    return render(request, "quote_new.html", c=c, h=c.assessments[0] if c.assessments else None, plans=plans, agents=agents)


@app.post("/quotes/new")
async def quote_create(request: Request, db: Session = Depends(get_db)):
    f = await request.form()
    lob, ser, plan = f["plan"].split("|")
    answers = {"bmi": Decimal(f["bmi"]), "smoker_status": f["smoker_status"], "exercise_level": f["exercise_level"],
               "alcohol_per_week": Decimal(f["alcohol_per_week"]), "sleep_hours": Decimal(f["sleep_hours"]),
               "stress_level": Decimal(f["stress_level"]), "systolic_bp": int(f["systolic_bp"]),
               "diastolic_bp": int(f["diastolic_bp"]), "cholesterol": int(f["cholesterol"]),
               "diabetes": f.get("diabetes") == "on", "chronic_disease_count": int(f["chronic_disease_count"]),
               "doctor_visits": int(f["doctor_visits"]), "hospitalizations": int(f["hospitalizations"]),
               "annual_income": Decimal(f["annual_income"]), "occupation": f["occupation"],
               "marital_status": f["marital_status"], "dependents": int(f["dependents"]), "region": f["region"],
               "coverage_level": f["coverage_level"]}
    try:
        q = services.create_quote(db, int(f["customer_id"]), (lob, ser, plan), f.getlist("riders"), answers,
                                  int(f["agent"]) if f.get("agent") else None)
    except services.WorkflowError as e:
        return back(f"/quotes/new?customer_id={f['customer_id']}", str(e), "err")
    msg = "Quote priced" if q.status == "PRICED" else "Quote referred to an underwriter"
    return back(f"/quotes/{q.quote_id}/{q.quote_date}", msg, "ok" if q.status == "PRICED" else "warn")


def _quote(db, qid: int, qdate: date) -> Quote | None:
    # the partition key (QuoteDate) is part of the lookup, so only one monthly partition is read
    return db.scalars(select(Quote).where(Quote.quote_id == qid, Quote.quote_date == qdate)
                      .options(selectinload(Quote.customer), selectinload(Quote.riders), selectinload(Quote.plan))
                      ).one_or_none()


@app.get("/quotes/{qid}/{qdate}", response_class=HTMLResponse)
def quote_detail(qid: int, qdate: date, request: Request, db: Session = Depends(get_db)):
    q = _quote(db, qid, qdate)
    if q is None:
        return back("/", "Quote not found", "err")
    return render(request, "quote_detail.html", q=q)


@app.post("/quotes/{qid}/{qdate}/accept")
def quote_accept(qid: int, qdate: date, db: Session = Depends(get_db)):
    q = _quote(db, qid, qdate)
    try:
        services.accept_quote(db, q)
    except services.WorkflowError as e:
        return back(f"/quotes/{qid}/{qdate}", str(e), "err")
    return back(f"/quotes/{qid}/{qdate}", "Quote accepted and application signed")


@app.post("/quotes/{qid}/{qdate}/issue")
def quote_issue(qid: int, qdate: date, db: Session = Depends(get_db)):
    q = _quote(db, qid, qdate)
    try:
        c = services.issue_policy(db, q)
    except services.WorkflowError as e:
        return back(f"/quotes/{qid}/{qdate}", str(e), "err")
    return back(f"/policies/{c.line_of_business}/{c.series_name}/{c.plan_name}/{c.contract_number}",
                f"Policy {c.contract_number} issued, first invoice created")


# ----------------------------------------------------------- underwriting
@app.get("/underwriting", response_class=HTMLResponse)
def uw_queue(request: Request, db: Session = Depends(get_db)):
    # denormalized read model: ONE indexed read of a materialized view instead of a 5-table join per row
    rows = db.scalars(select(UnderwritingQueueRow).order_by(UnderwritingQueueRow.quote_date,
                                                            UnderwritingQueueRow.quote_id)).all()
    return render(request, "uw_queue.html", rows=rows)


@app.get("/underwriting/{qid}/{qdate}", response_class=HTMLResponse)
def uw_detail(qid: int, qdate: date, request: Request, db: Session = Depends(get_db)):
    q = db.scalars(select(Quote).where(Quote.quote_id == qid, Quote.quote_date == qdate).options(
        selectinload(Quote.customer).selectinload(Customer.assessments),
        selectinload(Quote.customer).selectinload(Customer.notes), selectinload(Quote.riders))).one_or_none()
    if q is None:
        return back("/underwriting", "Quote not found", "err")
    notes = []
    for n in q.customer.notes[:6]:          # note text lives in the lake; the database holds only the path
        p = Path(LAKE_DIR) / n.data_lake_path
        notes.append((n, p.read_text(encoding="utf-8")[:700] if p.exists() else "(text not available)"))
    return render(request, "uw_detail.html", q=q, h=q.customer.assessments[0] if q.customer.assessments else None,
                  notes=notes)


@app.post("/underwriting/{qid}/{qdate}")
def uw_decide(qid: int, qdate: date, decision: str = Form(...), loading: str = Form(""), note: str = Form(""),
              db: Session = Depends(get_db)):
    q = _quote(db, qid, qdate)
    try:
        services.underwrite(db, q, decision == "approve", Decimal(loading) if loading else None, note)
    except services.WorkflowError as e:
        return back(f"/underwriting/{qid}/{qdate}", str(e), "err")
    return back("/underwriting", f"Quote #{qid} {'approved' if decision == 'approve' else 'declined'}")


# --------------------------------------------------------------- policies
@app.get("/policies/{lob}/{ser}/{plan}/{number}", response_class=HTMLResponse)
def policy_detail(lob: str, ser: str, plan: str, number: str, request: Request, db: Session = Depends(get_db)):
    c = db.scalars(select(Contract).where(Contract.line_of_business == lob, Contract.series_name == ser,
                                          Contract.plan_name == plan, Contract.contract_number == number).options(
        selectinload(Contract.parties).selectinload(ContractingPartyInRole.customer),
        selectinload(Contract.benefits).selectinload(ContractBenefit.premiums))).one_or_none()
    if c is None:
        return back("/", "Policy not found", "err")
    owner = next((p.customer for p in c.parties if p.role == "OWNER"), None)
    invoices = db.scalars(select(Invoice).where(Invoice.customer_id == owner.customer_id)
                          .options(selectinload(Invoice.lines))).all() if owner else []
    commissions = db.execute(select(PremiumMgmtContract, ManagerContract.sit_code, ManagerContract.role)
                             .join(ManagerContract, ManagerContract.manager_contract_id == PremiumMgmtContract.manager_contract_id)
                             .where(PremiumMgmtContract.contract_number == number)).all()
    return render(request, "policy_detail.html", c=c, owner=owner,
                  invoices=[i for i in invoices if any(l.contract_number == number for l in i.lines)],
                  commissions=commissions)


# ------------------------------------------------------- ML pipeline admin
@app.get("/admin/pipeline", response_class=HTMLResponse)
def admin_pipeline(request: Request, db: Session = Depends(get_db)):
    models = db.scalars(select(ModelRegistry).order_by(ModelRegistry.model_name, ModelRegistry.trained_at.desc())).all()
    runs = db.scalars(select(PipelineRun).order_by(PipelineRun.run_id.desc()).limit(10)).all()
    versions = db.scalars(select(DatasetVersion).order_by(DatasetVersion.landed_at.desc()).limit(10)).all()
    loads = db.scalars(select(LoadLog).order_by(LoadLog.load_id.desc()).limit(8)).all()
    pending = {k: [p.name for p in v] for k, v in lake.pending_files().items()}
    return render(request, "admin_pipeline.html", models=models, runs=runs, versions=versions, loads=loads,
                  pending=pending)


@app.post("/admin/pipeline/upload")
def admin_upload(background: BackgroundTasks, dataset: str = Form(...), file: UploadFile = File(...)):
    if dataset not in lake.DATASETS or not file.filename.endswith(".csv"):
        return back("/admin/pipeline", "Choose a dataset and a .csv file", "err")
    lake.ensure_layout()
    dest = Path(LAKE_DIR) / "landing" / dataset / Path(file.filename).name
    with open(dest, "wb") as out:
        shutil.copyfileobj(file.file, out)
    background.add_task(pipeline.run, "FILE_WATCH")     # the upload itself triggers ingestion + re-training
    return back("/admin/pipeline", f"{file.filename} landed in {dataset}; pipeline started in the background")


@app.post("/admin/pipeline/run")
def admin_run(background: BackgroundTasks):
    background.add_task(pipeline.run, "MANUAL")
    return back("/admin/pipeline", "Pipeline run started")


@app.post("/admin/expire")
def admin_expire(db: Session = Depends(get_db)):
    n = services.expire_stale_quotes(db)
    return back("/", f"{n} stale quotes expired")
