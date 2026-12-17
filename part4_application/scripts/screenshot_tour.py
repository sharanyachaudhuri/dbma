"""Drives the running app in a real browser through the complete business workflow
and saves numbered screenshots to docs/screenshots (evidence for the report).

    uvicorn app.main:app --port 8000 &
    python scripts/screenshot_tour.py [--base http://localhost:8000]
"""
import argparse
import re
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "docs" / "screenshots"
BATCH = ROOT / "demo_batches"

ap = argparse.ArgumentParser()
ap.add_argument("--base", default="http://localhost:8000")
ap.add_argument("--chrome", default="/usr/bin/google-chrome")
args = ap.parse_args()
B = args.base
OUT.mkdir(parents=True, exist_ok=True)
n = 0


def shot(page, name, full=True):
    global n
    n += 1
    path = OUT / f"{n:02d}_{name}.png"
    page.screenshot(path=str(path), full_page=full)
    print("saved", path.name, "|", page.url)


def fill_customer(page, first, last, dob, gender):
    page.goto(f"{B}/customers/new")
    page.fill("input[name=first_name]", first)
    page.fill("input[name=last_name]", last)
    page.fill("input[name=dob]", dob)
    page.select_option("select[name=gender]", gender)
    page.fill("input[name=email]", f"{first}.{last}@example.org".lower())
    page.fill("input[name=address1]", "245 Park Ave S")
    page.fill("input[name=city]", "New York")
    page.fill("input[name=state]", "NY")
    page.fill("input[name=zip_code]", "10003")


def questionnaire(page, **v):
    for k, val in v.items():
        sel = page.locator(f"[name={k}]")
        if sel.evaluate("e => e.tagName") == "SELECT":
            sel.select_option(str(val))
        elif sel.get_attribute("type") == "checkbox":
            sel.set_checked(bool(val))
        else:
            sel.fill(str(val))


with sync_playwright() as p:
    br = p.chromium.launch(executable_path=args.chrome, args=["--no-sandbox"])
    page = br.new_page(viewport={"width": 1360, "height": 900}, device_scale_factor=1)

    # 1. Dashboard after the initial pipeline run
    page.goto(B + "/"); shot(page, "dashboard_initial")
    page.goto(B + "/admin/pipeline"); shot(page, "pipeline_after_initial_load")

    # 2. UC1 register a customer (form, then the quote page it lands on)
    fill_customer(page, "Emma", "Lawson", "1991-06-14", "F"); shot(page, "uc1_register_customer", full=False)
    page.click("button:has-text('Register')"); page.wait_for_load_state()

    # 3. UC2/UC3 plan + questionnaire (healthy applicant)
    page.select_option("#plan", "AH|CriticalIllness|CI-25K")
    questionnaire(page, bmi=22.8, smoker_status="NEVER", exercise_level="HIGH", alcohol_per_week=1,
                  systolic_bp=114, diastolic_bp=72, cholesterol=168, sleep_hours=7.5, stress_level=3,
                  chronic_disease_count=0, doctor_visits=1, hospitalizations=0, annual_income=92000,
                  occupation="Engineer", marital_status="Married", dependents=1, region="Northeast",
                  coverage_level="Standard")
    shot(page, "uc2_uc3_plan_and_questionnaire")
    page.click("button:has-text('Get my quote')"); page.wait_for_load_state()
    shot(page, "uc4_uc5_ml_priced_quote_auto_approved")

    # 4. UC8 accept, UC9-11 issue
    page.click("button:has-text('Accept quote')"); page.wait_for_load_state()
    shot(page, "uc8_quote_accepted", full=False)
    page.click("button:has-text('Issue policy')"); page.wait_for_load_state()
    shot(page, "uc9_uc11_policy_issued_billing_commission")

    # 5. a high-risk applicant -> referred
    fill_customer(page, "Victor", "Hale", "1962-09-03", "M")
    page.click("button:has-text('Register')"); page.wait_for_load_state()
    page.select_option("#plan", "AH|CriticalIllness|CI-25K")
    questionnaire(page, bmi=37.5, smoker_status="CURRENT", exercise_level="LOW", alcohol_per_week=14,
                  systolic_bp=162, diastolic_bp=99, cholesterol=262, sleep_hours=5.5, stress_level=9,
                  chronic_disease_count=3, doctor_visits=11, hospitalizations=2, annual_income=54000,
                  occupation="Driver", marital_status="Divorced", dependents=0, region="Southeast",
                  coverage_level="Basic", diabetes=True)
    page.click("button:has-text('Get my quote')"); page.wait_for_load_state()
    shot(page, "uc6_high_risk_quote_referred")
    qid, qdate = re.search(r"/quotes/(\d+)/([\d-]+)", page.url).groups()

    # existing member with clinical notes on file: questionnaire pre-filled from the ODS, also referred
    page.goto(B + "/quotes/new?customer_id=2422")
    page.select_option("#plan", "LIFE|Term|Term-20")
    page.click("button:has-text('Get my quote')"); page.wait_for_load_state()
    qid2, qdate2 = re.search(r"/quotes/(\d+)/([\d-]+)", page.url).groups()

    # 6. UC7 underwriting queue and decision (a customer with linked clinical notes is also in the queue)
    page.goto(B + "/underwriting"); shot(page, "uc7_underwriting_queue")
    page.goto(f"{B}/underwriting/{qid2}/{qdate2}"); shot(page, "uc7_review_with_nlp_note_flags")
    page.goto(f"{B}/underwriting/{qid}/{qdate}")
    page.select_option("select[name=decision]", "approve")
    page.fill("input[name=loading]", "50")
    page.fill("input[name=note]", "Hypertension and diabetes under treatment - approve with 50% loading")
    shot(page, "uc7_underwriter_review")
    page.click("button:has-text('Record decision')"); page.wait_for_load_state()
    page.goto(f"{B}/quotes/{qid}/{qdate}"); shot(page, "uc7_quote_after_underwriter_approval")

    # 7. Customer 360 for an existing member with clinical notes (structured + unstructured)
    page.goto(B + "/customers?q=MIC1000"); shot(page, "customer_search_keyset", full=False)
    page.goto(B + "/customers/3719"); shot(page, "customer_360_with_nlp_notes")

    # 8. ML pipeline: upload a new batch through the UI -> background ingest + retrain + rescore
    for ds, fname in [("insurance_cost", "members_2026_q4_update.csv"), ("clinical_notes", "mtsamples_new_notes.csv")]:
        page.goto(B + "/admin/pipeline")
        page.select_option("select[name=dataset]", ds)
        page.set_input_files("input[name=file]", str(BATCH / fname))
        if ds == "insurance_cost":
            shot(page, "pipeline_upload_new_batch", full=False)
        page.click("button:has-text('Upload and run')"); page.wait_for_load_state()
        for _ in range(120):                       # wait for the background run to finish
            time.sleep(2)
            page.goto(B + "/admin/pipeline")
            first = page.locator("table").nth(0).locator("tr").nth(1).inner_text()
            if "RUNNING" not in first:
                break
    shot(page, "pipeline_after_retraining_registry")
    page.goto(B + "/"); shot(page, "dashboard_after_retraining")
    br.close()
