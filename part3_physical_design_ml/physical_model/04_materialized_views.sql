/* =====================================================================
   File 04: Selective materialization
   We materialize only results that are (a) expensive - big joins or
   aggregates, (b) read far more often than the base data changes, and
   (c) allowed to be a few hours stale. Each MV has a UNIQUE index so it
   can be refreshed CONCURRENTLY (readers are never blocked).
   Refresh schedule is in 06_maintenance_azure.sql.
   ===================================================================== */
SET search_path = edm, health, quote, ml, analytics, ops, public;

-- MV1  Latest health profile + regional benchmark per customer.
--      Used by: quote pricing, underwriting screen, Power BI "risk by group".
--      Without it every quote does DISTINCT ON over all assessments plus
--      two joins to the benchmark table.
CREATE MATERIALIZED VIEW analytics.mv_customer_risk_snapshot AS
WITH latest AS (
    SELECT DISTINCT ON (CustomerID) *
    FROM health.Health_Risk_Profile
    ORDER BY CustomerID, AssessmentDate DESC
), bench AS (
    SELECT GeoID,
           max(DataValue) FILTER (WHERE MeasureID = 'DIABETES') AS region_diabetes_pct,
           max(DataValue) FILTER (WHERE MeasureID = 'CHD')      AS region_chd_pct,
           max(DataValue) FILTER (WHERE MeasureID = 'OBESITY')  AS region_obesity_pct,
           max(DataValue) FILTER (WHERE MeasureID = 'CSMOKING') AS region_smoking_pct
    FROM health.Regional_Health_Benchmark
    WHERE DataValueType = 'CRUDE'
      AND Year = (SELECT max(Year) FROM health.Regional_Health_Benchmark)
    GROUP BY GeoID
)
SELECT l.CustomerID, l.AssessmentDate, l.GeoID, g.StateAbbr, g.GeoName AS CountyName,
       date_part('year', age(l.AssessmentDate, c.CustDOB))::int AS AgeAtAssessment,
       c.Gender, l.BMI, l.SmokerStatus, l.ExerciseLevel, l.SystolicBP, l.CholesterolMgDl,
       l.DiabetesFlag, l.HeartAttackFlag, l.CoronaryHeartDiseaseFlag, l.ChronicDiseaseCount,
       l.AnnualMedicalCostUSD,
       b.region_diabetes_pct, b.region_chd_pct, b.region_obesity_pct, b.region_smoking_pct,
       s.PredictedAnnualCostUSD, s.ChronicRiskProbability, s.RiskTier, s.ModelVersion
FROM latest l
JOIN edm.Customer c USING (CustomerID)
LEFT JOIN health.Health_Geography g ON g.GeoID = l.GeoID
LEFT JOIN bench b ON b.GeoID = l.GeoID
LEFT JOIN LATERAL (
    SELECT * FROM ml.Customer_Risk_Score r
    WHERE r.CustomerID = l.CustomerID
    ORDER BY ScoreDate DESC LIMIT 1) s ON TRUE
WITH NO DATA;
CREATE UNIQUE INDEX ux_mv_crs ON analytics.mv_customer_risk_snapshot (CustomerID);
CREATE INDEX ix_mv_crs_state_tier ON analytics.mv_customer_risk_snapshot (StateAbbr, RiskTier);

-- MV2  Regional risk summary (state x measure x year) for the Power BI map.
--      Pre-aggregates ~19k PLACES rows per year to state level.
CREATE MATERIALIZED VIEW analytics.mv_regional_risk_summary AS
SELECT coalesce(p.StateAbbr, g.StateAbbr) AS StateAbbr, b.MeasureID, m.ShortName, b.Year,
       round(sum(b.DataValue * g.TotalPop18Plus) / nullif(sum(g.TotalPop18Plus),0), 2) AS PopWeightedPct,
       round(avg(b.DataValue), 2) AS AvgCountyPct,
       min(b.DataValue) AS MinCountyPct, max(b.DataValue) AS MaxCountyPct,
       count(*) AS CountyCount
FROM health.Regional_Health_Benchmark b
JOIN health.Health_Geography g ON g.GeoID = b.GeoID AND g.GeoLevel = 'COUNTY'
LEFT JOIN health.Health_Geography p ON p.GeoID = g.ParentGeoID
JOIN health.Health_Measure m ON m.MeasureID = b.MeasureID
WHERE b.DataValueType = 'CRUDE'
GROUP BY 1, 2, 3, 4
WITH NO DATA;
CREATE UNIQUE INDEX ux_mv_rrs ON analytics.mv_regional_risk_summary (StateAbbr, MeasureID, Year);

-- MV3  In-force premium by product and state - actuarial "claims vs premium"
--      and rate-revision analysis. Joins 5 large tables; changes once a day.
CREATE MATERIALIZED VIEW analytics.mv_inforce_premium_by_product AS
SELECT c.LineOfBusiness, c.SeriesName, c.PlanName,
       coalesce(a.CustState, '??') AS CustState,
       count(DISTINCT c.ContractNumber)     AS InForcePolicies,
       sum(cp.AnnualizedPremium)            AS TotalAnnualizedPremium,
       round(avg(cp.AnnualizedPremium), 2)  AS AvgAnnualizedPremium
FROM edm.Contract c
JOIN edm.ContractPremium cp USING (LineOfBusiness, SeriesName, PlanName, ContractNumber)
JOIN edm.ContractingPartyInRole r USING (LineOfBusiness, SeriesName, PlanName, ContractNumber)
LEFT JOIN edm.CustomerAddress a ON a.CustomerID = r.CustomerID AND a.AnnualEndDate IS NULL
WHERE c.InForceFlag AND r.Role = 'INSURED'
GROUP BY 1, 2, 3, 4
WITH NO DATA;
CREATE UNIQUE INDEX ux_mv_ipp ON analytics.mv_inforce_premium_by_product (LineOfBusiness, SeriesName, PlanName, CustState);

-- MV4  Quote funnel per agent per month (sales management dashboard).
CREATE MATERIALIZED VIEW analytics.mv_quote_funnel AS
SELECT date_trunc('month', QuoteDate)::date AS QuoteMonth,
       coalesce(ManagerContractID, 0)        AS ManagerContractID,
       LineOfBusiness,
       count(*)                                         AS Quotes,
       count(*) FILTER (WHERE QuoteStatus = 'BOUND')    AS Bound,
       count(*) FILTER (WHERE QuoteStatus = 'REFERRED') AS Referred,
       count(*) FILTER (WHERE QuoteStatus = 'DECLINED') AS Declined,
       round(100.0 * count(*) FILTER (WHERE QuoteStatus = 'BOUND') / count(*), 1) AS BindRatePct,
       round(avg(QuotedAnnualPremium), 2) AS AvgQuotedPremium
FROM quote.Quote
GROUP BY 1, 2, 3
WITH NO DATA;
CREATE UNIQUE INDEX ux_mv_qf ON analytics.mv_quote_funnel (QuoteMonth, ManagerContractID, LineOfBusiness);

-- Plain (non-materialized) views where freshness matters more than speed.
-- Agent upline chain is needed in real time when commissions are split.
CREATE VIEW analytics.v_agent_upline AS
WITH RECURSIVE chain AS (
    SELECT ManagerContractID AS StartID, ManagerContractID, ParentManagerContractID, SitCode, Role, 0 AS Depth
    FROM edm.ManagerContract
    UNION ALL
    SELECT ch.StartID, m.ManagerContractID, m.ParentManagerContractID, m.SitCode, m.Role, ch.Depth + 1
    FROM chain ch JOIN edm.ManagerContract m ON m.ManagerContractID = ch.ParentManagerContractID
    WHERE ch.Depth < 10
)
SELECT * FROM chain;

-- Analysts see the clinical note catalog WITHOUT the lake path or hash
-- (minimum-necessary principle, Part II governance).
CREATE VIEW analytics.v_clinical_note_catalog AS
SELECT DocumentID, CustomerID, MedicalSpecialty, DocumentTitle, DocumentDate,
       NlpRiskTerms, NlpTopicCluster, ProcessingStatus
FROM health.Unstructured_Medical_Document
WHERE SensitivityLevel <> 'RESTRICTED';

-- First population (afterwards: REFRESH ... CONCURRENTLY)
REFRESH MATERIALIZED VIEW analytics.mv_customer_risk_snapshot;
REFRESH MATERIALIZED VIEW analytics.mv_regional_risk_summary;
REFRESH MATERIALIZED VIEW analytics.mv_inforce_premium_by_product;
REFRESH MATERIALIZED VIEW analytics.mv_quote_funnel;
