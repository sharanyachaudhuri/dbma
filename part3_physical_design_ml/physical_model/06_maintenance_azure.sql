/* =====================================================================
   File 06: Scheduled maintenance (pg_cron) - Azure Flexible Server
   Prerequisite server parameters (set by deploy_azure.sh):
     azure.extensions        = PG_CRON,PG_TRGM,PGAUDIT,PG_STAT_STATEMENTS
     shared_preload_libraries = pg_cron,pgaudit,pg_stat_statements
     cron.database_name      = insurance_eda
     pgaudit.log             = 'read,write,role'  (PHI access audit)
   ===================================================================== */
CREATE EXTENSION IF NOT EXISTS pg_cron;
CREATE EXTENSION IF NOT EXISTS pg_stat_statements;  -- find slow queries -> new indexes

-- 1. Create next month's Quote partition ahead of time (1st of month, 01:05 UTC)
CREATE OR REPLACE PROCEDURE ops.create_next_quote_partition() LANGUAGE plpgsql AS $$
DECLARE d DATE := (date_trunc('month', now()) + INTERVAL '2 months')::date;
BEGIN
  EXECUTE format('CREATE TABLE IF NOT EXISTS quote.quote_%s PARTITION OF quote.Quote FOR VALUES FROM (%L) TO (%L)',
                 to_char(d, 'YYYY_MM'), d, (d + INTERVAL '1 month')::date);
END $$;
SELECT cron.schedule('quote-partition',  '5 1 1 * *',  'CALL ops.create_next_quote_partition()');

-- 2. Create next year's Health_Risk_Profile partition (1 Dec)
CREATE OR REPLACE PROCEDURE ops.create_next_hrp_partition() LANGUAGE plpgsql AS $$
DECLARE y INT := extract(year FROM now())::int + 1;
BEGIN
  EXECUTE format('CREATE TABLE IF NOT EXISTS health.health_risk_profile_%s PARTITION OF health.Health_Risk_Profile FOR VALUES FROM (%L) TO (%L)',
                 y, make_date(y,1,1), make_date(y+1,1,1));
END $$;
SELECT cron.schedule('hrp-partition', '10 1 1 12 *', 'CALL ops.create_next_hrp_partition()');

-- 3. Refresh materialized views (after the nightly ADF/Databricks load at 02:00)
SELECT cron.schedule('mv-risk-snapshot', '30 3 * * *', 'REFRESH MATERIALIZED VIEW CONCURRENTLY analytics.mv_customer_risk_snapshot');
SELECT cron.schedule('mv-inforce',       '40 3 * * *', 'REFRESH MATERIALIZED VIEW CONCURRENTLY analytics.mv_inforce_premium_by_product');
SELECT cron.schedule('mv-quote-funnel',  '0 * * * *',  'REFRESH MATERIALIZED VIEW CONCURRENTLY analytics.mv_quote_funnel');      -- hourly
SELECT cron.schedule('mv-regional',      '0 4 * * 0',  'REFRESH MATERIALIZED VIEW CONCURRENTLY analytics.mv_regional_risk_summary'); -- weekly; CDC data is yearly

-- 4. Expire quotes older than 30 days (uses partial index ix_quote_open)
SELECT cron.schedule('expire-quotes', '15 0 * * *',
  $$UPDATE quote.Quote SET QuoteStatus = 'EXPIRED' WHERE QuoteStatus IN ('PRICED','REFERRED','ACCEPTED') AND ExpiryDate < CURRENT_DATE$$);

-- 5. Monthly re-cluster (CLUSTER takes an exclusive lock -> Sunday 05:00 window)
SELECT cron.schedule('recluster', '0 5 1-7 * 0',
  'CLUSTER health.Health_Risk_Profile; CLUSTER edm.ContractingPartyInRole; CLUSTER edm.InvoiceDetail;');

-- 6. Archiving (Part I amendment A4 - retention): quote partitions older than
--    24 months are detached, exported to the lake (Bronze/archive) by ADF,
--    then dropped. Detach is a metadata-only operation - no large DELETE.
--    Example:  ALTER TABLE quote.Quote DETACH PARTITION quote.quote_2026_01 CONCURRENTLY;
