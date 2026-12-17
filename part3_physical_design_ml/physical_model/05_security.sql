/* =====================================================================
   File 05: Security - roles, grants, row-level security
   Implements the Part II governance design (least privilege, minimum
   necessary, analysts read Gold/analytics only).
   On Azure, these roles are mapped to Microsoft Entra ID groups
   (pgaadauth_create_principal) so no passwords are stored in the DB.
   ===================================================================== */
SET search_path = edm, health, quote, ml, analytics, ops, public;

DO $$ BEGIN
  CREATE ROLE etl_writer   NOLOGIN;   -- Databricks / ADF pipelines
  CREATE ROLE quote_app    NOLOGIN;   -- quote-to-policy application service
  CREATE ROLE underwriter  NOLOGIN;   -- human underwriters (referrals)
  CREATE ROLE analyst_ro   NOLOGIN;   -- Power BI / data analysts
  CREATE ROLE ml_scoring   NOLOGIN;   -- batch scoring job
  CREATE ROLE phi_reader   NOLOGIN;   -- clinical-note access (restricted, audited)
EXCEPTION WHEN duplicate_object THEN NULL; END $$;

REVOKE ALL ON SCHEMA edm, health, quote, ml, analytics, ops FROM PUBLIC;

-- ETL: write everything except ML outputs
GRANT USAGE ON SCHEMA edm, health, quote, ops TO etl_writer;
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA edm, health, ops TO etl_writer;

-- Quote application: reads products/customers/risk, writes quotes & new contracts
GRANT USAGE ON SCHEMA edm, health, quote, ml, analytics TO quote_app;
GRANT SELECT ON ALL TABLES IN SCHEMA edm TO quote_app;
GRANT INSERT, UPDATE ON edm.Customer, edm.CustomerAddress, edm.Contract, edm.ContractingPartyInRole,
                        edm.ContractBenefit, edm.BenefitForBenefittingParty, edm.ContractPremium TO quote_app;
GRANT SELECT, INSERT, UPDATE ON ALL TABLES IN SCHEMA quote TO quote_app;
GRANT SELECT ON ml.Customer_Risk_Score, ml.Model_Registry, analytics.mv_customer_risk_snapshot TO quote_app;
GRANT INSERT ON health.Health_Risk_Profile TO quote_app;     -- health questionnaire answers

-- Underwriters: read risk detail, update quote decision only
GRANT USAGE ON SCHEMA edm, health, quote, ml, analytics TO underwriter;
GRANT SELECT ON ALL TABLES IN SCHEMA quote, ml TO underwriter;
GRANT SELECT ON health.Health_Risk_Profile, analytics.mv_customer_risk_snapshot TO underwriter;
GRANT UPDATE (QuoteStatus, UnderwritingDecision) ON quote.Quote TO underwriter;
-- Column-level grant on Customer: no SSN_TIN
GRANT SELECT (CustomerID, PartyType, CustLastName, CustFirstName, CustDOB, Gender, StartDate, EndDate) ON edm.Customer TO underwriter;

-- Analysts: analytics schema only (aggregates + catalog view w/o paths)
GRANT USAGE ON SCHEMA analytics TO analyst_ro;
GRANT SELECT ON ALL TABLES IN SCHEMA analytics TO analyst_ro;

-- ML scoring job
GRANT USAGE ON SCHEMA ml, health, edm TO ml_scoring;
GRANT SELECT ON health.Health_Risk_Profile, health.Regional_Health_Benchmark, health.Health_Geography TO ml_scoring;
GRANT SELECT, INSERT ON ml.Customer_Risk_Score, ml.Model_Registry TO ml_scoring;
GRANT UPDATE (NlpRiskTerms, NlpTopicCluster, ProcessingStatus) ON health.Unstructured_Medical_Document TO ml_scoring;
GRANT USAGE ON SCHEMA health TO phi_reader;
GRANT SELECT ON health.Unstructured_Medical_Document TO phi_reader, ml_scoring;

-- Row-level security on clinical-note metadata:
--  * RESTRICTED notes only visible to phi_reader
--  * everyone else sees PHI/INTERNAL/PUBLIC
ALTER TABLE health.Unstructured_Medical_Document ENABLE ROW LEVEL SECURITY;
CREATE POLICY p_umd_restricted ON health.Unstructured_Medical_Document
    FOR SELECT USING (SensitivityLevel <> 'RESTRICTED' OR pg_has_role(current_user, 'phi_reader', 'MEMBER'));
CREATE POLICY p_umd_ml_update ON health.Unstructured_Medical_Document
    FOR UPDATE TO ml_scoring USING (TRUE) WITH CHECK (TRUE);

-- Audit: every access to PHI tables is logged by the pgaudit extension
-- (enabled in 06_maintenance_azure.sql via server parameters).
