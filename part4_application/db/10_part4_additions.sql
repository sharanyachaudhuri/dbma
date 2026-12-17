/* =====================================================================
   Part IV additions to the Part III physical model
   Run order: P3 01, 02, 03 -> P4 09 -> P3 04, 05 -> P4 10
   ===================================================================== */
SET search_path = edm, health, quote, ml, analytics, ops, public;

-- One row per version of a source dataset seen in the data lake.
-- The pipeline compares the fingerprint (SHA-256 of the file) with the last
-- version to decide whether anything changed and which models to re-train.
CREATE TABLE IF NOT EXISTS ops.Dataset_Version (
    DatasetName   VARCHAR(40)  NOT NULL,          -- insurance_cost, clinical_notes, brfss, places
    VersionNo     INTEGER      NOT NULL,
    Fingerprint   CHAR(64)     NOT NULL,          -- SHA-256 of the landed file(s)
    BronzePath    VARCHAR(400) NOT NULL,
    RowsTotal     INTEGER      NOT NULL,
    RowsNew       INTEGER      NOT NULL,          -- rows not seen in the previous version
    RowsRejected  INTEGER      NOT NULL DEFAULT 0,
    LandedAt      TIMESTAMPTZ  NOT NULL DEFAULT now(),
    PRIMARY KEY (DatasetName, VersionNo),
    UNIQUE (DatasetName, Fingerprint)
);

-- One row per pipeline run (scheduled, file-watch or manual from the app).
CREATE TABLE IF NOT EXISTS ml.Pipeline_Run (
    RunID            BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    TriggerType      VARCHAR(12)  NOT NULL CHECK (TriggerType IN ('INITIAL','FILE_WATCH','SCHEDULE','MANUAL')),
    StartedAt        TIMESTAMPTZ  NOT NULL DEFAULT now(),
    FinishedAt       TIMESTAMPTZ,
    Status           VARCHAR(10)  NOT NULL DEFAULT 'RUNNING' CHECK (Status IN ('RUNNING','OK','NO_CHANGE','FAILED')),
    DatasetsChanged  TEXT[],
    ModelsTrained    TEXT[],
    ModelsPromoted   TEXT[],
    CustomersScored  INTEGER,
    NotesProcessed   INTEGER,
    Message          VARCHAR(2000)
);
CREATE INDEX IF NOT EXISTS ix_pipeline_run_started ON ml.Pipeline_Run (StartedAt DESC);

-- Extra columns on the Part III registry for champion/challenger decisions.
ALTER TABLE ml.Model_Registry ADD COLUMN IF NOT EXISTS RunID BIGINT REFERENCES ml.Pipeline_Run;
ALTER TABLE ml.Model_Registry ADD COLUMN IF NOT EXISTS TrainedAt TIMESTAMPTZ DEFAULT now();
ALTER TABLE ml.Model_Registry ADD COLUMN IF NOT EXISTS SecondaryMetricName VARCHAR(20);
ALTER TABLE ml.Model_Registry ADD COLUMN IF NOT EXISTS SecondaryMetricValue NUMERIC(10,4);
ALTER TABLE ml.Model_Registry ADD COLUMN IF NOT EXISTS DatasetVersions JSONB;     -- which data versions trained it
ALTER TABLE ml.Model_Registry ADD COLUMN IF NOT EXISTS PromotionDecision VARCHAR(300);
ALTER TABLE ml.Model_Registry ADD COLUMN IF NOT EXISTS FairnessJson JSONB;        -- four-fifths ratios per group
ALTER TABLE ml.Model_Registry ALTER COLUMN Algorithm TYPE VARCHAR(120);

-- The quote records which applicant data and model produced the price (audit trail).
ALTER TABLE quote.Quote ADD COLUMN IF NOT EXISTS ChronicRiskProbability NUMERIC(5,4);
ALTER TABLE quote.Quote ADD COLUMN IF NOT EXISTS TopFactors JSONB;
ALTER TABLE quote.Quote ADD COLUMN IF NOT EXISTS UnderwriterNote VARCHAR(500);

-- Denormalized read model for the underwriter queue (one indexed read instead
-- of a 5-table join per page view). Refreshed by the pipeline and after each
-- underwriting decision.
CREATE MATERIALIZED VIEW IF NOT EXISTS analytics.mv_underwriting_queue AS
SELECT q.QuoteID, q.QuoteDate, q.CustomerID,
       c.CustFirstName || ' ' || c.CustLastName AS CustomerName,
       date_part('year', age(current_date, c.CustDOB))::int AS Age,
       q.PlanName, q.QuotedAnnualPremium, q.PredictedAnnualCost, q.ChronicRiskProbability, q.RiskTier,
       h.BMI, h.SmokerStatus, h.ChronicDiseaseCount,
       (SELECT count(*) FROM health.Unstructured_Medical_Document d WHERE d.CustomerID = q.CustomerID) AS NoteCount,
       (SELECT array_agg(DISTINCT t) FROM health.Unstructured_Medical_Document d, unnest(d.NlpRiskTerms) t
         WHERE d.CustomerID = q.CustomerID) AS NoteRiskTerms
FROM quote.Quote q
JOIN edm.Customer c ON c.CustomerID = q.CustomerID
LEFT JOIN LATERAL (SELECT * FROM health.Health_Risk_Profile h WHERE h.CustomerID = q.CustomerID
                   ORDER BY AssessmentDate DESC LIMIT 1) h ON TRUE
WHERE q.QuoteStatus = 'REFERRED'
WITH NO DATA;
CREATE UNIQUE INDEX IF NOT EXISTS ux_mv_uwq ON analytics.mv_underwriting_queue (QuoteID, QuoteDate);

-- Business-key generators used by the application (UC9 / UC10).
CREATE SEQUENCE IF NOT EXISTS edm.contract_number_seq START 100001;
CREATE SEQUENCE IF NOT EXISTS edm.invoice_number_seq START 500001;
