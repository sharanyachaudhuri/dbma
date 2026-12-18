"""End-to-end workflow tests: they drive the web app exactly as a user would
(customer -> questionnaire -> ML-priced quote -> underwriting -> accept -> policy).

Run against the demo database built by scripts/reset_demo.sh:
    PGHOST=/tmp PGPORT=5433 PGUSER=postgres python -m pytest -q tests
"""
import random
import re
from datetime import date

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, func

from app.main import app
from app.db import SessionLocal
from app import models as m

client = TestClient(app)
RUN = random.randint(10_000, 99_999)          # unique names, so tests can be re-run


def follow(r):
    assert r.status_code == 303, r.text[:400]
    return r.headers["location"]


def new_customer(first, last, dob="1980-05-17", gender="F"):
    r = client.post("/customers/new", data=dict(first_name=first, last_name=last, dob=dob, gender=gender,
                    email=f"{first}.{last}@example.org".lower(), address1="1 Main St", city="New York",
                    state="NY", zip_code="10003"), follow_redirects=False)
    loc = follow(r)
    return int(re.search(r"customer_id=(\d+)", loc).group(1))


HEALTHY = dict(bmi=23.5, smoker_status="NEVER", exercise_level="HIGH", alcohol_per_week=1, systolic_bp=116,
               diastolic_bp=74, cholesterol=170, sleep_hours=7.5, stress_level=3, chronic_disease_count=0,
               doctor_visits=1, hospitalizations=0, annual_income=85000, occupation="Engineer",
               marital_status="Married", dependents=1, region="Northeast", coverage_level="Standard")
RISKY = dict(HEALTHY, bmi=38.0, smoker_status="CURRENT", exercise_level="LOW", alcohol_per_week=14,
             systolic_bp=162, diastolic_bp=98, cholesterol=265, stress_level=9, chronic_disease_count=3,
             doctor_visits=12, hospitalizations=3, diabetes="on", coverage_level="Basic")


def quote(cid, answers, plan="AH|CriticalIllness|CI-25K", riders=("CI-Cancer",)):
    data = dict(answers, customer_id=cid, plan=plan, agent="2")
    data["riders"] = list(riders)
    loc = follow(client.post("/quotes/new", data=data, follow_redirects=False))
    m_ = re.search(r"/quotes/(\d+)/([\d-]+)", loc)
    assert m_, loc
    return int(m_.group(1)), m_.group(2)


def get_quote(qid):
    with SessionLocal() as s:
        return s.scalars(select(m.Quote).where(m.Quote.quote_id == qid)).one()


def test_pages_render():
    for url in ["/", "/customers", "/customers?q=king", "/underwriting", "/admin/pipeline", "/customers/new"]:
        assert client.get(url).status_code == 200, url


def test_duplicate_customer_is_rejected():
    new_customer("Dup", f"Tester{RUN}")
    r = client.post("/customers/new", data=dict(first_name="Dup", last_name=f"Tester{RUN}", dob="1980-05-17",
                    gender="F", address1="x", city="x", state="NY", zip_code="1"), follow_redirects=False)
    assert "kind=err" in follow(r)


def test_auto_approved_quote_to_policy():
    cid = new_customer("Hana", f"Healthy{RUN}", dob="1994-03-02")
    qid, qd = quote(cid, HEALTHY)
    q = get_quote(qid)
    assert q.status == "PRICED" and q.underwriting_decision == "AUTO_APPROVE"
    assert q.risk_tier in ("LOW", "MEDIUM")
    assert q.top_factors and q.top_factors["cost_drivers"], "explanation stored with the quote"
    assert client.get(f"/quotes/{qid}/{qd}").status_code == 200

    follow(client.post(f"/quotes/{qid}/{qd}/accept", follow_redirects=False))
    assert get_quote(qid).status == "ACCEPTED"
    loc = follow(client.post(f"/quotes/{qid}/{qd}/issue", follow_redirects=False))
    assert loc.startswith("/policies/")
    assert client.get(loc).status_code == 200

    q = get_quote(qid)
    assert q.status == "BOUND" and q.contract_number
    with SessionLocal() as s:
        c = s.scalars(select(m.Contract).where(m.Contract.contract_number == q.contract_number)).one()
        roles = set(s.scalars(select(m.ContractingPartyInRole.role)
                              .where(m.ContractingPartyInRole.contract_number == c.contract_number)))
        assert roles == {"OWNER", "PAYER", "INSURED"}
        n_benefits = s.scalar(select(func.count()).select_from(m.ContractBenefit)
                              .where(m.ContractBenefit.contract_number == c.contract_number))
        assert n_benefits == 2                                  # BASE + chosen rider
        n_comm = s.scalar(select(func.count()).select_from(m.PremiumMgmtContract)
                          .where(m.PremiumMgmtContract.contract_number == c.contract_number))
        assert n_comm >= 2                                      # agent + coordinator override
        # annual premium on the contract equals the quoted premium (to the cent)
        total = s.scalar(select(func.sum(m.ContractPremium.annualized_premium))
                         .where(m.ContractPremium.contract_number == c.contract_number))
        assert abs(float(total) - float(q.quoted_annual_premium)) < 0.05


def test_referred_quote_goes_through_underwriting():
    cid = new_customer("Ravi", f"Risky{RUN}", dob="1961-08-11", gender="M")
    qid, qd = quote(cid, RISKY)
    q = get_quote(qid)
    assert q.status == "REFERRED" and q.risk_tier in ("HIGH", "VERY_HIGH")
    queue = client.get("/underwriting").text
    assert f"/underwriting/{qid}/{qd}" in queue                 # MV refreshed on referral

    # a referred quote cannot be accepted before a decision
    assert "kind=err" in follow(client.post(f"/quotes/{qid}/{qd}/accept", follow_redirects=False))

    assert client.get(f"/underwriting/{qid}/{qd}").status_code == 200
    follow(client.post(f"/underwriting/{qid}/{qd}", data=dict(decision="approve", loading="50",
                       note="Controlled hypertension, accepted with 50% loading"), follow_redirects=False))
    q = get_quote(qid)
    assert q.status == "PRICED" and float(q.risk_loading_pct) == 50
    assert abs(float(q.quoted_annual_premium) - float(q.base_premium) * 1.5) < 0.05
    assert f"/underwriting/{qid}/{qd}" not in client.get("/underwriting").text

    follow(client.post(f"/quotes/{qid}/{qd}/accept", follow_redirects=False))
    follow(client.post(f"/quotes/{qid}/{qd}/issue", follow_redirects=False))
    assert get_quote(qid).status == "BOUND"


def test_decline_and_duplicate_open_quote():
    cid = new_customer("Dora", f"Decline{RUN}", dob="1958-01-20")
    qid, qd = quote(cid, RISKY)
    # second open quote for the same plan is blocked
    r = client.post("/quotes/new", data=dict(RISKY, customer_id=cid, plan="AH|CriticalIllness|CI-25K",
                    riders=["CI-Cancer"]), follow_redirects=False)
    assert "kind=err" in follow(r)
    follow(client.post(f"/underwriting/{qid}/{qd}", data=dict(decision="decline", note="Declined: test"),
                       follow_redirects=False))
    assert get_quote(qid).status == "DECLINED"


def test_customer_page_has_no_n_plus_one():
    """The 360 page loads 6 relationships; with selectinload the statement count is constant."""
    with SessionLocal() as s:
        busy = s.scalar(select(m.MedicalDocument.customer_id).group_by(m.MedicalDocument.customer_id)
                        .order_by(func.count().desc()).limit(1))
    html = client.get(f"/customers/{busy}").text
    n = int(re.search(r"<b>(\d+)</b> SQL statement", html).group(1))
    assert n <= 8, n


def test_customer_search_by_first_and_full_name():
    first, last = f"Zelda{RUN}", f"Quorn{RUN}"
    cid = new_customer(first, last)
    ids = lambda html: [int(x) for x in re.findall(r'href="/customers/(\d+)"', html)]

    for q in [first.lower(), f"{first} {last}".upper(), f"  {first}   {last} ", last, f"{first[-4:]} {last[:3]}", str(cid)]:
        r = client.get("/customers", params={"q": q})
        assert r.status_code == 200
        assert cid in ids(r.text), q
    assert cid not in ids(client.get("/customers", params={"q": f"{last} {first}"}).text)   # "last first" is not a full name

    # keyset pagination still walks the matches page by page, without repeats
    seen, after = [], 0
    for _ in range(3):
        html = client.get("/customers", params={"q": "a m", "after": after}).text
        page = ids(html)
        assert page == sorted(page) and not set(page) & set(seen)
        seen += page
        nxt = re.search(r'href="/customers\?q=a%20m&(?:amp;)?after=(\d+)"', html)
        if not nxt:
            break
        after = int(nxt.group(1))
        assert after == page[-1]
    assert len(seen) == 75   # three full pages of 25
