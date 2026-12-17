/* =====================================================================
   File 02: Indexes
   Rules we followed (explained in report section 2.3):
   R1  PostgreSQL does NOT index foreign keys automatically. Every FK that
       is used in joins or in ON DELETE checks gets a B-tree index.
   R2  Composite indexes put the equality column first, then the range
       column (e.g. CustomerID, AssessmentDate DESC).
   R3  Covering indexes (INCLUDE) for the hottest read paths so the query
       is answered by an index-only scan.
   R4  Partial indexes when queries always filter on one value
       (e.g. only in-force contracts, only open quotes).
   R5  BRIN for very large, append-only, date-ordered data.
   R6  GIN for full-text, arrays and JSONB.
   Indexes created on a partitioned parent are created on every partition.
   ===================================================================== */
SET search_path = edm, health, quote, ml, analytics, ops, public;
CREATE EXTENSION IF NOT EXISTS pg_trgm;   -- allowed on Azure Flexible Server (azure.extensions)

-- ---------------- Customer area ----------------
CREATE INDEX ix_customer_partytype     ON edm.Customer (PartyType);                          -- R1
CREATE INDEX ix_customer_legacy        ON edm.Customer (CustomerLegacyID);                   -- Part II matching: customer_id -> CustomerLegacyID
CREATE INDEX ix_customer_lastname_trgm ON edm.Customer USING gin (CustLastName gin_trgm_ops); -- R6 fuzzy name search in the quote screen
CREATE INDEX ix_custaddr_current       ON edm.CustomerAddress (CustomerID) INCLUDE (CustState, CustZip)
                                       WHERE AnnualEndDate IS NULL;                          -- R3+R4 current address only
CREATE INDEX ix_custrel_related        ON edm.CustomerRelation (RelatedCustomerID);           -- R1 (2nd FK)

-- ---------------- Account area ----------------
CREATE INDEX ix_account_company        ON edm.Account (CompanyCode);
CREATE INDEX ix_account_state          ON edm.Account (LocationState, ActivityStatus);
CREATE INDEX ix_acctbill_billing       ON edm.Account_BillingAccount (BillingAccountID);
CREATE INDEX ix_acctrel_master         ON edm.AccountRelation (MasterAccountID);
CREATE INDEX ix_acctadmin_admin        ON edm.Acct_AcctAdmin (AdminID);
CREATE INDEX ix_acctmember_customer    ON edm.AccountMember (CustomerID);                    -- "which groups is this customer in?"
CREATE INDEX ix_acctmember_retention   ON edm.AccountMember (RetentionExpiryDate)
                                       WHERE RetentionExpiryDate IS NOT NULL;                -- nightly archive job (A4)

-- ---------------- Associate area ----------------
CREATE INDEX ix_writingnumber_assoc    ON edm.WritingNumber (AssociateID);
CREATE INDEX ix_mgrcontract_parent     ON edm.ManagerContract (ParentManagerContractID);      -- upline recursion
CREATE INDEX ix_mgrcontract_writing    ON edm.ManagerContract (CompanyCode, WritingNumber);
CREATE INDEX ix_mgrcontract_district   ON edm.ManagerContract (TerritoryName, StateOperationName, RegionName, DistrictName);
CREATE INDEX ix_acctassoc_mgr          ON edm.Account_Associate (ManagerContractID);
CREATE INDEX ix_assocrel_related       ON edm.AssocRelation (RelatedAssociateID);
CREATE INDEX ix_commbenef_customer     ON edm.CommissionBeneficiary (CustomerID);
CREATE INDEX ix_licwn_writing          ON edm.License_WritingNumber (CompanyCode, WritingNumber);

-- ---------------- Contract area ----------------
CREATE INDEX ix_contract_account       ON edm.Contract (AccountID) WHERE AccountID IS NOT NULL;
CREATE INDEX ix_contract_company       ON edm.Contract (CompanyCode);
-- R4: service screens and billing only look at in-force policies (~70% of rows
-- in production are lapsed/terminated history)
CREATE INDEX ix_contract_inforce       ON edm.Contract (LineOfBusiness, SeriesName, PlanName)
                                       INCLUDE (ModalPremium) WHERE InForceFlag;
-- "all policies of a customer" - the most frequent customer-service query
CREATE INDEX ix_cpir_customer          ON edm.ContractingPartyInRole (CustomerID, Role)
                                       INCLUDE (LineOfBusiness, SeriesName, PlanName, ContractNumber);  -- R3
CREATE INDEX ix_bfbp_customer          ON edm.BenefitForBenefittingParty (CustomerID);
CREATE INDEX ix_contractbenefit_rider  ON edm.ContractBenefit (LineOfBusiness, SeriesName, PlanName, RiderName);
CREATE INDEX ix_premmgmt_manager       ON edm.Premium_MgmtContract (ManagerContractID);       -- commission statements per agent
CREATE INDEX ix_coordpos_district      ON edm.CoordPosition_ProductionAsset (TerritoryName, StateOperationName, RegionName, DistrictName, StartDate);

-- ---------------- Billing area (partitioned) ----------------
CREATE INDEX ix_invoice_customer       ON edm.Invoice (CustomerID) WHERE CustomerID IS NOT NULL;
CREATE INDEX ix_invoice_unpaid         ON edm.Invoice (DueDate) WHERE PaidDate IS NULL;      -- R4 dunning / grace-period job
CREATE INDEX ix_invdetail_contract     ON edm.InvoiceDetail (LineOfBusiness, SeriesName, PlanName, ContractNumber);
CREATE INDEX brin_invoice_rundate      ON edm.Invoice USING brin (RunDate);                   -- R5 rows arrive in RunDate order

-- ---------------- Health area ----------------
CREATE INDEX ix_hrp_geo                ON health.Health_Risk_Profile (GeoID);
-- R2+R3: "latest assessment for a customer" used by quote pricing
CREATE INDEX ix_hrp_customer_latest    ON health.Health_Risk_Profile (CustomerID, AssessmentDate DESC)
                                       INCLUDE (BMI, SmokerStatus, ChronicDiseaseCount, AnnualMedicalCostUSD);
CREATE INDEX ix_hrp_chronic            ON health.Health_Risk_Profile (ChronicDiseaseCount) WHERE ChronicDiseaseCount >= 2;
CREATE INDEX ix_geo_parent             ON health.Health_Geography (ParentGeoID);
CREATE INDEX ix_geo_state              ON health.Health_Geography (StateAbbr, GeoLevel);
CREATE INDEX ix_rhb_measure            ON health.Regional_Health_Benchmark (MeasureID, Year) INCLUDE (GeoID, DataValue);
CREATE INDEX ix_umd_customer           ON health.Unstructured_Medical_Document (CustomerID, DocumentDate DESC);
CREATE INDEX ix_umd_specialty          ON health.Unstructured_Medical_Document (MedicalSpecialty);
CREATE INDEX gin_umd_search            ON health.Unstructured_Medical_Document USING gin (SearchVector);   -- R6 clinical note search
CREATE INDEX gin_umd_riskterms         ON health.Unstructured_Medical_Document USING gin (NlpRiskTerms);   -- R6 "notes mentioning diabetes"
CREATE UNIQUE INDEX ux_umd_hash        ON health.Unstructured_Medical_Document (ContentHash);              -- duplicate-file guard

-- ---------------- Part III ----------------
CREATE INDEX ix_quote_customer         ON quote.Quote (CustomerID, QuoteDate DESC);
CREATE INDEX ix_quote_open             ON quote.Quote (ExpiryDate) WHERE QuoteStatus IN ('PRICED','REFERRED','ACCEPTED');  -- R4
CREATE INDEX ix_quote_agent            ON quote.Quote (ManagerContractID, QuoteDate);
CREATE INDEX ix_quote_contract         ON quote.Quote (LineOfBusiness, SeriesName, PlanName, ContractNumber) WHERE ContractNumber IS NOT NULL;
CREATE INDEX ix_crs_latest             ON ml.Customer_Risk_Score (CustomerID, ScoreDate DESC)
                                       INCLUDE (PredictedAnnualCostUSD, ChronicRiskProbability, RiskTier);
CREATE INDEX ix_crs_tier               ON ml.Customer_Risk_Score (RiskTier, ScoreDate);
CREATE INDEX gin_crs_factors           ON ml.Customer_Risk_Score USING gin (TopFactors jsonb_path_ops);
CREATE INDEX ix_loadlog_table          ON ops.Load_Log (TargetTable, StartedAt DESC);
