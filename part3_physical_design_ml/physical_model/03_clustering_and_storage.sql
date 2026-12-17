/* =====================================================================
   File 03: Clustering and storage settings
   PostgreSQL has no permanent clustered index (unlike SQL Server).
   CLUSTER rewrites a table once in index order; we re-run it in the
   monthly maintenance window (pg_cron, see 06_maintenance_azure.sql).
   We only cluster tables where most reads fetch MANY rows for ONE key,
   so physical order turns many random page reads into a few sequential ones.
   ===================================================================== */
SET search_path = edm, health, quote, ml, analytics, ops, public;

-- 1. Health_Risk_Profile partitions: rows for one customer are read together
--    (history chart, latest assessment). Cluster each yearly partition by customer.
CLUSTER health.Health_Risk_Profile USING ix_hrp_customer_latest;      -- PG15+: clusters every partition

-- 2. InvoiceDetail: lines are always read per invoice. Cluster on the PK.
CLUSTER edm.InvoiceDetail USING invoicedetail_pkey;

-- 3. ContractingPartyInRole: "all policies of a customer" -> cluster by customer.
CLUSTER edm.ContractingPartyInRole USING ix_cpir_customer;

-- 4. Regional_Health_Benchmark: dashboards read one measure for many counties.
CLUSTER health.Regional_Health_Benchmark USING ix_rhb_measure;

-- Storage parameters ------------------------------------------------------
-- Contract and Quote rows are updated (status changes). A lower fillfactor
-- leaves room on each page for HOT (heap-only tuple) updates, which avoid
-- index maintenance. Set in 01 for Contract (85); quotes are set here.
DO $$
DECLARE r record;
BEGIN
  FOR r IN SELECT inhrelid::regclass AS part FROM pg_inherits WHERE inhparent = 'quote.quote'::regclass LOOP
    EXECUTE format('ALTER TABLE %s SET (fillfactor = 80)', r.part);
  END LOOP;
END $$;

-- Hot, update-heavy table: vacuum more often than the 20% default.
ALTER TABLE edm.Contract SET (autovacuum_vacuum_scale_factor = 0.05, autovacuum_analyze_scale_factor = 0.02);
-- Planner statistics: correlated columns used together in WHERE clauses.
CREATE STATISTICS st_hrp_smoker_bmi (dependencies, ndistinct) ON SmokerStatus, ExerciseLevel, ChronicDiseaseCount FROM health.Health_Risk_Profile;
CREATE STATISTICS st_contract_status (dependencies) ON ActivityStatus, InForceFlag FROM edm.Contract;
ALTER TABLE health.Health_Risk_Profile ALTER COLUMN GeoID SET STATISTICS 500;   -- ~3,000 counties, skewed

ANALYZE;
