-- Reference data the application needs (products, roles, company, agents).
SET search_path = edm, health, quote, ml, analytics, ops, public;
INSERT INTO edm.PartyType VALUES ('PERSON','Natural person'),('ORG','Organisation'),('TRUST','Trust or estate') ON CONFLICT DO NOTHING;
INSERT INTO edm.CompanyCode VALUES ('COL','Columbus company','01'),('NY','New York company','02') ON CONFLICT DO NOTHING;
INSERT INTO edm.ContractingPartyRole VALUES ('OWNER','Policy owner'),('PAYER','Premium payer'),('INSURED','Insured person') ON CONFLICT DO NOTHING;
INSERT INTO edm.AssociateRole VALUES ('AGENT','Agent'),('DSC','District Sales Coordinator'),('RSC','Regional Sales Coordinator') ON CONFLICT DO NOTHING;
INSERT INTO edm.Level VALUES ('1','Agent','AG'),('2','Coordinator','CO') ON CONFLICT DO NOTHING;
INSERT INTO edm.Product VALUES ('AH','Accident and Health'),('LIFE','Life insurance') ON CONFLICT DO NOTHING;
INSERT INTO edm.ProductSeries VALUES ('AH','Accident','Accident series'),('AH','CriticalIllness','Critical illness series'),
  ('AH','Hospital','Hospital indemnity'),('LIFE','Term','Term life'),('LIFE','Whole','Whole life') ON CONFLICT DO NOTHING;
INSERT INTO edm.ProductPlan VALUES
  ('AH','Accident','ACC-Basic','NAT','A1','Accident insurance - basic',5000,240),
  ('AH','Accident','ACC-Plus','NAT','A2','Accident insurance - plus',10000,360),
  ('AH','CriticalIllness','CI-10K','NAT','C1','Critical illness - $10,000 lump sum',10000,300),
  ('AH','CriticalIllness','CI-25K','NAT','C2','Critical illness - $25,000 lump sum',25000,620),
  ('AH','Hospital','HI-Daily','NAT','H1','Hospital indemnity - $200 per day',200,280),
  ('LIFE','Term','Term-20','NAT','T20','20-year term life - $100,000',100000,420),
  ('LIFE','Whole','Whole-Basic','NAT','W1','Whole life - $25,000',25000,900) ON CONFLICT DO NOTHING;
INSERT INTO edm.ProductRider VALUES
  ('AH','Accident','ACC-Basic','ACC-Wellness','NAT','Annual wellness benefit',40),
  ('AH','Accident','ACC-Plus','ACC-Wellness','NAT','Annual wellness benefit',40),('AH','Accident','ACC-Plus','ACC-Hospital','NAT','Hospital admission benefit',60),
  ('AH','CriticalIllness','CI-10K','CI-Cancer','NAT','Cancer benefit',50),
  ('AH','CriticalIllness','CI-25K','CI-Cancer','NAT','Cancer benefit',80),('AH','CriticalIllness','CI-25K','CI-Heart','NAT','Heart attack / stroke benefit',60),
  ('AH','Hospital','HI-Daily','HI-ICU','NAT','Intensive-care daily benefit',40),
  ('LIFE','Term','Term-20','TERM-Waiver','NAT','Waiver of premium',40),
  ('LIFE','Whole','Whole-Basic','WL-Child','NAT','Child term rider',80) ON CONFLICT DO NOTHING;
-- a small sales hierarchy: one district coordinator with two agents
INSERT INTO edm.Territory VALUES ('EAST','2020-01-01',NULL) ON CONFLICT DO NOTHING;
INSERT INTO edm.StateOperation VALUES ('EAST','NEW YORK','NY','2020-01-01',NULL) ON CONFLICT DO NOTHING;
INSERT INTO edm.Region VALUES ('EAST','NEW YORK','METRO') ON CONFLICT DO NOTHING;
INSERT INTO edm.District VALUES ('EAST','NEW YORK','METRO','MANHATTAN','2020-01-01',NULL) ON CONFLICT DO NOTHING;
INSERT INTO edm.Associate (AssocLastName, AssocFirstName, AssocDOB, TenureDate)
SELECT * FROM (VALUES ('Rivera','Ana',DATE '1980-04-02',DATE '2015-03-01'),('Okafor','Daniel',DATE '1988-09-14',DATE '2019-06-01'),
                      ('Lindqvist','Maja',DATE '1991-01-23',DATE '2021-02-01')) v
WHERE NOT EXISTS (SELECT 1 FROM edm.Associate);
INSERT INTO edm.WritingNumber (CompanyCode, WritingNumber, AssociateID, IssueDate, Status, VestedFlag)
SELECT 'COL', 'WN' || AssociateID, AssociateID, DATE '2020-01-01', 'ACTV', TRUE FROM edm.Associate ON CONFLICT DO NOTHING;
INSERT INTO edm.ManagerContract (CompanyCode, WritingNumber, Level, Role, TerritoryName, StateOperationName, RegionName,
                                 DistrictName, ParentManagerContractID, SitCode, CommissionCode, StartDate)
SELECT 'COL', 'WN' || a.AssociateID, CASE WHEN a.AssocLastName = 'Rivera' THEN '2' ELSE '1' END,
       CASE WHEN a.AssocLastName = 'Rivera' THEN 'DSC' ELSE 'AGENT' END, 'EAST','NEW YORK','METRO','MANHATTAN', NULL,
       'S' || a.AssociateID, 'STD', DATE '2020-01-01'
FROM edm.Associate a WHERE NOT EXISTS (SELECT 1 FROM edm.ManagerContract);
UPDATE edm.ManagerContract SET ParentManagerContractID = (SELECT ManagerContractID FROM edm.ManagerContract WHERE Role = 'DSC')
WHERE Role = 'AGENT';
-- Base coverage of every plan, stored as rider 'BASE' so its premium can be a ContractPremium row
INSERT INTO edm.ProductRider (LineOfBusiness, SeriesName, PlanName, RiderName, RateBookLocationCode, Description, AnnualizedPremium)
SELECT LineOfBusiness, SeriesName, PlanName, 'BASE', 'NAT', 'Base coverage', AnnualizedPremium FROM edm.ProductPlan
ON CONFLICT DO NOTHING;
