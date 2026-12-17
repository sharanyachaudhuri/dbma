-- load_scores_to_postgres.sql
-- Writes the ML outputs back into the EDA (Gold -> PostgreSQL), then refreshes
-- the materialized view the quote service reads.
-- Usage: sed 's|OUTDIR|/path/to/ml/output|' load_scores_to_postgres.sql | psql ...
-- Input: ml/output/customer_risk_scores.csv written by ml/Part3_ML_Models_DBS.ipynb
\set ON_ERROR_STOP on
SET search_path = edm, health, quote, ml, analytics, ops, public;
BEGIN;

INSERT INTO ml.Model_Registry (ModelName, ModelVersion, Algorithm, TrainedOn, TrainingRows, MetricName, MetricValue, ArtifactPath, IsActive) VALUES
 ('cost_model',          'v1.0', 'LinearRegression (annual cost in USD)',                        CURRENT_DATE, 6000, 'CV_MAE_USD', 2017,   'abfss://datalake@insdl.dfs.core.windows.net/gold/models/cost_model.joblib', TRUE),
 ('chronic_risk_model',  'v1.0', 'LogisticRegression (L2), target = 2+ chronic conditions',     CURRENT_DATE, 6000, 'CV_AUC',     0.835,  'abfss://datalake@insdl.dfs.core.windows.net/gold/models/chronic_risk_model.joblib', TRUE),
 ('risk_segmentation',   'v1.0', 'KMeans k=4 on standardized risk features',                    CURRENT_DATE, 7500, 'SILHOUETTE', 0.1921, 'abfss://datalake@insdl.dfs.core.windows.net/gold/models/member_segments_kmeans.joblib', TRUE)
ON CONFLICT DO NOTHING;

CREATE TEMP TABLE stg_scores (customer_ref TEXT, score_date DATE, predicted_annual_cost_usd NUMERIC, chronic_risk_probability NUMERIC,
  risk_segment SMALLINT, risk_tier TEXT, risk_loading_pct NUMERIC, top_factors JSONB, cost_anomaly SMALLINT);
\copy stg_scores FROM 'OUTDIR/customer_risk_scores.csv' WITH (FORMAT csv, HEADER)

-- Matching step from the Part II architecture: lake customer_id -> Customer.CustomerLegacyID
INSERT INTO ml.Customer_Risk_Score (CustomerID, ScoreDate, ModelName, ModelVersion, PredictedAnnualCostUSD,
                                    ChronicRiskProbability, RiskSegment, RiskTier, TopFactors)
SELECT c.CustomerID, s.score_date, 'cost_model', 'v1.0', s.predicted_annual_cost_usd, s.chronic_risk_probability,
       s.risk_segment, s.risk_tier, s.top_factors || jsonb_build_object('cost_anomaly', s.cost_anomaly = 1)
FROM stg_scores s JOIN edm.Customer c ON c.CustomerLegacyID = s.customer_ref
ON CONFLICT (CustomerID, ScoreDate, ModelName) DO UPDATE
   SET PredictedAnnualCostUSD = EXCLUDED.PredictedAnnualCostUSD, ChronicRiskProbability = EXCLUDED.ChronicRiskProbability,
       RiskSegment = EXCLUDED.RiskSegment, RiskTier = EXCLUDED.RiskTier, TopFactors = EXCLUDED.TopFactors;

CREATE TEMP TABLE stg_nlp (customer_id TEXT, file TEXT, terms TEXT[], topic SMALLINT);
\copy stg_nlp FROM 'OUTDIR/clinical_note_nlp.csv' WITH (FORMAT csv, HEADER)
UPDATE health.Unstructured_Medical_Document d
SET NlpRiskTerms = n.terms, NlpTopicCluster = n.topic, ProcessingStatus = 'SCORED'
FROM stg_nlp n WHERE d.DataLakePath LIKE '%/' || n.file;

INSERT INTO ops.Load_Log (TargetTable, SourcePath, SourceZone, RowsRead, RowsLoaded, RowsRejected, FinishedAt, Status)
SELECT 'ml.customer_risk_score', 'gold/ml/customer_risk_scores.csv', 'GOLD', (SELECT count(*) FROM stg_scores),
       (SELECT count(*) FROM ml.Customer_Risk_Score WHERE ScoreDate = CURRENT_DATE), 0, now(), 'OK';
COMMIT;

REFRESH MATERIALIZED VIEW CONCURRENTLY analytics.mv_customer_risk_snapshot;
