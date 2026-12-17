-- Loads the synthetic test data produced by data_gen/generate_synthetic_data.py
-- Usage: psql sed 's|DATADIR|/path/to/data/load|' load_test_data.sql | psql
SET search_path = edm, health, quote, ml, analytics, ops, public;
\set ON_ERROR_STOP on

-- reference / lookup rows
INSERT INTO edm.PartyType VALUES ('PERSON','Natural person'),('ORG','Organisation'),('TRUST','Trust or estate');
INSERT INTO edm.CompanyCode VALUES ('COL','Columbus company','01'),('NY','New York company','02');
INSERT INTO edm.EmployeeClass VALUES ('FT','Full-time'),('PT','Part-time');
INSERT INTO edm.AdminRole VALUES ('HR','HR contact'),('PAY','Payroll contact');
INSERT INTO edm.ContractingPartyRole VALUES ('OWNER','Policy owner'),('PAYER','Premium payer'),('INSURED','Insured person');
INSERT INTO edm.AssociateRole VALUES ('AGENT','Agent'),('DSC','District Sales Coordinator'),('RSC','Regional Sales Coordinator'),('SSC','State Sales Coordinator'),('TD','Territory Director');
INSERT INTO edm.Level VALUES ('1','Agent','AG'),('2','Coordinator','CO'),('3','Director','DI');
INSERT INTO edm.AssocRelationType VALUES ('SPOUSE','Spouse'),('RECRUIT','Recruited by');
INSERT INTO edm.Product VALUES ('AH','Accident and Health'),('LIFE','Life insurance'),('FSA','Flexible Spending Account');
INSERT INTO edm.ProductSeries VALUES ('AH','Accident','Accident series'),('AH','CriticalIllness','Critical illness series'),
  ('AH','Hospital','Hospital indemnity'),('LIFE','Term','Term life'),('LIFE','Whole','Whole life');
INSERT INTO edm.ProductPlan VALUES
  ('AH','Accident','ACC-Basic','NAT','A1','Accident basic',5000,240),('AH','Accident','ACC-Plus','NAT','A2','Accident plus',10000,360),
  ('AH','CriticalIllness','CI-10K','NAT','C1','CI 10k',10000,300),('AH','CriticalIllness','CI-25K','NAT','C2','CI 25k',25000,620),
  ('AH','Hospital','HI-Daily','NAT','H1','Hospital daily',200,280),('LIFE','Term','Term-20','NAT','T20','20-year term',100000,420),
  ('LIFE','Whole','Whole-Basic','NAT','W1','Whole life basic',25000,900);
INSERT INTO edm.ProductRider VALUES
  ('AH','Accident','ACC-Basic','ACC-Core','NAT','Core',200),('AH','Accident','ACC-Basic','ACC-Wellness','NAT','Wellness',40),
  ('AH','Accident','ACC-Plus','ACC-Core','NAT','Core',280),('AH','Accident','ACC-Plus','ACC-Wellness','NAT','Wellness',40),('AH','Accident','ACC-Plus','ACC-Hospital','NAT','Hospital',60),
  ('AH','CriticalIllness','CI-10K','CI-Core','NAT','Core',250),('AH','CriticalIllness','CI-10K','CI-Cancer','NAT','Cancer',50),
  ('AH','CriticalIllness','CI-25K','CI-Core','NAT','Core',480),('AH','CriticalIllness','CI-25K','CI-Cancer','NAT','Cancer',80),('AH','CriticalIllness','CI-25K','CI-Heart','NAT','Heart',60),
  ('AH','Hospital','HI-Daily','HI-Core','NAT','Core',240),('AH','Hospital','HI-Daily','HI-ICU','NAT','ICU',40),
  ('LIFE','Term','Term-20','TERM-Core','NAT','Core',380),('LIFE','Term','Term-20','TERM-Waiver','NAT','Waiver of premium',40),
  ('LIFE','Whole','Whole-Basic','WL-Core','NAT','Core',820),('LIFE','Whole','Whole-Basic','WL-Child','NAT','Child rider',80);

\copy health.Health_Geography FROM 'DATADIR/health_geography.csv' WITH (FORMAT csv)
\copy health.Health_Measure FROM 'DATADIR/health_measure.csv' WITH (FORMAT csv)
\copy health.Regional_Health_Benchmark FROM 'DATADIR/regional_health_benchmark.csv' WITH (FORMAT csv)
\copy edm.Customer (PartyType,CustLastName,CustFirstName,CustMiddleInitial,CustSuffix,CustDOB,CustSalutation,CustMailAddress,Gender,SSN_TIN,SSNType,CustomerLegacyID,PreferredLanguage,StartDate,EndDate) FROM 'DATADIR/customer.csv' WITH (FORMAT csv)
\copy edm.CustomerAddress FROM 'DATADIR/customer_address.csv' WITH (FORMAT csv)
\copy edm.Account (CompanyCode,AccountName,AccountName2,LocationAddress1,LocationAddress2,LocationCity,LocationState,LocationZip,TaxIDNumber,NumberOfEmployees,ActivityStatus,ActivityStatusDate,GroupNumber,LegacyFlexID,AccountEstablishedDate,IndustryDescription,DualCompanyFlag,ComplexAccountFlag,DataConfidenceLevel) FROM 'DATADIR/account.csv' WITH (FORMAT csv)
\copy edm.BillingAccount (BAcctName,BAcctName2,BillingAddress1,BillingAddress2,BillingCity,BillingState,BillingZip,GroupNumber,TaxIDNumber,OnlineBillingFlag,ActivityStatus,ActivityStatusDate,BillingPhone,StartDate) FROM 'DATADIR/billing_account.csv' WITH (FORMAT csv)
\copy edm.Contract FROM 'DATADIR/contract.csv' WITH (FORMAT csv)
\copy edm.ContractingPartyInRole FROM 'DATADIR/cpir.csv' WITH (FORMAT csv)
\copy edm.ContractBenefit FROM 'DATADIR/contract_benefit.csv' WITH (FORMAT csv)
\copy edm.ContractPremium FROM 'DATADIR/contract_premium.csv' WITH (FORMAT csv)
\copy edm.BenefitForBenefittingParty FROM 'DATADIR/bfbp.csv' WITH (FORMAT csv)
\copy edm.Invoice FROM 'DATADIR/invoice.csv' WITH (FORMAT csv)
\copy edm.InvoiceDetail FROM 'DATADIR/invoice_detail.csv' WITH (FORMAT csv)
\copy health.Health_Risk_Profile FROM 'DATADIR/health_risk_profile.csv' WITH (FORMAT csv)
\copy health.Unstructured_Medical_Document (CustomerID,DataLakePath,FileFormat,FileSizeBytes,ContentHash,MedicalSpecialty,DocumentTitle,Description,DocumentDate,SourceSystem,SensitivityLevel,ProcessingStatus) FROM 'DATADIR/umd.csv' WITH (FORMAT csv)
\copy quote.Quote (QuoteDate,CustomerID,AccountID,ManagerContractID,LineOfBusiness,SeriesName,PlanName,QuoteStatus,BasePremium,RiskLoadingPct,QuotedAnnualPremium,PredictedAnnualCost,RiskTier,ModelVersion,UnderwritingDecision,ExpiryDate) FROM 'DATADIR/quote.csv' WITH (FORMAT csv)

INSERT INTO ops.Load_Log (TargetTable, SourcePath, SourceZone, RowsRead, RowsLoaded, RowsRejected, FinishedAt, Status)
SELECT 'health.health_risk_profile', 'gold/health_risk_profile/', 'GOLD', count(*), count(*), 0, now(), 'OK' FROM health.Health_Risk_Profile;
ANALYZE;
