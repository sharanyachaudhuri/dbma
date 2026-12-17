"""
Workflow services: the business logic of the quote-to-policy use cases (Part III,
section 3). Each public function is one unit of work; the caller's session
commits it as a single transaction, so a failure never leaves half a policy.
"""
from __future__ import annotations

from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal

from sqlalchemy import func, select, text, update
from sqlalchemy.orm import selectinload

from ml_module.scoring import score_applicant
from .config import QUOTE_VALID_DAYS
from .models import (BenefitForBenefittingParty, BillingAccount, Contract, ContractBenefit, ContractingPartyInRole,
                     ContractPremium, Customer, CustomerAddress, CustomerRiskScore, HealthRiskProfile, Invoice,
                     InvoiceDetail, PremiumMgmtContract, ProductPlan, ProductRider, Quote, QuoteRider)

AGENT_RATE, OVERRIDE_RATE = Decimal("0.20"), Decimal("0.05")   # first-year commission, coordinator override


class WorkflowError(ValueError):
    """A business rule was violated (shown to the user as a message)."""


def money(x) -> Decimal:
    return Decimal(str(x)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


# ------------------------------------------------------------ UC1 customer
def register_customer(s, *, first_name, last_name, dob, gender, email, address1, city, state, zip_code) -> Customer:
    dup = s.scalar(select(Customer.customer_id).where(func.lower(Customer.last_name) == last_name.lower(),
                                                      func.lower(Customer.first_name) == first_name.lower(),
                                                      Customer.dob == dob))
    if dup:   # the alternate key (name + DOB) would reject it anyway; say it nicely
        raise WorkflowError(f"Customer already exists (#{dup}) - use the existing record")
    c = Customer(party_type="PERSON", first_name=first_name.strip(), last_name=last_name.strip(), dob=dob,
                 gender=gender, email=email, preferred_language="EN", start_date=date.today())
    s.add(c)
    s.flush()
    s.add(CustomerAddress(customer_id=c.customer_id, annual_start_date=date.today(), address1=address1, city=city,
                          state=state.upper()[:2], zip=zip_code))
    return c


# --------------------------------------------- UC3 + UC4 + UC5 + UC6 quote
def save_questionnaire(s, customer_id: int, answers: dict) -> HealthRiskProfile:
    """UC3: today's health questionnaire becomes a new Health_Risk_Profile assessment."""
    hrp = s.get(HealthRiskProfile, (customer_id, date.today()))
    if hrp is None:
        hrp = HealthRiskProfile(customer_id=customer_id, assessment_date=date.today(), data_source="QUOTE_APP")
        s.add(hrp)
    for k, v in answers.items():
        setattr(hrp, k, v)
    s.flush()
    return hrp


def create_quote(s, customer_id: int, plan_key: tuple[str, str, str], rider_names: list[str], answers: dict,
                 manager_contract_id: int | None = None) -> Quote:
    customer = s.get(Customer, customer_id)
    if customer is None:
        raise WorkflowError("Unknown customer")
    open_q = s.scalar(select(Quote).where(Quote.customer_id == customer_id, Quote.plan_name == plan_key[2],
                                          Quote.status.in_(("PRICED", "REFERRED", "ACCEPTED")),
                                          Quote.expiry_date >= date.today()))
    if open_q:   # UC4 alternate flow 1a: never create a duplicate open quote
        raise WorkflowError(f"Customer already has an open quote #{open_q.quote_id} for {plan_key[2]}")
    plan = s.scalars(select(ProductPlan).where(ProductPlan.line_of_business == plan_key[0],
                                               ProductPlan.series_name == plan_key[1],
                                               ProductPlan.plan_name == plan_key[2])
                     .options(selectinload(ProductPlan.riders))).one()
    riders = [r for r in plan.riders if r.rider_name in rider_names]
    hrp = save_questionnaire(s, customer_id, answers)
    sc = score_applicant(s, customer, hrp)                                   # UC5 - ML risk score
    base = money(plan.annualized_premium + sum((r.annualized_premium for r in riders), Decimal(0)))
    premium = money(base * (1 + Decimal(str(sc["loading_pct"])) / 100))     # UC6 - price
    q = Quote(customer_id=customer_id, quote_date=date.today(), manager_contract_id=manager_contract_id,
              line_of_business=plan_key[0], series_name=plan_key[1], plan_name=plan_key[2],
              status="PRICED" if sc["decision"] == "AUTO_APPROVE" else "REFERRED",
              base_premium=base, risk_loading_pct=Decimal(str(sc["loading_pct"])), quoted_annual_premium=premium,
              predicted_annual_cost=money(sc["predicted_cost"]), chronic_risk_probability=Decimal(str(sc["chronic_prob"])),
              risk_tier=sc["tier"], model_version=sc["model_version"][:30], underwriting_decision=sc["decision"],
              top_factors=sc["top_factors"], expiry_date=date.today() + timedelta(days=QUOTE_VALID_DAYS))
    q.riders = [QuoteRider(quote_date=q.quote_date, rider_name=r.rider_name, line_of_business=r.line_of_business,
                           series_name=r.series_name, plan_name=r.plan_name, rider_premium=r.annualized_premium)
                for r in riders]
    s.add(q)
    # keep the score that priced the quote (audit trail, Part III governance)
    s.merge(CustomerRiskScore(customer_id=customer_id, score_date=date.today(), model_name="cost_model",
                              model_version=sc["cost_model_version"], predicted_annual_cost=money(sc["predicted_cost"]),
                              chronic_risk_probability=Decimal(str(sc["chronic_prob"])), risk_segment=sc["segment"],
                              risk_tier=sc["tier"], top_factors=sc["top_factors"]))
    s.flush()
    if q.status == "REFERRED":
        refresh_queue(s)
    return q


def refresh_queue(s):
    s.execute(text("REFRESH MATERIALIZED VIEW CONCURRENTLY analytics.mv_underwriting_queue"))


# -------------------------------------------------------- UC7 underwriting
def underwrite(s, quote: Quote, approve: bool, loading_pct: Decimal | None, note: str):
    if quote.status != "REFERRED":
        raise WorkflowError("Only referred quotes can be underwritten")
    if approve:
        loading = Decimal(str(loading_pct if loading_pct is not None else quote.risk_loading_pct))
        quote.risk_loading_pct = loading
        quote.quoted_annual_premium = money(quote.base_premium * (1 + loading / 100))
        quote.status = "PRICED"            # UnderwritingDecision stays REFER: the record shows a person decided
    else:
        quote.status = "DECLINED"
    quote.underwriter_note = (("APPROVED: " if approve else "DECLINED: ") + (note or ""))[:500]
    s.flush()
    refresh_queue(s)


# ------------------------------------------------------------- UC8 accept
def accept_quote(s, quote: Quote):
    if quote.status != "PRICED":
        raise WorkflowError("Only a priced quote can be accepted")
    if quote.expiry_date < date.today():
        raise WorkflowError("This quote has expired - request a new one")
    quote.status = "ACCEPTED"


# ------------------------------------------- UC9 + UC10 + UC11 issue policy
def issue_policy(s, quote: Quote) -> Contract:
    """One transaction: contract, parties, benefits, premiums, billing, commission, quote BOUND."""
    if quote.status != "ACCEPTED":
        raise WorkflowError("Only an accepted quote can be issued")
    lob, ser, plan = quote.line_of_business, quote.series_name, quote.plan_name
    number = "P" + str(s.scalar(text("SELECT nextval('edm.contract_number_seq')")))
    monthly = money(quote.quoted_annual_premium / 12)
    contract = Contract(line_of_business=lob, series_name=ser, plan_name=plan, contract_number=number, company_code="COL",
                        activity_status="ACTV", activity_status_date=date.today(), coverage_type="IND",
                        billing_method="DIRCT", in_force=True, language="EN", modal_premium=monthly)
    contract.parties = [ContractingPartyInRole(customer_id=quote.customer_id, role=r) for r in ("OWNER", "PAYER", "INSURED")]
    # base coverage is the plan's BASE rider; each chosen optional rider is one more benefit
    plan_obj = s.get(ProductPlan, (lob, ser, plan))
    lines = [("BASE", money(plan_obj.annualized_premium))] + [(r.rider_name, money(r.rider_premium)) for r in quote.riders]
    loading = 1 + (quote.risk_loading_pct or 0) / 100
    for rider, prem in lines:
        b = ContractBenefit(rider_name=rider, policy_count_contribution=Decimal(1), effective_date=date.today())
        b.premiums = [ContractPremium(premium_code="BASE", annualized_premium=money(prem * loading),
                                      process_date=date.today(), app_sign_date=date.today())]
        b.beneficiaries = [BenefitForBenefittingParty(customer_id=quote.customer_id)]
        contract.benefits.append(b)
    s.add(contract)
    s.flush()
    # UC10 billing: one billing account per policy owner, first monthly invoice due in 15 days
    cust = s.get(Customer, quote.customer_id)
    addr = s.scalar(select(CustomerAddress).where(CustomerAddress.customer_id == cust.customer_id)
                    .order_by(CustomerAddress.annual_start_date.desc()).limit(1))
    ba = BillingAccount(name=f"{cust.full_name} - {number}", address1=(addr.address1 if addr else "On file"),
                        city=(addr.city if addr else "On file"), state=(addr.state if addr and addr.state else "NY"),
                        zip=(addr.zip if addr and addr.zip else "00000"), online_billing=True, activity_status="ACTV",
                        start_date=date.today())
    s.add(ba)
    s.flush()
    inv = Invoice(billing_account_id=ba.billing_account_id,
                  invoice_number="INV" + str(s.scalar(text("SELECT nextval('edm.invoice_number_seq')"))),
                  customer_id=cust.customer_id, due_date=date.today() + timedelta(days=15), run_date=date.today())
    inv.lines = [InvoiceDetail(line_number=1, line_of_business=lob, series_name=ser, plan_name=plan,
                               contract_number=number, premium_subtotal=monthly)]
    s.add(inv)
    # UC11 commission: agent 20% of first-year premium, district coordinator 5% override (via the upline view)
    if quote.manager_contract_id and contract.benefits:
        chain = s.execute(text("SELECT managercontractid, depth FROM analytics.v_agent_upline WHERE startid = :m "
                               "ORDER BY depth"), {"m": quote.manager_contract_id}).all()
        for b in contract.benefits:
            for mgr, depth in chain[:2]:
                rate = AGENT_RATE if depth == 0 else OVERRIDE_RATE
                s.add(PremiumMgmtContract(line_of_business=lob, series_name=ser, plan_name=plan, contract_number=number,
                                          rider_name=b.rider_name, premium_code="BASE", manager_contract_id=mgr,
                                          amount=money(b.premiums[0].annualized_premium * rate), commission_rate=rate))
    quote.status, quote.contract_number, quote.bound_date = "BOUND", number, date.today()
    s.flush()
    return contract


# ------------------------------------------------------------ UC12 expiry
def expire_stale_quotes(s) -> int:
    res = s.execute(update(Quote).where(Quote.status.in_(("PRICED", "REFERRED", "ACCEPTED")),
                                        Quote.expiry_date < date.today()).values(status="EXPIRED"))
    return res.rowcount
