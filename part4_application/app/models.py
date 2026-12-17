"""
SQLAlchemy 2.0 ORM mapping of the Part III/IV physical model.

The schema is owned by the SQL scripts in part3_physical_design_ml/physical_model
and part4_application/db (indexes, partitions, materialized views, security).
The ORM maps onto it; it never creates tables (no metadata.create_all), so the
physical design stays the single source of truth.

PostgreSQL folds unquoted identifiers to lower case, so every column is mapped
with its real lower-case name and a readable snake_case attribute.
"""
from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Optional

from sqlalchemy import (ARRAY, BigInteger, Identity, Boolean, Date, DateTime, ForeignKey, ForeignKeyConstraint, Integer,
                        Numeric, SmallInteger, String, Text)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase):
    pass


def col(name, type_=None, **kw):
    """Column helper: real (lower-case) DB name, optional type."""
    return mapped_column(name, type_, **kw) if type_ is not None else mapped_column(name, **kw)


# ----------------------------------------------------------------- product
class ProductPlan(Base):
    __tablename__ = "productplan"
    __table_args__ = {"schema": "edm"}
    line_of_business: Mapped[str] = col("lineofbusiness", primary_key=True)
    series_name: Mapped[str] = col("seriesname", primary_key=True)
    plan_name: Mapped[str] = col("planname", primary_key=True)
    plan_code: Mapped[Optional[str]] = col("plancode")
    description: Mapped[Optional[str]] = col("description")
    benefit: Mapped[Optional[Decimal]] = col("benefit")
    annualized_premium: Mapped[Decimal] = col("annualizedpremium")
    riders: Mapped[list["ProductRider"]] = relationship(back_populates="plan", lazy="raise")


class ProductRider(Base):
    __tablename__ = "productrider"
    __table_args__ = (ForeignKeyConstraint(["lineofbusiness", "seriesname", "planname"],
                                           ["edm.productplan.lineofbusiness", "edm.productplan.seriesname",
                                            "edm.productplan.planname"]), {"schema": "edm"})
    line_of_business: Mapped[str] = col("lineofbusiness", primary_key=True)
    series_name: Mapped[str] = col("seriesname", primary_key=True)
    plan_name: Mapped[str] = col("planname", primary_key=True)
    rider_name: Mapped[str] = col("ridername", primary_key=True)
    description: Mapped[Optional[str]] = col("description")
    annualized_premium: Mapped[Decimal] = col("annualizedpremium")
    plan: Mapped[ProductPlan] = relationship(back_populates="riders", lazy="raise")


# ---------------------------------------------------------------- customer
class Customer(Base):
    __tablename__ = "customer"
    __table_args__ = {"schema": "edm"}
    customer_id: Mapped[int] = col("customerid", BigInteger, primary_key=True)
    party_type: Mapped[str] = col("partytype", default="PERSON")
    last_name: Mapped[str] = col("custlastname")
    first_name: Mapped[Optional[str]] = col("custfirstname")
    middle_initial: Mapped[Optional[str]] = col("custmiddleinitial")
    dob: Mapped[Optional[date]] = col("custdob")
    email: Mapped[Optional[str]] = col("custmailaddress")
    gender: Mapped[Optional[str]] = col("gender")
    legacy_id: Mapped[Optional[str]] = col("customerlegacyid")
    preferred_language: Mapped[Optional[str]] = col("preferredlanguage")
    start_date: Mapped[date] = col("startdate", default=date.today)

    # lazy="raise" makes an accidental lazy load (the N+1 pattern) fail loudly;
    # every page must say what it needs with selectinload/joinedload.
    addresses: Mapped[list["CustomerAddress"]] = relationship(back_populates="customer", lazy="raise")
    assessments: Mapped[list["HealthRiskProfile"]] = relationship(
        back_populates="customer", lazy="raise", order_by="desc(HealthRiskProfile.assessment_date)")
    quotes: Mapped[list["Quote"]] = relationship(back_populates="customer", lazy="raise",
                                                 order_by="desc(Quote.quote_date)")
    risk_scores: Mapped[list["CustomerRiskScore"]] = relationship(back_populates="customer", lazy="raise",
                                                                  order_by="desc(CustomerRiskScore.score_date)")
    notes: Mapped[list["MedicalDocument"]] = relationship(back_populates="customer", lazy="raise")
    party_roles: Mapped[list["ContractingPartyInRole"]] = relationship(back_populates="customer", lazy="raise")

    @property
    def full_name(self) -> str:
        return f"{self.first_name or ''} {self.last_name}".strip()

    @property
    def age(self) -> Optional[int]:
        if not self.dob:
            return None
        t = date.today()
        return t.year - self.dob.year - ((t.month, t.day) < (self.dob.month, self.dob.day))


class CustomerAddress(Base):
    __tablename__ = "customeraddress"
    __table_args__ = {"schema": "edm"}
    customer_id: Mapped[int] = col("customerid", ForeignKey("edm.customer.customerid"), primary_key=True)
    annual_start_date: Mapped[date] = col("annualstartdate", primary_key=True)
    address1: Mapped[Optional[str]] = col("custaddress1")
    city: Mapped[Optional[str]] = col("custcity")
    state: Mapped[Optional[str]] = col("custstate")
    zip: Mapped[Optional[str]] = col("custzip")
    annual_end_date: Mapped[Optional[date]] = col("annualenddate")
    customer: Mapped[Customer] = relationship(back_populates="addresses", lazy="raise")


# ------------------------------------------------------------------ health
class HealthRiskProfile(Base):
    __tablename__ = "health_risk_profile"
    __table_args__ = {"schema": "health"}
    customer_id: Mapped[int] = col("customerid", ForeignKey("edm.customer.customerid"), primary_key=True)
    assessment_date: Mapped[date] = col("assessmentdate", primary_key=True)
    data_source: Mapped[str] = col("datasource")
    bmi: Mapped[Optional[Decimal]] = col("bmi")
    smoker_status: Mapped[Optional[str]] = col("smokerstatus")
    exercise_level: Mapped[Optional[str]] = col("exerciselevel")
    alcohol_per_week: Mapped[Optional[Decimal]] = col("alcoholdrinksperweek")
    sleep_hours: Mapped[Optional[Decimal]] = col("sleephoursperday")
    stress_level: Mapped[Optional[Decimal]] = col("stresslevel")
    systolic_bp: Mapped[Optional[int]] = col("systolicbp", SmallInteger)
    diastolic_bp: Mapped[Optional[int]] = col("diastolicbp", SmallInteger)
    cholesterol: Mapped[Optional[int]] = col("cholesterolmgdl", SmallInteger)
    diabetes: Mapped[Optional[bool]] = col("diabetesflag")
    chronic_disease_count: Mapped[Optional[int]] = col("chronicdiseasecount", SmallInteger)
    doctor_visits: Mapped[Optional[int]] = col("doctorvisitsperyear", SmallInteger)
    hospitalizations: Mapped[Optional[int]] = col("hospitalizationslastyear", SmallInteger)
    annual_medical_cost: Mapped[Optional[Decimal]] = col("annualmedicalcostusd")
    annual_income: Mapped[Optional[Decimal]] = col("annualincomeusd")
    occupation: Mapped[Optional[str]] = col("occupation")
    marital_status: Mapped[Optional[str]] = col("maritalstatus")
    dependents: Mapped[Optional[int]] = col("dependentcount", SmallInteger)
    region: Mapped[Optional[str]] = col("region")
    coverage_level: Mapped[Optional[str]] = col("coveragelevel")
    customer: Mapped[Customer] = relationship(back_populates="assessments", lazy="raise")


class MedicalDocument(Base):
    __tablename__ = "unstructured_medical_document"
    __table_args__ = {"schema": "health"}
    document_id: Mapped[int] = col("documentid", BigInteger, primary_key=True)
    customer_id: Mapped[int] = col("customerid", ForeignKey("edm.customer.customerid"))
    data_lake_path: Mapped[str] = col("datalakepath")
    file_format: Mapped[str] = col("fileformat", default="txt")
    file_size: Mapped[Optional[int]] = col("filesizebytes", BigInteger)
    content_hash: Mapped[str] = col("contenthash")
    specialty: Mapped[Optional[str]] = col("medicalspecialty")
    title: Mapped[Optional[str]] = col("documenttitle")
    description: Mapped[Optional[str]] = col("description")
    document_date: Mapped[Optional[date]] = col("documentdate")
    source_system: Mapped[str] = col("sourcesystem", default="MTSAMPLES")
    sensitivity: Mapped[str] = col("sensitivitylevel", default="PHI")
    processing_status: Mapped[str] = col("processingstatus", default="LOADED")
    risk_terms: Mapped[Optional[list[str]]] = col("nlpriskterms", ARRAY(Text))
    topic_cluster: Mapped[Optional[int]] = col("nlptopiccluster", SmallInteger)
    customer: Mapped[Customer] = relationship(back_populates="notes", lazy="raise")


# ------------------------------------------------------------------- quote
class Quote(Base):
    __tablename__ = "quote"
    __table_args__ = (ForeignKeyConstraint(["lineofbusiness", "seriesname", "planname"],
                                           ["edm.productplan.lineofbusiness", "edm.productplan.seriesname",
                                            "edm.productplan.planname"]), {"schema": "quote"})
    quote_id: Mapped[int] = mapped_column("quoteid", BigInteger, Identity(always=True), primary_key=True)
    quote_date: Mapped[date] = col("quotedate", primary_key=True, default=date.today)
    customer_id: Mapped[int] = col("customerid", ForeignKey("edm.customer.customerid"))
    manager_contract_id: Mapped[Optional[int]] = col("managercontractid", BigInteger)
    line_of_business: Mapped[str] = col("lineofbusiness")
    series_name: Mapped[str] = col("seriesname")
    plan_name: Mapped[str] = col("planname")
    status: Mapped[str] = col("quotestatus", default="DRAFT")
    base_premium: Mapped[Optional[Decimal]] = col("basepremium")
    risk_loading_pct: Mapped[Optional[Decimal]] = col("riskloadingpct")
    quoted_annual_premium: Mapped[Optional[Decimal]] = col("quotedannualpremium")
    predicted_annual_cost: Mapped[Optional[Decimal]] = col("predictedannualcost")
    chronic_risk_probability: Mapped[Optional[Decimal]] = col("chronicriskprobability")
    risk_tier: Mapped[Optional[str]] = col("risktier")
    model_version: Mapped[Optional[str]] = col("modelversion")
    underwriting_decision: Mapped[Optional[str]] = col("underwritingdecision")
    top_factors: Mapped[Optional[dict]] = col("topfactors", JSONB)
    underwriter_note: Mapped[Optional[str]] = col("underwriternote")
    expiry_date: Mapped[date] = col("expirydate")
    contract_number: Mapped[Optional[str]] = col("contractnumber")
    bound_date: Mapped[Optional[date]] = col("bounddate")
    customer: Mapped[Customer] = relationship(back_populates="quotes", lazy="raise")
    plan: Mapped[ProductPlan] = relationship(lazy="raise", viewonly=True)
    riders: Mapped[list["QuoteRider"]] = relationship(back_populates="quote", lazy="raise", cascade="all, delete-orphan")


class QuoteRider(Base):
    __tablename__ = "quote_rider"
    __table_args__ = (ForeignKeyConstraint(["quoteid", "quotedate"], ["quote.quote.quoteid", "quote.quote.quotedate"]),
                      {"schema": "quote"})
    quote_id: Mapped[int] = col("quoteid", BigInteger, primary_key=True)
    quote_date: Mapped[date] = col("quotedate", primary_key=True)
    rider_name: Mapped[str] = col("ridername", primary_key=True)
    line_of_business: Mapped[str] = col("lineofbusiness")
    series_name: Mapped[str] = col("seriesname")
    plan_name: Mapped[str] = col("planname")
    rider_premium: Mapped[Optional[Decimal]] = col("riderpremium")
    quote: Mapped[Quote] = relationship(back_populates="riders", lazy="raise")


# ---------------------------------------------------------------- contract
class Contract(Base):
    __tablename__ = "contract"
    __table_args__ = {"schema": "edm"}
    line_of_business: Mapped[str] = col("lineofbusiness", primary_key=True)
    series_name: Mapped[str] = col("seriesname", primary_key=True)
    plan_name: Mapped[str] = col("planname", primary_key=True)
    contract_number: Mapped[str] = col("contractnumber", primary_key=True)
    company_code: Mapped[str] = col("companycode")
    activity_status: Mapped[str] = col("activitystatus")
    activity_status_date: Mapped[Optional[date]] = col("activitystatusdate")
    coverage_type: Mapped[Optional[str]] = col("coveragetype")
    billing_method: Mapped[Optional[str]] = col("billingmethod")
    in_force: Mapped[bool] = col("inforceflag")
    language: Mapped[Optional[str]] = col("language")
    modal_premium: Mapped[Optional[Decimal]] = col("modalpremium")
    parties: Mapped[list["ContractingPartyInRole"]] = relationship(back_populates="contract", lazy="raise",
                                                                   cascade="all, delete-orphan")
    benefits: Mapped[list["ContractBenefit"]] = relationship(back_populates="contract", lazy="raise",
                                                             cascade="all, delete-orphan")


_CONTRACT_KEY = ["lineofbusiness", "seriesname", "planname", "contractnumber"]
_CONTRACT_REF = [f"edm.contract.{c}" for c in _CONTRACT_KEY]


class ContractingPartyInRole(Base):
    __tablename__ = "contractingpartyinrole"
    __table_args__ = (ForeignKeyConstraint(_CONTRACT_KEY, _CONTRACT_REF), {"schema": "edm"})
    line_of_business: Mapped[str] = col("lineofbusiness", primary_key=True)
    series_name: Mapped[str] = col("seriesname", primary_key=True)
    plan_name: Mapped[str] = col("planname", primary_key=True)
    contract_number: Mapped[str] = col("contractnumber", primary_key=True)
    customer_id: Mapped[int] = col("customerid", ForeignKey("edm.customer.customerid"), primary_key=True)
    role: Mapped[str] = col("role", primary_key=True)
    contract: Mapped[Contract] = relationship(back_populates="parties", lazy="raise")
    customer: Mapped[Customer] = relationship(back_populates="party_roles", lazy="raise")


class ContractBenefit(Base):
    __tablename__ = "contractbenefit"
    __table_args__ = (ForeignKeyConstraint(_CONTRACT_KEY, _CONTRACT_REF), {"schema": "edm"})
    line_of_business: Mapped[str] = col("lineofbusiness", primary_key=True)
    series_name: Mapped[str] = col("seriesname", primary_key=True)
    plan_name: Mapped[str] = col("planname", primary_key=True)
    contract_number: Mapped[str] = col("contractnumber", primary_key=True)
    rider_name: Mapped[str] = col("ridername", primary_key=True)
    policy_count_contribution: Mapped[Optional[Decimal]] = col("policycountcontribution")
    effective_date: Mapped[Optional[date]] = col("effectivedate")
    termination_date: Mapped[Optional[date]] = col("terminationdate")
    contract: Mapped[Contract] = relationship(back_populates="benefits", lazy="raise")
    premiums: Mapped[list["ContractPremium"]] = relationship(back_populates="benefit", lazy="raise",
                                                             cascade="all, delete-orphan")
    beneficiaries: Mapped[list["BenefitForBenefittingParty"]] = relationship(back_populates="benefit", lazy="raise",
                                                                             cascade="all, delete-orphan")


_BENEFIT_KEY = _CONTRACT_KEY + ["ridername"]
_BENEFIT_REF = [f"edm.contractbenefit.{c}" for c in _BENEFIT_KEY]


class BenefitForBenefittingParty(Base):
    __tablename__ = "benefitforbenefittingparty"
    __table_args__ = (ForeignKeyConstraint(_BENEFIT_KEY, _BENEFIT_REF), {"schema": "edm"})
    line_of_business: Mapped[str] = col("lineofbusiness", primary_key=True)
    series_name: Mapped[str] = col("seriesname", primary_key=True)
    plan_name: Mapped[str] = col("planname", primary_key=True)
    contract_number: Mapped[str] = col("contractnumber", primary_key=True)
    rider_name: Mapped[str] = col("ridername", primary_key=True)
    customer_id: Mapped[int] = col("customerid", ForeignKey("edm.customer.customerid"), primary_key=True)
    benefit: Mapped[ContractBenefit] = relationship(back_populates="beneficiaries", lazy="raise")


class ContractPremium(Base):
    __tablename__ = "contractpremium"
    __table_args__ = (ForeignKeyConstraint(_BENEFIT_KEY, _BENEFIT_REF), {"schema": "edm"})
    line_of_business: Mapped[str] = col("lineofbusiness", primary_key=True)
    series_name: Mapped[str] = col("seriesname", primary_key=True)
    plan_name: Mapped[str] = col("planname", primary_key=True)
    contract_number: Mapped[str] = col("contractnumber", primary_key=True)
    rider_name: Mapped[str] = col("ridername", primary_key=True)
    premium_code: Mapped[str] = col("premiumcode", primary_key=True)
    annualized_premium: Mapped[Decimal] = col("annualizedpremium")
    process_date: Mapped[Optional[date]] = col("processdate")
    app_sign_date: Mapped[Optional[date]] = col("appsigndate")
    benefit: Mapped[ContractBenefit] = relationship(back_populates="premiums", lazy="raise")


class PremiumMgmtContract(Base):
    __tablename__ = "premium_mgmtcontract"
    __table_args__ = (ForeignKeyConstraint(_BENEFIT_KEY + ["premiumcode"],
                                           [f"edm.contractpremium.{c}" for c in _BENEFIT_KEY + ["premiumcode"]]),
                      {"schema": "edm"})
    line_of_business: Mapped[str] = col("lineofbusiness", primary_key=True)
    series_name: Mapped[str] = col("seriesname", primary_key=True)
    plan_name: Mapped[str] = col("planname", primary_key=True)
    contract_number: Mapped[str] = col("contractnumber", primary_key=True)
    rider_name: Mapped[str] = col("ridername", primary_key=True)
    premium_code: Mapped[str] = col("premiumcode", primary_key=True)
    manager_contract_id: Mapped[int] = col("managercontractid", BigInteger, primary_key=True)
    amount: Mapped[Optional[Decimal]] = col("amount")
    commission_rate: Mapped[Optional[Decimal]] = col("commissionrate")


class ManagerContract(Base):
    __tablename__ = "managercontract"
    __table_args__ = {"schema": "edm"}
    manager_contract_id: Mapped[int] = col("managercontractid", BigInteger, primary_key=True)
    sit_code: Mapped[str] = col("sitcode")
    role: Mapped[str] = col("role")
    company_code: Mapped[str] = col("companycode")
    writing_number: Mapped[str] = col("writingnumber")
    commission_code: Mapped[Optional[str]] = col("commissioncode")


# ----------------------------------------------------------------- billing
class BillingAccount(Base):
    __tablename__ = "billingaccount"
    __table_args__ = {"schema": "edm"}
    billing_account_id: Mapped[int] = col("billingaccountid", BigInteger, primary_key=True)
    name: Mapped[str] = col("bacctname")
    address1: Mapped[str] = col("billingaddress1")
    city: Mapped[str] = col("billingcity")
    state: Mapped[str] = col("billingstate")
    zip: Mapped[str] = col("billingzip")
    online_billing: Mapped[Optional[bool]] = col("onlinebillingflag")
    activity_status: Mapped[Optional[str]] = col("activitystatus")
    start_date: Mapped[Optional[date]] = col("startdate")


class Invoice(Base):
    __tablename__ = "invoice"
    __table_args__ = {"schema": "edm"}
    billing_account_id: Mapped[int] = col("billingaccountid", ForeignKey("edm.billingaccount.billingaccountid"),
                                          primary_key=True)
    invoice_number: Mapped[str] = col("invoicenumber", primary_key=True)
    customer_id: Mapped[Optional[int]] = col("customerid", ForeignKey("edm.customer.customerid"))
    paid_date: Mapped[Optional[date]] = col("paiddate")
    due_date: Mapped[date] = col("duedate")
    run_date: Mapped[date] = col("rundate")
    lines: Mapped[list["InvoiceDetail"]] = relationship(back_populates="invoice", lazy="raise",
                                                        cascade="all, delete-orphan")


class InvoiceDetail(Base):
    __tablename__ = "invoicedetail"
    __table_args__ = (ForeignKeyConstraint(["billingaccountid", "invoicenumber"],
                                           ["edm.invoice.billingaccountid", "edm.invoice.invoicenumber"]),
                      ForeignKeyConstraint(_CONTRACT_KEY, _CONTRACT_REF), {"schema": "edm"})
    billing_account_id: Mapped[int] = col("billingaccountid", BigInteger, primary_key=True)
    invoice_number: Mapped[str] = col("invoicenumber", primary_key=True)
    line_number: Mapped[int] = col("invoicelinenumber", Integer, primary_key=True)
    line_of_business: Mapped[str] = col("lineofbusiness")
    series_name: Mapped[str] = col("seriesname")
    plan_name: Mapped[str] = col("planname")
    contract_number: Mapped[str] = col("contractnumber")
    premium_subtotal: Mapped[Decimal] = col("premiumsubtotal")
    invoice: Mapped[Invoice] = relationship(back_populates="lines", lazy="raise")


# ---------------------------------------------------------------------- ml
class PipelineRun(Base):
    __tablename__ = "pipeline_run"
    __table_args__ = {"schema": "ml"}
    run_id: Mapped[int] = col("runid", BigInteger, primary_key=True)
    trigger: Mapped[str] = col("triggertype")
    started_at: Mapped[datetime] = col("startedat", DateTime(timezone=True))
    finished_at: Mapped[Optional[datetime]] = col("finishedat", DateTime(timezone=True))
    status: Mapped[str] = col("status", default="RUNNING")
    datasets_changed: Mapped[Optional[list[str]]] = col("datasetschanged", ARRAY(Text))
    models_trained: Mapped[Optional[list[str]]] = col("modelstrained", ARRAY(Text))
    models_promoted: Mapped[Optional[list[str]]] = col("modelspromoted", ARRAY(Text))
    customers_scored: Mapped[Optional[int]] = col("customersscored")
    notes_processed: Mapped[Optional[int]] = col("notesprocessed")
    message: Mapped[Optional[str]] = col("message")


class ModelRegistry(Base):
    __tablename__ = "model_registry"
    __table_args__ = {"schema": "ml"}
    model_name: Mapped[str] = col("modelname", primary_key=True)
    model_version: Mapped[str] = col("modelversion", primary_key=True)
    algorithm: Mapped[str] = col("algorithm")
    trained_on: Mapped[date] = col("trainedon")
    training_rows: Mapped[Optional[int]] = col("trainingrows")
    metric_name: Mapped[Optional[str]] = col("metricname")
    metric_value: Mapped[Optional[Decimal]] = col("metricvalue")
    secondary_metric_name: Mapped[Optional[str]] = col("secondarymetricname")
    secondary_metric_value: Mapped[Optional[Decimal]] = col("secondarymetricvalue")
    artifact_path: Mapped[Optional[str]] = col("artifactpath")
    is_active: Mapped[bool] = col("isactive", default=False)
    run_id: Mapped[Optional[int]] = col("runid", ForeignKey("ml.pipeline_run.runid"))
    trained_at: Mapped[Optional[datetime]] = col("trainedat", DateTime(timezone=True))
    dataset_versions: Mapped[Optional[dict]] = col("datasetversions", JSONB)
    promotion_decision: Mapped[Optional[str]] = col("promotiondecision")
    fairness: Mapped[Optional[dict]] = col("fairnessjson", JSONB)


class CustomerRiskScore(Base):
    __tablename__ = "customer_risk_score"
    __table_args__ = (ForeignKeyConstraint(["modelname", "modelversion"],
                                           ["ml.model_registry.modelname", "ml.model_registry.modelversion"]),
                      {"schema": "ml"})
    customer_id: Mapped[int] = col("customerid", ForeignKey("edm.customer.customerid"), primary_key=True)
    score_date: Mapped[date] = col("scoredate", primary_key=True)
    model_name: Mapped[str] = col("modelname", primary_key=True)
    model_version: Mapped[str] = col("modelversion")
    predicted_annual_cost: Mapped[Optional[Decimal]] = col("predictedannualcostusd")
    chronic_risk_probability: Mapped[Optional[Decimal]] = col("chronicriskprobability")
    risk_segment: Mapped[Optional[int]] = col("risksegment", SmallInteger)
    risk_tier: Mapped[Optional[str]] = col("risktier")
    top_factors: Mapped[Optional[dict]] = col("topfactors", JSONB)
    customer: Mapped[Customer] = relationship(back_populates="risk_scores", lazy="raise")


class DatasetVersion(Base):
    __tablename__ = "dataset_version"
    __table_args__ = {"schema": "ops"}
    dataset_name: Mapped[str] = col("datasetname", primary_key=True)
    version_no: Mapped[int] = col("versionno", primary_key=True)
    fingerprint: Mapped[str] = col("fingerprint")
    bronze_path: Mapped[str] = col("bronzepath")
    rows_total: Mapped[int] = col("rowstotal")
    rows_new: Mapped[int] = col("rowsnew")
    rows_rejected: Mapped[int] = col("rowsrejected", default=0)
    landed_at: Mapped[datetime] = col("landedat", DateTime(timezone=True))


class LoadLog(Base):
    __tablename__ = "load_log"
    __table_args__ = {"schema": "ops"}
    load_id: Mapped[int] = col("loadid", BigInteger, primary_key=True)
    target_table: Mapped[str] = col("targettable")
    source_path: Mapped[str] = col("sourcepath")
    source_zone: Mapped[str] = col("sourcezone")
    rows_read: Mapped[Optional[int]] = col("rowsread")
    rows_loaded: Mapped[Optional[int]] = col("rowsloaded")
    rows_rejected: Mapped[Optional[int]] = col("rowsrejected")
    started_at: Mapped[datetime] = col("startedat", DateTime(timezone=True))
    finished_at: Mapped[Optional[datetime]] = col("finishedat", DateTime(timezone=True))
    status: Mapped[str] = col("status")


# ------------------------------------------- read-only denormalized models
class UnderwritingQueueRow(Base):
    """Maps the materialized view analytics.mv_underwriting_queue (read only)."""
    __tablename__ = "mv_underwriting_queue"
    __table_args__ = {"schema": "analytics"}
    quote_id: Mapped[int] = col("quoteid", BigInteger, primary_key=True)
    quote_date: Mapped[date] = col("quotedate", primary_key=True)
    customer_id: Mapped[int] = col("customerid")
    customer_name: Mapped[str] = col("customername")
    age: Mapped[Optional[int]] = col("age")
    plan_name: Mapped[str] = col("planname")
    quoted_premium: Mapped[Optional[Decimal]] = col("quotedannualpremium")
    predicted_cost: Mapped[Optional[Decimal]] = col("predictedannualcost")
    chronic_risk_probability: Mapped[Optional[Decimal]] = col("chronicriskprobability")
    risk_tier: Mapped[Optional[str]] = col("risktier")
    bmi: Mapped[Optional[Decimal]] = col("bmi")
    smoker_status: Mapped[Optional[str]] = col("smokerstatus")
    chronic_count: Mapped[Optional[int]] = col("chronicdiseasecount")
    note_count: Mapped[Optional[int]] = col("notecount")
    note_risk_terms: Mapped[Optional[list[str]]] = col("noteriskterms", ARRAY(Text))
