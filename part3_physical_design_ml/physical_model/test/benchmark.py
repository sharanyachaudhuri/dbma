"""
benchmark.py - measures each physical-design choice WITH and WITHOUT it.
Method: same query, same data; the "without" run disables the feature
with planner settings (index scans off / partition pruning off) or runs
the base query instead of the materialized view. Median of 5 runs of
EXPLAIN (ANALYZE, BUFFERS). Output: benchmark_results.md + plans/*.txt
Usage: python3 benchmark.py "host=/tmp port=5433 dbname=insurance_eda user=postgres"
"""
import json, os, statistics, subprocess, sys

DSN = sys.argv[1] if len(sys.argv) > 1 else "host=/tmp port=5433 dbname=insurance_eda user=postgres"
HERE = os.path.dirname(os.path.abspath(__file__))
os.makedirs(f"{HERE}/plans", exist_ok=True)
NOIDX = "SET enable_indexscan=off; SET enable_bitmapscan=off; SET enable_indexonlyscan=off;"
NOPRUNE = "SET enable_partition_pruning=off;"
SP = "SET search_path=edm,health,quote,ml,analytics,ops,public; SET max_parallel_workers_per_gather=0;"

MV1_BASE = """
WITH latest AS (SELECT DISTINCT ON (CustomerID) * FROM health.Health_Risk_Profile ORDER BY CustomerID, AssessmentDate DESC),
bench AS (SELECT GeoID, max(DataValue) FILTER (WHERE MeasureID='DIABETES') d, max(DataValue) FILTER (WHERE MeasureID='CHD') c
          FROM health.Regional_Health_Benchmark WHERE DataValueType='CRUDE'
          AND Year=(SELECT max(Year) FROM health.Regional_Health_Benchmark) GROUP BY GeoID)
SELECT l.CustomerID, l.BMI, l.SmokerStatus, b.d, b.c FROM latest l JOIN edm.Customer c USING (CustomerID)
LEFT JOIN bench b ON b.GeoID=l.GeoID WHERE l.CustomerID = 1234"""
MV2_BASE = """
SELECT g.StateAbbr, b.MeasureID, b.Year, round(sum(b.DataValue*g.TotalPop18Plus)/nullif(sum(g.TotalPop18Plus),0),2)
FROM health.Regional_Health_Benchmark b JOIN health.Health_Geography g ON g.GeoID=b.GeoID AND g.GeoLevel='COUNTY'
WHERE b.DataValueType='CRUDE' AND b.MeasureID='DIABETES' GROUP BY 1,2,3"""

TESTS = [
 ("Q1", "Latest health assessment of one customer (quote pricing)", "B-tree (CustomerID, AssessmentDate DESC) INCLUDE + clustering",
  "SELECT CustomerID, AssessmentDate, BMI, SmokerStatus, ChronicDiseaseCount, AnnualMedicalCostUSD FROM health.Health_Risk_Profile WHERE CustomerID = 1234 ORDER BY AssessmentDate DESC LIMIT 1",
  NOIDX, None),
 ("Q2", "All policies where a customer is the insured", "Covering index on ContractingPartyInRole(CustomerID, Role)",
  "SELECT LineOfBusiness, PlanName, ContractNumber FROM edm.ContractingPartyInRole WHERE CustomerID = 4321 AND Role = 'INSURED'",
  NOIDX, None),
 ("Q3", "Invoices + lines of one billing account (billing screen)", "Hash partitioning (8) on BillingAccountID",
  "SELECT i.InvoiceNumber, i.DueDate, sum(d.PremiumSubTotal) FROM edm.Invoice i JOIN edm.InvoiceDetail d USING (BillingAccountID, InvoiceNumber) WHERE i.BillingAccountID = 777 GROUP BY 1,2",
  NOPRUNE, None),
 ("Q4", "2025 assessments with 2+ chronic diseases (risk report)", "Range partitioning by AssessmentDate",
  "SELECT count(*), avg(AnnualMedicalCostUSD) FROM health.Health_Risk_Profile WHERE AssessmentDate >= '2025-01-01' AND AssessmentDate < '2026-01-01' AND ChronicDiseaseCount >= 2",
  NOPRUNE, None),
 ("Q5", "Customer risk snapshot with regional benchmark", "Materialized view mv_customer_risk_snapshot",
  "SELECT * FROM analytics.mv_customer_risk_snapshot WHERE CustomerID = 1234", None, MV1_BASE),
 ("Q6", "State-level diabetes rates for Power BI map", "Materialized view mv_regional_risk_summary",
  "SELECT * FROM analytics.mv_regional_risk_summary WHERE MeasureID = 'DIABETES'", None, MV2_BASE),
 ("Q7", "Clinical notes search: 'Cardiovascular'", "GIN index on generated tsvector",
  "SELECT DocumentID, DocumentTitle FROM health.Unstructured_Medical_Document WHERE SearchVector @@ to_tsquery('english','cardiovascular')",
  NOIDX, None),
 ("Q8", "Open quotes expiring in the next 7 days", "Partial index on open quotes",
  "SELECT QuoteID, CustomerID, ExpiryDate FROM quote.Quote WHERE QuoteStatus IN ('PRICED','REFERRED','ACCEPTED') AND ExpiryDate BETWEEN '2026-12-02' AND '2026-12-09'",
  NOIDX, None),
 ("Q9", "Unpaid invoices past due (dunning job)", "Partial index Invoice(DueDate) WHERE PaidDate IS NULL",
  "SELECT BillingAccountID, InvoiceNumber, DueDate FROM edm.Invoice WHERE PaidDate IS NULL AND DueDate < '2025-12-01'",
  NOIDX, None),
]

def run(sql, pre=""):
    q = f"{SP} {pre} EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) {sql};"
    out = subprocess.run(["psql", DSN, "-AtX", "-c", q], capture_output=True, text=True, check=True).stdout
    js = json.loads(out[out.index("["):])[0]
    return js["Execution Time"], js

def summarize(node, acc=None):
    acc = acc if acc is not None else []
    acc.append(node["Node Type"] + (f" on {node.get('Relation Name')}" if node.get("Relation Name") else ""))
    for c in node.get("Plans", []): summarize(c, acc)
    return acc

rows = []
for tid, desc, feat, sql, pre_without, base_sql in TESTS:
    for _ in range(2): run(sql)                     # warm cache
    with_t = [run(sql)[0] for _ in range(5)]
    _, plan_with = run(sql)
    if base_sql:
        without_t = [run(base_sql)[0] for _ in range(5)]; _, plan_wo = run(base_sql)
    else:
        without_t = [run(sql, pre_without)[0] for _ in range(5)]; _, plan_wo = run(sql, pre_without)
    w, wo = statistics.median(with_t), statistics.median(without_t)
    bw = plan_with["Plan"].get("Shared Hit Blocks", 0) + plan_with["Plan"].get("Shared Read Blocks", 0)
    bwo = plan_wo["Plan"].get("Shared Hit Blocks", 0) + plan_wo["Plan"].get("Shared Read Blocks", 0)
    rows.append((tid, desc, feat, wo, w, wo / max(w, 1e-3), bwo, bw))
    with open(f"{HERE}/plans/{tid}.txt", "w") as f:
        f.write(f"{tid}: {desc}\nFeature: {feat}\n\nWITH feature ({w:.3f} ms median):\n  " + "\n  ".join(summarize(plan_with["Plan"])) +
                f"\n\nWITHOUT feature ({wo:.3f} ms median):\n  " + "\n  ".join(summarize(plan_wo["Plan"])) + "\n")
    print(f"{tid} without={wo:8.2f} ms  with={w:7.3f} ms  x{wo/max(w,1e-3):7.1f}  pages {bwo}->{bw}")

with open(f"{HERE}/benchmark_results.md", "w") as f:
    f.write("| # | Query | Physical design feature | Without (ms) | With (ms) | Speed-up | Pages read without -> with |\n|---|---|---|---|---|---|---|\n")
    for r in rows:
        f.write(f"| {r[0]} | {r[1]} | {r[2]} | {r[3]:.2f} | {r[4]:.3f} | {(f"{r[5]:.1f}" if r[5] < 10 else f"{r[5]:.0f}")}x | {r[6]:,} -> {r[7]:,} |\n")
