/* =====================================================================
   Project Part III - Physical Database Design
   Team: Sharanya Chaudhuri, Denise Thuong   (CSCI-GA.2433-001)
   Target: PostgreSQL 16 (Azure Database for PostgreSQL - Flexible Server)
   Tested locally on PostgreSQL 16.15.

   File 01: schemas, tables, keys, constraints, partitioning.
   Run order: 01 -> 02 -> 03 -> 04 -> 05 -> 06
   ===================================================================== */

-- ---------------------------------------------------------------------
-- Schemas = subject areas. Separate schemas let us grant access per area
-- (for example, analysts never get USAGE on the health schema's raw
-- tables, only on the analytics views).
-- ---------------------------------------------------------------------
CREATE SCHEMA IF NOT EXISTS edm;        -- Part I enterprise data model
CREATE SCHEMA IF NOT EXISTS health;     -- Part II health / risk extension
CREATE SCHEMA IF NOT EXISTS quote;      -- Part III quote-to-policy workflow
CREATE SCHEMA IF NOT EXISTS ml;         -- Part III machine-learning outputs
CREATE SCHEMA IF NOT EXISTS analytics;  -- materialized views for BI
CREATE SCHEMA IF NOT EXISTS ops;        -- load log / lineage

SET search_path = edm, health, quote, ml, analytics, ops, public;

/* =====================================================================
   PRODUCT AREA
   Small reference tables, read on every quote. Default heap storage,
   fillfactor 100 (almost never updated).
   ===================================================================== */
CREATE TABLE edm.Product (
    LineOfBusiness   VARCHAR(20)  PRIMARY KEY,
    Description      VARCHAR(255)
) WITH (fillfactor = 100);

CREATE TABLE edm.ProductSeries (
    LineOfBusiness   VARCHAR(20)  NOT NULL REFERENCES edm.Product,
    SeriesName       VARCHAR(40)  NOT NULL,
    Description      VARCHAR(255),
    PRIMARY KEY (LineOfBusiness, SeriesName)
) WITH (fillfactor = 100);

CREATE TABLE edm.ProductPlan (
    LineOfBusiness       VARCHAR(20)  NOT NULL,
    SeriesName           VARCHAR(40)  NOT NULL,
    PlanName             VARCHAR(40)  NOT NULL,
    RatebookLocationCode VARCHAR(10),
    PlanCode             VARCHAR(10),
    Description          VARCHAR(255),
    Benefit              NUMERIC(12,2) CHECK (Benefit >= 0),
    AnnualizedPremium    NUMERIC(12,2) CHECK (AnnualizedPremium >= 0),
    PRIMARY KEY (LineOfBusiness, SeriesName, PlanName),
    FOREIGN KEY (LineOfBusiness, SeriesName) REFERENCES edm.ProductSeries
) WITH (fillfactor = 100);

CREATE TABLE edm.ProductRider (
    LineOfBusiness       VARCHAR(20)  NOT NULL,
    SeriesName           VARCHAR(40)  NOT NULL,
    PlanName             VARCHAR(40)  NOT NULL,
    RiderName            VARCHAR(40)  NOT NULL,
    RateBookLocationCode VARCHAR(10),
    Description          VARCHAR(255),
    AnnualizedPremium    NUMERIC(12,2) CHECK (AnnualizedPremium >= 0),
    PRIMARY KEY (LineOfBusiness, SeriesName, PlanName, RiderName),
    FOREIGN KEY (LineOfBusiness, SeriesName, PlanName) REFERENCES edm.ProductPlan
) WITH (fillfactor = 100);

/* =====================================================================
   CUSTOMER AREA
   ===================================================================== */
CREATE TABLE edm.PartyType (
    PartyType    VARCHAR(10) PRIMARY KEY,          -- PERSON, ORG, TRUST
    Description  VARCHAR(255)
);

CREATE TABLE edm.Customer (
    CustomerID         BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    PartyType          VARCHAR(10) NOT NULL REFERENCES edm.PartyType,
    CustLastName       VARCHAR(60) NOT NULL,
    CustFirstName      VARCHAR(60),                 -- NULL if not a person (A2)
    CustMiddleInitial  CHAR(1),
    CustSuffix         VARCHAR(10),
    CustDOB            DATE,                        -- NULL if not a person (A2)
    CustSalutation     VARCHAR(20),
    CustMailAddress    VARCHAR(120),
    Gender             CHAR(1) CHECK (Gender IN ('M','F','X','U')),
    SSN_TIN            VARCHAR(11),                 -- masked by column grants
    SSNType            VARCHAR(5),
    CustomerLegacyID   VARCHAR(30),
    PreferredLanguage  VARCHAR(20),
    StartDate          DATE NOT NULL DEFAULT CURRENT_DATE,
    EndDate            DATE,
    CHECK (EndDate IS NULL OR EndDate >= StartDate),
    -- A person must have first name and DOB (Part I amendment A2)
    CHECK (PartyType <> 'PERSON' OR (CustFirstName IS NOT NULL AND CustDOB IS NOT NULL))
) WITH (fillfactor = 90);
-- Natural (alternate) key from the blueprint. NULLS NOT DISTINCT so two
-- organisations with the same name and NULL DOB are still blocked (PG15+).
ALTER TABLE edm.Customer ADD CONSTRAINT ak_customer
    UNIQUE NULLS NOT DISTINCT (CustLastName, CustFirstName, CustMiddleInitial, CustSuffix, CustDOB);

CREATE TABLE edm.CustomerAlias (
    CustomerID         BIGINT NOT NULL REFERENCES edm.Customer ON DELETE CASCADE,
    AliasSeq           SMALLINT NOT NULL,
    AliasLastName      VARCHAR(60),
    AliasFirstName     VARCHAR(60),
    AliasMiddleInitial CHAR(1),
    AliasSuffix        VARCHAR(10),
    AliasDOB           DATE,
    AliasSalutation    VARCHAR(20),
    AliaseMailAddress  VARCHAR(120),
    Gender             CHAR(1),
    SSN_TIN            VARCHAR(11),
    SSNType            VARCHAR(5),
    PRIMARY KEY (CustomerID, AliasSeq)
);

CREATE TABLE edm.CustomerAddress (
    CustomerID       BIGINT NOT NULL REFERENCES edm.Customer ON DELETE CASCADE,
    AnnualStartDate  DATE   NOT NULL,
    CustAddress1     VARCHAR(100),
    CustAddress2     VARCHAR(100),
    CustCity         VARCHAR(60),
    CustState        CHAR(2),
    CustZip          VARCHAR(10),                  -- text keeps leading zeros
    AnnualEndDate    DATE,
    PRIMARY KEY (CustomerID, AnnualStartDate),
    CHECK (AnnualEndDate IS NULL OR AnnualEndDate >= AnnualStartDate)
);

CREATE TABLE edm.CustomerRelation (
    CustomerID         BIGINT NOT NULL REFERENCES edm.Customer,
    RelatedCustomerID  BIGINT NOT NULL REFERENCES edm.Customer,
    RelationToCustomer VARCHAR(30),
    StartDate          DATE,
    EndDate            DATE,
    PRIMARY KEY (CustomerID, RelatedCustomerID),
    CHECK (CustomerID <> RelatedCustomerID)
);

/* =====================================================================
   ACCOUNT AREA
   ===================================================================== */
CREATE TABLE edm.CompanyCode (
    CompanyCode        VARCHAR(5) PRIMARY KEY,     -- e.g. COL, NY
    CompanyName        VARCHAR(60) NOT NULL,
    LegacyCompanyNo    VARCHAR(10)
);

CREATE TABLE edm.Account (
    AccountID              BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    CompanyCode            VARCHAR(5)  NOT NULL REFERENCES edm.CompanyCode,
    AccountName            VARCHAR(100) NOT NULL,
    AccountName2           VARCHAR(100),
    LocationAddress1       VARCHAR(100) NOT NULL,
    LocationAddress2       VARCHAR(100),
    LocationCity           VARCHAR(60)  NOT NULL,
    LocationState          CHAR(2)      NOT NULL,
    LocationZip            VARCHAR(10)  NOT NULL,
    TaxIDNumber            VARCHAR(11),
    NumberOfEmployees      INTEGER CHECK (NumberOfEmployees >= 0),
    ActivityStatus         VARCHAR(5),
    ActivityStatusDate     DATE,
    GroupNumber            VARCHAR(20),
    LegacyFlexID           VARCHAR(30),
    AccountEstablishedDate DATE,
    IndustryDescription    VARCHAR(255),
    DualCompanyFlag        BOOLEAN DEFAULT FALSE,
    ComplexAccountFlag     BOOLEAN DEFAULT FALSE,
    DataConfidenceLevel    VARCHAR(5),
    CONSTRAINT ak_account UNIQUE NULLS NOT DISTINCT
        (CompanyCode, AccountName, AccountName2, LocationAddress1, LocationAddress2,
         LocationCity, LocationState, LocationZip)
) WITH (fillfactor = 90);

CREATE TABLE edm.AdminRole (
    AdminRole        VARCHAR(10) PRIMARY KEY,
    AdminDescription VARCHAR(255)
);

CREATE TABLE edm.AcctAdmin (
    AdminID           BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    AdminLastName     VARCHAR(60) NOT NULL,
    AdminFirstName    VARCHAR(60),
    AdminMiddleInitial CHAR(1),
    AdminSuffix       VARCHAR(10),
    AdminAddress1     VARCHAR(100),
    AdminAddress2     VARCHAR(100),
    AdminCity         VARCHAR(60),
    AdminState        CHAR(2),
    AdminZip          VARCHAR(10),
    Phone             VARCHAR(20),
    FaxNumber         VARCHAR(20),
    Gender            CHAR(1),
    EMailAddress      VARCHAR(120)
);

CREATE TABLE edm.Acct_AcctAdmin (
    AccountID  BIGINT      NOT NULL REFERENCES edm.Account,
    AdminID    BIGINT      NOT NULL REFERENCES edm.AcctAdmin,
    AdminRole  VARCHAR(10) NOT NULL REFERENCES edm.AdminRole,
    PRIMARY KEY (AccountID, AdminID, AdminRole)
);

CREATE TABLE edm.EmployeeClass (
    EmployeeClass VARCHAR(10) PRIMARY KEY,
    Description   VARCHAR(255)
);

CREATE TABLE edm.BillingAccount (
    BillingAccountID   BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    BAcctName          VARCHAR(100) NOT NULL,
    BAcctName2         VARCHAR(100),
    BillingAddress1    VARCHAR(100) NOT NULL,
    BillingAddress2    VARCHAR(100),
    BillingCity        VARCHAR(60)  NOT NULL,
    BillingState       CHAR(2)      NOT NULL,
    BillingZip         VARCHAR(10)  NOT NULL,
    GroupNumber        VARCHAR(20),
    TaxIDNumber        VARCHAR(11),
    OnlineBillingFlag  BOOLEAN DEFAULT FALSE,
    ActivityStatus     VARCHAR(5),
    ActivityStatusDate DATE,
    BillingPhone       VARCHAR(20),
    StartDate          DATE,
    CONSTRAINT ak_billingaccount UNIQUE NULLS NOT DISTINCT
        (BAcctName, BAcctName2, BillingAddress1, BillingAddress2, BillingCity, BillingState, BillingZip)
);

CREATE TABLE edm.Account_BillingAccount (
    AccountID              BIGINT      NOT NULL REFERENCES edm.Account,
    BillingAccountID       BIGINT      NOT NULL REFERENCES edm.BillingAccount,
    RelationshipType       VARCHAR(10) NOT NULL,
    EmployeeClass          VARCHAR(10) NOT NULL REFERENCES edm.EmployeeClass,  -- A3
    StartDate              DATE        NOT NULL,
    BillingFrequency       VARCHAR(5),
    NonBillableMonths      SMALLINT,
    EnrollmentPeriodLength SMALLINT,
    AccountType            VARCHAR(5),
    PaymentCardFlag        BOOLEAN,
    SinglePointBillingFlag BOOLEAN,
    ContributionPercentage NUMERIC(5,2) CHECK (ContributionPercentage BETWEEN 0 AND 100),
    GracePeriodLength      SMALLINT,
    PRIMARY KEY (AccountID, BillingAccountID, RelationshipType, EmployeeClass, StartDate)
);

CREATE TABLE edm.AccountRelation (
    AccountID        BIGINT      NOT NULL REFERENCES edm.Account,
    MasterAccountID  BIGINT      NOT NULL REFERENCES edm.Account,
    RelationshipType VARCHAR(10) NOT NULL,
    RelationTypeDate DATE,
    PRIMARY KEY (AccountID, MasterAccountID, RelationshipType),
    CHECK (AccountID <> MasterAccountID)
);

CREATE TABLE edm.AccountLegacyAlias (
    AccountID          BIGINT      NOT NULL REFERENCES edm.Account,
    AliasSource        VARCHAR(10) NOT NULL,
    AliasID            VARCHAR(30) NOT NULL,
    AliasName          VARCHAR(100),
    AliasAddress1      VARCHAR(100),
    AliasAddress2      VARCHAR(100),
    AliasCity          VARCHAR(60),
    AliasState         CHAR(2),
    AliasZip           VARCHAR(10),
    AliasPhone         VARCHAR(20),
    AliasEMailAddress  VARCHAR(120),
    AliasFax           VARCHAR(20),
    PRIMARY KEY (AccountID, AliasSource, AliasID)
);

CREATE TABLE edm.AccountMember (
    AccountID            BIGINT NOT NULL REFERENCES edm.Account,
    CustomerID           BIGINT NOT NULL REFERENCES edm.Customer,
    StartDate            DATE   NOT NULL,
    EndDate              DATE,
    -- A4: derived = EndDate + retention period (7 years). Stored generated
    -- column so archiving jobs can use an index on it.
    RetentionExpiryDate  DATE GENERATED ALWAYS AS ((EndDate + INTERVAL '7 years')::date) STORED,
    FSAContributionAmount NUMERIC(10,2) CHECK (FSAContributionAmount >= 0),
    PRIMARY KEY (AccountID, CustomerID, StartDate)
);

/* =====================================================================
   ASSOCIATE AREA
   ===================================================================== */
CREATE TABLE edm.Territory (
    TerritoryName VARCHAR(40) PRIMARY KEY,
    StartDate DATE, EndDate DATE
);
CREATE TABLE edm.StateOperation (
    TerritoryName      VARCHAR(40) NOT NULL REFERENCES edm.Territory,
    StateOperationName VARCHAR(40) NOT NULL,
    StateCode CHAR(2), StartDate DATE, EndDate DATE,
    PRIMARY KEY (TerritoryName, StateOperationName)
);
CREATE TABLE edm.Region (
    TerritoryName      VARCHAR(40) NOT NULL,
    StateOperationName VARCHAR(40) NOT NULL,
    RegionName         VARCHAR(40) NOT NULL,
    PRIMARY KEY (TerritoryName, StateOperationName, RegionName),
    FOREIGN KEY (TerritoryName, StateOperationName) REFERENCES edm.StateOperation
);
CREATE TABLE edm.District (
    TerritoryName      VARCHAR(40) NOT NULL,
    StateOperationName VARCHAR(40) NOT NULL,
    RegionName         VARCHAR(40) NOT NULL,
    DistrictName       VARCHAR(40) NOT NULL,
    StartDate DATE, EndDate DATE,
    PRIMARY KEY (TerritoryName, StateOperationName, RegionName, DistrictName),
    FOREIGN KEY (TerritoryName, StateOperationName, RegionName) REFERENCES edm.Region
);

CREATE TABLE edm.Associate (
    AssociateID       BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    AssocLastName     VARCHAR(60) NOT NULL,
    AssocFirstName    VARCHAR(60) NOT NULL,
    AssocMiddleInitial CHAR(1),
    AssocSuffix       VARCHAR(10),
    AssocDOB          DATE NOT NULL,
    TenureDate        DATE,
    DeceasedDate      DATE,                                    -- A1
    CONSTRAINT ak_associate UNIQUE NULLS NOT DISTINCT
        (AssocLastName, AssocFirstName, AssocMiddleInitial, AssocSuffix, AssocDOB)
);

CREATE TABLE edm.AssocRelationType (                           -- A6
    RelationType VARCHAR(10) PRIMARY KEY,
    Description  VARCHAR(255)
);
CREATE TABLE edm.AssocRelation (
    AssociateID          BIGINT NOT NULL REFERENCES edm.Associate,
    RelatedAssociateID   BIGINT NOT NULL REFERENCES edm.Associate,
    RelationType         VARCHAR(10) NOT NULL REFERENCES edm.AssocRelationType,
    RelationTypeStopDate DATE,
    PRIMARY KEY (AssociateID, RelatedAssociateID, RelationType),
    CHECK (AssociateID <> RelatedAssociateID)
);

CREATE TABLE edm.WritingNumber (
    CompanyCode       VARCHAR(5)  NOT NULL REFERENCES edm.CompanyCode,
    WritingNumber     VARCHAR(20) NOT NULL,
    AssociateID       BIGINT      NOT NULL REFERENCES edm.Associate,
    IssueDate         DATE,
    Status            VARCHAR(5),
    VestedFlag        BOOLEAN,
    TerminationDate   DATE,
    ReinstatementDate DATE,
    PRIMARY KEY (CompanyCode, WritingNumber)
);

CREATE TABLE edm.License (
    LineOfBusiness VARCHAR(20) NOT NULL REFERENCES edm.Product,
    LicenseState   CHAR(2)     NOT NULL,
    LicenseNumber  VARCHAR(20) NOT NULL,
    IssueDate      DATE,
    ExpirationDate DATE,
    PRIMARY KEY (LineOfBusiness, LicenseState, LicenseNumber)
);
CREATE TABLE edm.License_WritingNumber (
    LineOfBusiness VARCHAR(20) NOT NULL,
    LicenseState   CHAR(2)     NOT NULL,
    LicenseNumber  VARCHAR(20) NOT NULL,
    CompanyCode    VARCHAR(5)  NOT NULL,
    WritingNumber  VARCHAR(20) NOT NULL,
    PRIMARY KEY (LineOfBusiness, LicenseState, LicenseNumber, CompanyCode, WritingNumber),
    FOREIGN KEY (LineOfBusiness, LicenseState, LicenseNumber) REFERENCES edm.License,
    FOREIGN KEY (CompanyCode, WritingNumber) REFERENCES edm.WritingNumber
);

CREATE TABLE edm.CommissionBeneficiary (                       -- A1
    AssociateID      BIGINT NOT NULL REFERENCES edm.Associate,
    CustomerID       BIGINT NOT NULL REFERENCES edm.Customer,
    StartDate        DATE   NOT NULL,
    SharePercentage  NUMERIC(5,2) NOT NULL CHECK (SharePercentage > 0 AND SharePercentage <= 100),
    EndDate          DATE,
    LegalDocumentID  VARCHAR(30),
    PRIMARY KEY (AssociateID, CustomerID, StartDate)
);

CREATE TABLE edm.AssociateRole (
    Role        VARCHAR(10) PRIMARY KEY,         -- DSC, RSC, SSC, TD, AGENT
    Description VARCHAR(255)
);
CREATE TABLE edm.Level (
    Level             VARCHAR(5) PRIMARY KEY,
    LevelName         VARCHAR(40),
    LevelAbbreviation VARCHAR(10)
);

CREATE TABLE edm.ManagerContract (                 -- the "SitCode"
    ManagerContractID       BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    CompanyCode             VARCHAR(5)  NOT NULL,
    WritingNumber           VARCHAR(20) NOT NULL,
    Level                   VARCHAR(5)  NOT NULL REFERENCES edm.Level,
    Role                    VARCHAR(10) NOT NULL REFERENCES edm.AssociateRole,
    TerritoryName           VARCHAR(40),
    StateOperationName      VARCHAR(40),
    RegionName              VARCHAR(40),
    DistrictName            VARCHAR(40),
    ParentManagerContractID BIGINT REFERENCES edm.ManagerContract,   -- upline
    SitCode                 VARCHAR(10) NOT NULL UNIQUE,              -- AK
    ContractType            VARCHAR(5),
    ContractSignDate        DATE,
    ContractProcessDate     DATE,
    IssueDate               DATE,
    CommissionCode          VARCHAR(5),
    StartDate               DATE,
    EndDate                 DATE,
    FOREIGN KEY (CompanyCode, WritingNumber) REFERENCES edm.WritingNumber,
    FOREIGN KEY (TerritoryName, StateOperationName, RegionName, DistrictName) REFERENCES edm.District,
    CHECK (ParentManagerContractID IS NULL OR ParentManagerContractID <> ManagerContractID)
);

CREATE TABLE edm.Account_Associate (
    AccountID         BIGINT NOT NULL REFERENCES edm.Account,
    ManagerContractID BIGINT NOT NULL REFERENCES edm.ManagerContract,
    StartDate         DATE   NOT NULL,
    Role              VARCHAR(10) REFERENCES edm.AssociateRole,
    StopDate          DATE,
    PRIMARY KEY (AccountID, ManagerContractID, StartDate)
);

/* =====================================================================
   CONTRACT AREA
   Contract keeps the blueprint's natural key (product + ContractNumber).
   ===================================================================== */
CREATE TABLE edm.ContractingPartyRole (
    Role        VARCHAR(10) PRIMARY KEY,         -- OWNER, PAYER, INSURED
    Description VARCHAR(255)
);

CREATE TABLE edm.Contract (
    LineOfBusiness     VARCHAR(20) NOT NULL,
    SeriesName         VARCHAR(40) NOT NULL,
    PlanName           VARCHAR(40) NOT NULL,
    ContractNumber     VARCHAR(20) NOT NULL,
    AccountID          BIGINT REFERENCES edm.Account,       -- NULL = individual policy
    CompanyCode        VARCHAR(5) NOT NULL REFERENCES edm.CompanyCode,
    ActivityStatus     VARCHAR(5) NOT NULL DEFAULT 'PEND'
                       CHECK (ActivityStatus IN ('PEND','ACTV','SUSP','LAPS','TERM','DECL')),
    ActivityStatusDate DATE,
    CoverageType       VARCHAR(5),
    BillingMethod      VARCHAR(5),
    ExpirationDate     DATE,
    InForceFlag        BOOLEAN NOT NULL DEFAULT FALSE,
    PayUpDate          DATE,
    Duration           SMALLINT,
    Language           VARCHAR(20),
    ModalPremium       NUMERIC(12,2) CHECK (ModalPremium >= 0),
    SuspendCode        VARCHAR(5),
    ExceptionCode      VARCHAR(5),
    PRIMARY KEY (LineOfBusiness, SeriesName, PlanName, ContractNumber),
    FOREIGN KEY (LineOfBusiness, SeriesName, PlanName) REFERENCES edm.ProductPlan
) WITH (fillfactor = 85);   -- status columns are updated in place (HOT updates)

CREATE TABLE edm.ContractingPartyInRole (
    LineOfBusiness VARCHAR(20) NOT NULL,
    SeriesName     VARCHAR(40) NOT NULL,
    PlanName       VARCHAR(40) NOT NULL,
    ContractNumber VARCHAR(20) NOT NULL,
    CustomerID     BIGINT      NOT NULL REFERENCES edm.Customer,
    Role           VARCHAR(10) NOT NULL REFERENCES edm.ContractingPartyRole,
    PRIMARY KEY (LineOfBusiness, SeriesName, PlanName, ContractNumber, CustomerID, Role),
    FOREIGN KEY (LineOfBusiness, SeriesName, PlanName, ContractNumber) REFERENCES edm.Contract ON DELETE CASCADE
);

CREATE TABLE edm.ContractBenefit (
    LineOfBusiness          VARCHAR(20) NOT NULL,
    SeriesName              VARCHAR(40) NOT NULL,
    PlanName                VARCHAR(40) NOT NULL,
    ContractNumber          VARCHAR(20) NOT NULL,
    RiderName               VARCHAR(40) NOT NULL,
    PolicyCountContribution NUMERIC(5,2),
    EffectiveDate           DATE,                                   -- A5
    TerminationDate         DATE,                                   -- A5
    PRIMARY KEY (LineOfBusiness, SeriesName, PlanName, ContractNumber, RiderName),
    FOREIGN KEY (LineOfBusiness, SeriesName, PlanName, ContractNumber) REFERENCES edm.Contract ON DELETE CASCADE,
    FOREIGN KEY (LineOfBusiness, SeriesName, PlanName, RiderName) REFERENCES edm.ProductRider,
    CHECK (TerminationDate IS NULL OR TerminationDate >= EffectiveDate)
);

CREATE TABLE edm.BenefitForBenefittingParty (
    LineOfBusiness VARCHAR(20) NOT NULL,
    SeriesName     VARCHAR(40) NOT NULL,
    PlanName       VARCHAR(40) NOT NULL,
    ContractNumber VARCHAR(20) NOT NULL,
    RiderName      VARCHAR(40) NOT NULL,
    CustomerID     BIGINT      NOT NULL REFERENCES edm.Customer,
    PRIMARY KEY (LineOfBusiness, SeriesName, PlanName, ContractNumber, RiderName, CustomerID),
    FOREIGN KEY (LineOfBusiness, SeriesName, PlanName, ContractNumber, RiderName)
        REFERENCES edm.ContractBenefit ON DELETE CASCADE
);

CREATE TABLE edm.ContractPremium (
    LineOfBusiness    VARCHAR(20) NOT NULL,
    SeriesName        VARCHAR(40) NOT NULL,
    PlanName          VARCHAR(40) NOT NULL,
    ContractNumber    VARCHAR(20) NOT NULL,
    RiderName         VARCHAR(40) NOT NULL,
    PremiumCode       VARCHAR(10) NOT NULL,
    AnnualizedPremium NUMERIC(12,2) NOT NULL CHECK (AnnualizedPremium >= 0),
    ProcessDate       DATE,
    AppSignDate       DATE,
    PRIMARY KEY (LineOfBusiness, SeriesName, PlanName, ContractNumber, RiderName, PremiumCode),
    FOREIGN KEY (LineOfBusiness, SeriesName, PlanName, ContractNumber, RiderName)
        REFERENCES edm.ContractBenefit ON DELETE CASCADE
);

CREATE TABLE edm.Premium_MgmtContract (
    LineOfBusiness    VARCHAR(20) NOT NULL,
    SeriesName        VARCHAR(40) NOT NULL,
    PlanName          VARCHAR(40) NOT NULL,
    ContractNumber    VARCHAR(20) NOT NULL,
    RiderName         VARCHAR(40) NOT NULL,
    PremiumCode       VARCHAR(10) NOT NULL,
    ManagerContractID BIGINT      NOT NULL REFERENCES edm.ManagerContract,
    Amount            NUMERIC(12,2),
    CommissionRate    NUMERIC(5,4) CHECK (CommissionRate BETWEEN 0 AND 1),
    PRIMARY KEY (LineOfBusiness, SeriesName, PlanName, ContractNumber, RiderName, PremiumCode, ManagerContractID),
    FOREIGN KEY (LineOfBusiness, SeriesName, PlanName, ContractNumber, RiderName, PremiumCode)
        REFERENCES edm.ContractPremium ON DELETE CASCADE
);

CREATE TABLE edm.CoordPosition_ProductionAsset (
    LineOfBusiness     VARCHAR(20) NOT NULL,
    SeriesName         VARCHAR(40) NOT NULL,
    PlanName           VARCHAR(40) NOT NULL,
    ContractNumber     VARCHAR(20) NOT NULL,
    RiderName          VARCHAR(40) NOT NULL,
    PremiumCode        VARCHAR(10) NOT NULL,
    TerritoryName      VARCHAR(40) NOT NULL,
    StateOperationName VARCHAR(40) NOT NULL,
    RegionName         VARCHAR(40) NOT NULL,
    DistrictName       VARCHAR(40) NOT NULL,
    StartDate          DATE        NOT NULL,
    ProductionCreditSplitPercentage NUMERIC(5,2) CHECK (ProductionCreditSplitPercentage BETWEEN 0 AND 100),
    PRIMARY KEY (LineOfBusiness, SeriesName, PlanName, ContractNumber, RiderName, PremiumCode,
                 TerritoryName, StateOperationName, RegionName, DistrictName, StartDate),
    FOREIGN KEY (LineOfBusiness, SeriesName, PlanName, ContractNumber, RiderName, PremiumCode)
        REFERENCES edm.ContractPremium ON DELETE CASCADE,
    FOREIGN KEY (TerritoryName, StateOperationName, RegionName, DistrictName) REFERENCES edm.District
);

/* =====================================================================
   BILLING AREA  -  HASH-PARTITIONED
   Invoice and InvoiceDetail are the largest, fastest-growing tables
   (one row per bill line per month). Both are hash-partitioned on
   BillingAccountID with the SAME modulus, so:
     * a lookup for one billing account touches 1 of 8 partitions,
     * Invoice JOIN InvoiceDetail can run as a partition-wise join,
     * VACUUM / index rebuilds work on 1/8 of the data at a time.
   ===================================================================== */
CREATE TABLE edm.Invoice (
    BillingAccountID BIGINT      NOT NULL REFERENCES edm.BillingAccount,
    InvoiceNumber    VARCHAR(20) NOT NULL,
    CustomerID       BIGINT      REFERENCES edm.Customer,     -- 0..1 (list bill vs individual)
    PaidDate         DATE,
    DueDate          DATE NOT NULL,
    RunDate          DATE NOT NULL,
    PRIMARY KEY (BillingAccountID, InvoiceNumber)
) PARTITION BY HASH (BillingAccountID);

CREATE TABLE edm.InvoiceDetail (
    BillingAccountID      BIGINT      NOT NULL,
    InvoiceNumber         VARCHAR(20) NOT NULL,
    InvoiceLineNumber     INTEGER     NOT NULL,
    LineOfBusiness        VARCHAR(20) NOT NULL,
    SeriesName            VARCHAR(40) NOT NULL,
    PlanName              VARCHAR(40) NOT NULL,
    ContractNumber        VARCHAR(20) NOT NULL,
    DetailID              BIGINT,
    ConversionPendingFlag BOOLEAN DEFAULT FALSE,
    PaidAheadFlag         BOOLEAN DEFAULT FALSE,
    PremiumSubTotal       NUMERIC(12,2) NOT NULL,
    PRIMARY KEY (BillingAccountID, InvoiceNumber, InvoiceLineNumber),
    FOREIGN KEY (BillingAccountID, InvoiceNumber) REFERENCES edm.Invoice ON DELETE CASCADE,
    FOREIGN KEY (LineOfBusiness, SeriesName, PlanName, ContractNumber) REFERENCES edm.Contract
) PARTITION BY HASH (BillingAccountID);

DO $$
BEGIN
  FOR i IN 0..7 LOOP
    EXECUTE format('CREATE TABLE edm.invoice_p%s PARTITION OF edm.Invoice FOR VALUES WITH (MODULUS 8, REMAINDER %s)', i, i);
    EXECUTE format('CREATE TABLE edm.invoicedetail_p%s PARTITION OF edm.InvoiceDetail FOR VALUES WITH (MODULUS 8, REMAINDER %s)', i, i);
  END LOOP;
END $$;

/* =====================================================================
   HEALTH RISK AREA (Part II)
   ===================================================================== */
CREATE TABLE health.Health_Geography (
    GeoID          VARCHAR(5)  PRIMARY KEY,     -- state FIPS (2) or county FIPS (5), text keeps leading zeros
    GeoLevel       VARCHAR(10) NOT NULL CHECK (GeoLevel IN ('NATION','STATE','COUNTY')),
    ParentGeoID    VARCHAR(5)  REFERENCES health.Health_Geography,   -- county -> state
    StateAbbr      CHAR(2),
    GeoName        VARCHAR(80) NOT NULL,
    TotalPopulation INTEGER,
    TotalPop18Plus  INTEGER,
    Latitude        NUMERIC(9,6) CHECK (Latitude  BETWEEN -90  AND 90),
    Longitude       NUMERIC(9,6) CHECK (Longitude BETWEEN -180 AND 180)
) WITH (fillfactor = 100);

CREATE TABLE health.Health_Measure (
    MeasureID   VARCHAR(20) PRIMARY KEY,         -- e.g. DIABETES, CHD, OBESITY
    MeasureName VARCHAR(200) NOT NULL,
    ShortName   VARCHAR(60),
    Category    VARCHAR(40),                     -- Health Outcomes, Health Risk Behaviors ...
    Unit        VARCHAR(10)
) WITH (fillfactor = 100);

/* Health_Risk_Profile: RANGE-partitioned by AssessmentDate (yearly).
   - New assessments always land in the newest partition (append-only).
   - Most queries ask for the latest assessment, so pruning skips old years.
   - Old years can be detached and archived to the data lake (Part I rule A4)
     with ALTER TABLE ... DETACH PARTITION, without a big DELETE.        */
CREATE TABLE health.Health_Risk_Profile (
    CustomerID                 BIGINT  NOT NULL REFERENCES edm.Customer,
    AssessmentDate             DATE    NOT NULL,
    GeoID                      VARCHAR(5) REFERENCES health.Health_Geography,
    DataSource                 VARCHAR(20) NOT NULL,
    BMI                        NUMERIC(4,1)  CHECK (BMI BETWEEN 10 AND 80),
    SmokerStatus               VARCHAR(10)   CHECK (SmokerStatus IN ('NEVER','FORMER','CURRENT')),
    ExerciseLevel              VARCHAR(10)   CHECK (ExerciseLevel IN ('NONE','LOW','MODERATE','HIGH')),
    AlcoholDrinksPerWeek       NUMERIC(4,1)  CHECK (AlcoholDrinksPerWeek >= 0),
    SleepHoursPerDay           NUMERIC(3,1)  CHECK (SleepHoursPerDay BETWEEN 0 AND 24),
    StressLevel                SMALLINT      CHECK (StressLevel BETWEEN 1 AND 10),
    SystolicBP                 SMALLINT      CHECK (SystolicBP BETWEEN 60 AND 260),
    DiastolicBP                SMALLINT      CHECK (DiastolicBP BETWEEN 30 AND 160),
    CholesterolMgDl            SMALLINT      CHECK (CholesterolMgDl BETWEEN 50 AND 500),
    DiabetesFlag               BOOLEAN,
    HeartAttackFlag            BOOLEAN,
    CoronaryHeartDiseaseFlag   BOOLEAN,
    ChronicDiseaseCount        SMALLINT      CHECK (ChronicDiseaseCount >= 0),
    DoctorVisitsPerYear        SMALLINT      CHECK (DoctorVisitsPerYear >= 0),
    HospitalizationsLastYear   SMALLINT      CHECK (HospitalizationsLastYear >= 0),
    AnnualMedicalCostUSD       NUMERIC(12,2) CHECK (AnnualMedicalCostUSD >= 0),
    AnnualIncomeUSD            NUMERIC(12,2) CHECK (AnnualIncomeUSD >= 0),
    Occupation                 VARCHAR(60),
    MaritalStatus              VARCHAR(10),
    DependentCount             SMALLINT      CHECK (DependentCount >= 0),
    PRIMARY KEY (CustomerID, AssessmentDate)
) PARTITION BY RANGE (AssessmentDate);

CREATE TABLE health.health_risk_profile_2023 PARTITION OF health.Health_Risk_Profile FOR VALUES FROM ('2023-01-01') TO ('2024-01-01');
CREATE TABLE health.health_risk_profile_2024 PARTITION OF health.Health_Risk_Profile FOR VALUES FROM ('2024-01-01') TO ('2025-01-01');
CREATE TABLE health.health_risk_profile_2025 PARTITION OF health.Health_Risk_Profile FOR VALUES FROM ('2025-01-01') TO ('2026-01-01');
CREATE TABLE health.health_risk_profile_2026 PARTITION OF health.Health_Risk_Profile FOR VALUES FROM ('2026-01-01') TO ('2027-01-01');
CREATE TABLE health.health_risk_profile_2027 PARTITION OF health.Health_Risk_Profile FOR VALUES FROM ('2027-01-01') TO ('2028-01-01');
CREATE TABLE health.health_risk_profile_old  PARTITION OF health.Health_Risk_Profile DEFAULT;

/* Regional_Health_Benchmark: LIST-partitioned by Year.
   CDC PLACES / BRFSS publish one release per year; each yearly load is
   bulk-inserted into its own partition and is then read-only.
   A bad load can be replaced by TRUNCATE of one partition.             */
CREATE TABLE health.Regional_Health_Benchmark (
    GeoID              VARCHAR(5)  NOT NULL REFERENCES health.Health_Geography,
    MeasureID          VARCHAR(20) NOT NULL REFERENCES health.Health_Measure,
    Year               SMALLINT    NOT NULL,
    DataValueType      VARCHAR(20) NOT NULL CHECK (DataValueType IN ('CRUDE','AGE_ADJUSTED')),
    DataValue          NUMERIC(5,2) NOT NULL CHECK (DataValue BETWEEN 0 AND 100),
    LowConfidenceLimit NUMERIC(5,2),
    HighConfidenceLimit NUMERIC(5,2),
    DataSource         VARCHAR(10) NOT NULL CHECK (DataSource IN ('PLACES','BRFSS')),
    PRIMARY KEY (GeoID, MeasureID, Year, DataValueType),
    CHECK (LowConfidenceLimit IS NULL OR HighConfidenceLimit IS NULL OR LowConfidenceLimit <= HighConfidenceLimit)
) PARTITION BY LIST (Year);

CREATE TABLE health.rhb_2022 PARTITION OF health.Regional_Health_Benchmark FOR VALUES IN (2022) WITH (fillfactor = 100);
CREATE TABLE health.rhb_2023 PARTITION OF health.Regional_Health_Benchmark FOR VALUES IN (2023) WITH (fillfactor = 100);
CREATE TABLE health.rhb_2024 PARTITION OF health.Regional_Health_Benchmark FOR VALUES IN (2024) WITH (fillfactor = 100);
CREATE TABLE health.rhb_2025 PARTITION OF health.Regional_Health_Benchmark FOR VALUES IN (2025) WITH (fillfactor = 100);
CREATE TABLE health.rhb_other PARTITION OF health.Regional_Health_Benchmark DEFAULT;

/* Unstructured_Medical_Document: metadata only. The note text stays in
   ADLS Gen2 Silver zone; DataLakePath is the link (hybrid model).       */
CREATE TABLE health.Unstructured_Medical_Document (
    DocumentID       BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    CustomerID       BIGINT NOT NULL REFERENCES edm.Customer,
    DataLakePath     VARCHAR(400) NOT NULL UNIQUE,          -- AK
    FileFormat       VARCHAR(10)  NOT NULL DEFAULT 'txt',
    FileSizeBytes    BIGINT CHECK (FileSizeBytes >= 0),
    ContentHash      CHAR(64) NOT NULL,                     -- SHA-256, detects tampering / duplicates
    MedicalSpecialty VARCHAR(80),
    DocumentTitle    VARCHAR(200),
    Description      VARCHAR(1000),
    DocumentDate     DATE,
    LoadedDate       TIMESTAMPTZ NOT NULL DEFAULT now(),
    SourceSystem     VARCHAR(20) NOT NULL DEFAULT 'MTSAMPLES',
    SensitivityLevel VARCHAR(10) NOT NULL DEFAULT 'PHI' CHECK (SensitivityLevel IN ('PUBLIC','INTERNAL','PHI','RESTRICTED')),
    ProcessingStatus VARCHAR(10) NOT NULL DEFAULT 'LOADED' CHECK (ProcessingStatus IN ('LOADED','PARSED','SCORED','ERROR')),
    -- Part III: NLP output written back by the ML pipeline (see ml/ folder)
    NlpRiskTerms     TEXT[],                                -- e.g. {diabetes,hypertension,family_history}
    NlpTopicCluster  SMALLINT,
    -- Full-text search vector over title + description (not the full note)
    SearchVector     TSVECTOR GENERATED ALWAYS AS (
        to_tsvector('english', coalesce(DocumentTitle,'') || ' ' || coalesce(MedicalSpecialty,'') || ' ' || coalesce(Description,''))
    ) STORED
);

/* =====================================================================
   PART III ADDITIONS
   ===================================================================== */

/* quote.Quote - stores each quote produced by the quote-to-policy
   workflow (Section 3 of the report). RANGE-partitioned by month on
   QuoteDate: quotes are high-volume, mostly read in the first 30 days
   (until they expire) and then only used for analytics. Monthly
   partitions make "open quotes" queries touch 1-2 partitions, and
   expired months can be detached and moved to the data lake.           */
CREATE TABLE quote.Quote (
    QuoteID              BIGINT GENERATED ALWAYS AS IDENTITY,
    QuoteDate            DATE   NOT NULL DEFAULT CURRENT_DATE,
    CustomerID           BIGINT NOT NULL REFERENCES edm.Customer,
    AccountID            BIGINT REFERENCES edm.Account,            -- group (worksite) quote
    ManagerContractID    BIGINT REFERENCES edm.ManagerContract,    -- agent SitCode
    LineOfBusiness       VARCHAR(20) NOT NULL,
    SeriesName           VARCHAR(40) NOT NULL,
    PlanName             VARCHAR(40) NOT NULL,
    QuoteStatus          VARCHAR(10) NOT NULL DEFAULT 'DRAFT'
                         CHECK (QuoteStatus IN ('DRAFT','PRICED','REFERRED','ACCEPTED','DECLINED','EXPIRED','BOUND')),
    BasePremium          NUMERIC(12,2),
    RiskLoadingPct       NUMERIC(6,2),                -- from ML risk tier
    QuotedAnnualPremium  NUMERIC(12,2) CHECK (QuotedAnnualPremium >= 0),
    PredictedAnnualCost  NUMERIC(12,2),               -- from ml.Customer_Risk_Score
    RiskTier             VARCHAR(10) CHECK (RiskTier IN ('LOW','MEDIUM','HIGH','VERY_HIGH')),
    ModelVersion         VARCHAR(30),
    UnderwritingDecision VARCHAR(12) CHECK (UnderwritingDecision IN ('AUTO_APPROVE','REFER','DECLINE')),
    ExpiryDate           DATE NOT NULL DEFAULT (CURRENT_DATE + 30),
    -- filled when the quote becomes a policy
    ContractNumber       VARCHAR(20),
    BoundDate            DATE,
    PRIMARY KEY (QuoteID, QuoteDate),
    FOREIGN KEY (LineOfBusiness, SeriesName, PlanName) REFERENCES edm.ProductPlan,
    FOREIGN KEY (LineOfBusiness, SeriesName, PlanName, ContractNumber) REFERENCES edm.Contract,
    CHECK (ExpiryDate >= QuoteDate),
    CHECK ((QuoteStatus = 'BOUND') = (ContractNumber IS NOT NULL))
) PARTITION BY RANGE (QuoteDate);

DO $$
DECLARE d DATE := DATE '2026-01-01';
BEGIN
  WHILE d < DATE '2027-07-01' LOOP
    EXECUTE format('CREATE TABLE quote.quote_%s PARTITION OF quote.Quote FOR VALUES FROM (%L) TO (%L)',
                   to_char(d,'YYYY_MM'), d, (d + INTERVAL '1 month')::date);
    d := (d + INTERVAL '1 month')::date;
  END LOOP;
END $$;
CREATE TABLE quote.quote_default PARTITION OF quote.Quote DEFAULT;

CREATE TABLE quote.Quote_Rider (
    QuoteID        BIGINT NOT NULL,
    QuoteDate      DATE   NOT NULL,
    LineOfBusiness VARCHAR(20) NOT NULL,
    SeriesName     VARCHAR(40) NOT NULL,
    PlanName       VARCHAR(40) NOT NULL,
    RiderName      VARCHAR(40) NOT NULL,
    RiderPremium   NUMERIC(12,2) CHECK (RiderPremium >= 0),
    PRIMARY KEY (QuoteID, QuoteDate, RiderName),
    FOREIGN KEY (QuoteID, QuoteDate) REFERENCES quote.Quote ON DELETE CASCADE,
    FOREIGN KEY (LineOfBusiness, SeriesName, PlanName, RiderName) REFERENCES edm.ProductRider
);

/* ml.Customer_Risk_Score - where ML insights flow back into the EDA.
   The batch scoring job (ml/score_customers.py) writes one row per
   customer per model run. The quote service reads the latest row.     */
CREATE TABLE ml.Model_Registry (
    ModelName     VARCHAR(40) NOT NULL,
    ModelVersion  VARCHAR(30) NOT NULL,
    Algorithm     VARCHAR(60) NOT NULL,
    TrainedOn     DATE        NOT NULL,
    TrainingRows  INTEGER,
    MetricName    VARCHAR(20),
    MetricValue   NUMERIC(8,4),
    ArtifactPath  VARCHAR(400),          -- e.g. abfss://.../gold/models/cost_model_v1.joblib
    IsActive      BOOLEAN NOT NULL DEFAULT FALSE,
    PRIMARY KEY (ModelName, ModelVersion)
);
-- only one active version per model
CREATE UNIQUE INDEX ux_model_one_active ON ml.Model_Registry (ModelName) WHERE IsActive;

CREATE TABLE ml.Customer_Risk_Score (
    CustomerID             BIGINT      NOT NULL REFERENCES edm.Customer,
    ScoreDate              DATE        NOT NULL,
    ModelName              VARCHAR(40) NOT NULL,
    ModelVersion           VARCHAR(30) NOT NULL,
    PredictedAnnualCostUSD NUMERIC(12,2),
    ChronicRiskProbability NUMERIC(5,4) CHECK (ChronicRiskProbability BETWEEN 0 AND 1),
    RiskSegment            SMALLINT,                 -- K-means cluster id
    RiskTier               VARCHAR(10) CHECK (RiskTier IN ('LOW','MEDIUM','HIGH','VERY_HIGH')),
    TopFactors             JSONB,                    -- explanation for transparency / fairness review
    PRIMARY KEY (CustomerID, ScoreDate, ModelName),
    FOREIGN KEY (ModelName, ModelVersion) REFERENCES ml.Model_Registry
);

/* ops.Load_Log - lineage for every load into the database (Part II governance). */
CREATE TABLE ops.Load_Log (
    LoadID        BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    TargetTable   VARCHAR(80)  NOT NULL,
    SourcePath    VARCHAR(400) NOT NULL,    -- lake path of the Gold file
    SourceZone    VARCHAR(10)  NOT NULL CHECK (SourceZone IN ('BRONZE','SILVER','GOLD')),
    RowsRead      INTEGER,
    RowsLoaded    INTEGER,
    RowsRejected  INTEGER,
    StartedAt     TIMESTAMPTZ NOT NULL DEFAULT now(),
    FinishedAt    TIMESTAMPTZ,
    Status        VARCHAR(10) NOT NULL DEFAULT 'RUNNING' CHECK (Status IN ('RUNNING','OK','FAILED'))
);
