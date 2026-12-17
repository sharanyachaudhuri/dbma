"""Measures the query and ORM optimizations used by the app (before vs after).
Each measurement is the median of several runs; write tests run inside a transaction
that is rolled back, so the database is unchanged.

    PGHOST=/tmp PGPORT=5433 PGUSER=postgres python scripts/benchmarks.py
Writes docs/benchmarks.json and docs/benchmarks.md
"""
import json
import statistics
import sys
import time
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from sqlalchemy import select, text, insert, func
from sqlalchemy.orm import lazyload, selectinload, load_only

from app.db import SessionLocal, engine, QueryCounter
from app import models as m

REPEAT = 7
results = []


def median_run(fn, repeat=REPEAT):
    times, counts = [], []
    for _ in range(repeat):
        with QueryCounter() as qc:
            t = time.perf_counter()
            fn()
            times.append((time.perf_counter() - t) * 1000)
        counts.append(qc.count)
    return statistics.median(times), int(statistics.median(counts))


def record(area, before_label, before, after_label, after, note):
    (bt, bq), (at, aq) = before, after
    results.append(dict(area=area, before=before_label, before_ms=round(bt, 1), before_queries=bq,
                        after=after_label, after_ms=round(at, 1), after_queries=aq,
                        speedup=round(bt / at, 1) if at else None, note=note))
    print(f"{area:38s} {bt:8.1f} ms /{bq:4d} q  ->  {at:8.1f} ms /{aq:4d} q   x{bt / at:5.1f}")


# 1. N+1 vs eager loading (customer list with assessments, scores and quotes)
def n_plus_one():
    with SessionLocal() as s:
        cs = s.scalars(select(m.Customer).options(lazyload(m.Customer.assessments), lazyload(m.Customer.risk_scores),
                                                  lazyload(m.Customer.quotes))
                       .order_by(m.Customer.customer_id).limit(200)).all()
        return sum(len(c.assessments) + len(c.risk_scores) + len(c.quotes) for c in cs)


def eager():
    with SessionLocal() as s:
        cs = s.scalars(select(m.Customer).options(selectinload(m.Customer.assessments),
                                                  selectinload(m.Customer.risk_scores), selectinload(m.Customer.quotes))
                       .order_by(m.Customer.customer_id).limit(200)).all()
        return sum(len(c.assessments) + len(c.risk_scores) + len(c.quotes) for c in cs)


assert n_plus_one() == eager()
record("ORM loading: 200 customers + 3 relations", "lazy (N+1)", median_run(n_plus_one),
       "selectinload", median_run(eager),
       "selectinload issues one IN (...) query per relationship; models use lazy='raise' so N+1 cannot slip back in")


# 3. Keyset vs OFFSET pagination (deep page)
def offset_page():
    with SessionLocal() as s:
        return s.execute(text("SELECT customerid, custfirstname, custlastname FROM edm.customer ORDER BY customerid "
                              "OFFSET 7000 LIMIT 25")).all()


def keyset_page():
    with SessionLocal() as s:
        return s.execute(text("SELECT customerid, custfirstname, custlastname FROM edm.customer WHERE customerid > 7000 "
                              "ORDER BY customerid LIMIT 25")).all()


assert [r[0] for r in offset_page()] == [r[0] for r in keyset_page()]
record("Pagination: page at row 7,000", "OFFSET 7000", median_run(offset_page, 15),
       "keyset (id > last)", median_run(keyset_page, 15), "keyset reads 25 index entries instead of 7,025")


# 4. Denormalization: underwriting queue MV vs the live join it replaces.
#    Measured with a realistic backlog: every HIGH/VERY_HIGH customer gets a referred quote
#    inside one transaction that is rolled back afterwards.
LIVE_QUEUE = """
SELECT q.quoteid, q.quotedate, c.customerid, c.custfirstname || ' ' || c.custlastname AS customername,
       date_part('year', age(c.custdob))::int AS age, q.planname, q.quotedannualpremium, q.predictedannualcost,
       q.chronicriskprobability, q.risktier, h.bmi, h.smokerstatus, h.chronicdiseasecount,
       (SELECT count(*) FROM health.unstructured_medical_document d WHERE d.customerid = c.customerid) AS notecount,
       (SELECT array_agg(DISTINCT t) FROM health.unstructured_medical_document d, unnest(d.nlpriskterms) t
         WHERE d.customerid = c.customerid) AS noteriskterms
FROM quote.quote q JOIN edm.customer c ON c.customerid = q.customerid
LEFT JOIN LATERAL (SELECT * FROM health.health_risk_profile h WHERE h.customerid = c.customerid
                   ORDER BY h.assessmentdate DESC LIMIT 1) h ON true
WHERE q.quotestatus = 'REFERRED' ORDER BY q.quotedate, q.quoteid"""
MV_QUEUE = "SELECT * FROM analytics.mv_underwriting_queue ORDER BY quotedate, quoteid"


def timed(conn, sql, repeat=11):
    ts = []
    for _ in range(repeat):
        t = time.perf_counter(); rows = conn.execute(text(sql)).all(); ts.append((time.perf_counter() - t) * 1000)
    return statistics.median(ts), 1, len(rows)


with engine.connect() as c:
    tr = c.begin()
    c.execute(text("""INSERT INTO quote.quote (customerid, lineofbusiness, seriesname, planname, quotestatus,
               basepremium, riskloadingpct, quotedannualpremium, predictedannualcost, risktier, chronicriskprobability,
               underwritingdecision, expirydate)
        SELECT r.customerid, 'AH', 'CriticalIllness', 'CI-25K', 'REFERRED', 760, 15, 874, r.predictedannualcostusd,
               r.risktier, r.chronicriskprobability, 'REFER', CURRENT_DATE + 30
        FROM (SELECT DISTINCT ON (customerid) * FROM ml.customer_risk_score ORDER BY customerid, scoredate DESC) r
        WHERE r.risktier IN ('HIGH', 'VERY_HIGH')"""))
    c.execute(text("REFRESH MATERIALIZED VIEW analytics.mv_underwriting_queue"))
    lt, _, ln = timed(c, LIVE_QUEUE); mt, _, mn = timed(c, MV_QUEUE)
    assert ln == mn, (ln, mn)
    t = time.perf_counter(); c.execute(text("REFRESH MATERIALIZED VIEW analytics.mv_underwriting_queue"))
    refresh_ms = (time.perf_counter() - t) * 1000
    tr.rollback()
record(f"Underwriting queue ({ln:,} referred quotes)", "live join + 2 subqueries", (lt, 1),
       "materialized view", (mt, 1),
       f"read on every page view; refresh ({refresh_ms:.0f} ms) runs only on referral/decision")


# 5. Dashboard risk-tier counts: aggregate on the fly vs Part III snapshot MV
def tiers_live():
    with SessionLocal() as s:
        return s.execute(text("""SELECT risktier, count(*) FROM (SELECT DISTINCT ON (customerid) customerid, risktier
               FROM ml.customer_risk_score ORDER BY customerid, scoredate DESC) x GROUP BY 1""")).all()


def tiers_mv():
    with SessionLocal() as s:
        return s.execute(text("SELECT risktier, count(*) FROM analytics.mv_customer_risk_snapshot GROUP BY 1")).all()


record("Dashboard: risk tiers of all customers", "DISTINCT ON over scores", median_run(tiers_live),
       "mv_customer_risk_snapshot", median_run(tiers_mv), "pre-computed latest score per customer")


# 6. Bulk insert vs per-row ORM inserts (2,000 health assessments, rolled back)
def assessment_rows(n=2000):
    with SessionLocal() as s:
        ids = s.scalars(select(m.Customer.customer_id).order_by(m.Customer.customer_id).limit(n)).all()
    return [dict(customer_id=i, assessment_date=date(2030, 1, 1), bmi=25, smoker_status="NEVER",
                 exercise_level="MODERATE", data_source="BENCH") for i in ids]


ROWS = assessment_rows()


def per_row():
    with SessionLocal() as s:
        for r in ROWS:
            s.add(m.HealthRiskProfile(**r))
            s.flush()
        s.rollback()


def bulk():
    with SessionLocal() as s:
        s.execute(insert(m.HealthRiskProfile), ROWS)
        s.rollback()


record("Write 2,000 assessments", "session.add + flush per row", median_run(per_row, 3),
       "bulk insert(executemany)", median_run(bulk, 3), "psycopg3 pipelines the batch: one round trip per chunk")


# EXPLAIN plans of the main application queries
PLANS = {
    "customer_search": "SELECT customerid, custfirstname, custlastname FROM edm.customer WHERE custlastname ILIKE '%ilson%' ORDER BY customerid LIMIT 25",
    "latest_assessment": "SELECT * FROM health.health_risk_profile WHERE customerid = 3719 ORDER BY assessmentdate DESC LIMIT 1",
    "keyset_page": "SELECT customerid FROM edm.customer WHERE customerid > 7000 ORDER BY customerid LIMIT 25",
    "quote_by_key": "SELECT * FROM quote.quote WHERE quoteid = 2 AND quotedate = CURRENT_DATE",
    "uw_queue_mv": "SELECT * FROM analytics.mv_underwriting_queue ORDER BY quotedate, quoteid",
}
plans = {}
with engine.connect() as c:
    for k, q in PLANS.items():
        plans[k] = [r[0] for r in c.execute(text("EXPLAIN (ANALYZE, COSTS OFF, TIMING OFF, SUMMARY ON) " + q))]

out = ROOT / "docs"
(out / "benchmarks.json").write_text(json.dumps(dict(results=results, plans=plans), indent=2))
md = ["| Area | Before | ms | SQL | After | ms | SQL | Speed-up |", "|---|---|---:|---:|---|---:|---:|---:|"]
md += [f"| {r['area']} | {r['before']} | {r['before_ms']} | {r['before_queries']} | {r['after']} | {r['after_ms']} | "
       f"{r['after_queries']} | x{r['speedup']} |" for r in results]
md.append("")
for k, v in plans.items():
    md += [f"### {k}", "```", *v, "```"]
(out / "benchmarks.md").write_text("\n".join(md))
print("\n".join(f"--- {k}\n" + "\n".join(v) for k, v in plans.items()))
