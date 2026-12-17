/* =====================================================================
   Part IV column changes - run AFTER Part III 01-03 and BEFORE Part III 04
   (the Part III materialized views select these columns).
   Full run order: P3 01, 02, 03 -> P4 09 -> P3 04, 05 -> P4 10
   ===================================================================== */
SET search_path = edm, health, quote, ml, analytics, ops, public;

-- Health_Risk_Profile must hold every feature the ML models use, so the app can
-- score an applicant straight from the ODS (same features in training and serving).
ALTER TABLE health.Health_Risk_Profile ALTER COLUMN StressLevel TYPE NUMERIC(3,1);
ALTER TABLE health.Health_Risk_Profile ADD COLUMN IF NOT EXISTS Region VARCHAR(12);          -- insurance-file region
ALTER TABLE health.Health_Risk_Profile ADD COLUMN IF NOT EXISTS CoverageLevel VARCHAR(10)      -- current plan level
    CHECK (CoverageLevel IN ('Basic','Standard','Premium','Gold'));
ALTER TABLE health.Health_Risk_Profile DROP CONSTRAINT IF EXISTS health_risk_profile_exerciselevel_check;
ALTER TABLE health.Health_Risk_Profile ADD CONSTRAINT health_risk_profile_exerciselevel_check
    CHECK (ExerciseLevel IN ('NONE','LOW','MODERATE','HIGH'));
