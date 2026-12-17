# Databricks notebook source
# =====================================================================
# lakehouse_pipeline.py  -  Bronze -> Silver -> Gold (Medallion) pipeline
# Team: Sharanya Chaudhuri, Denise Thuong  -  Project Part III
#
# Runs on Azure Databricks (Delta Lake on ADLS Gen2) and, for testing,
# on a local PySpark install (Parquet instead of Delta).
#   Databricks:  set LAKE = "abfss://datalake@insdl.dfs.core.windows.net"
#                (or the Part II Unity Catalog Volume path)
#   Local test:  python3 lakehouse_pipeline.py <bronze_input_dir> <lake_dir>
# Batch mode runs nightly from Azure Data Factory; the streaming cell at
# the end shows how new quote events are processed in near real time.
# =====================================================================
import sys, os
from pyspark.sql import SparkSession, functions as F, Window
from pyspark.sql.types import StructType, StructField, StringType, DoubleType, TimestampType, LongType

ON_DATABRICKS = "DATABRICKS_RUNTIME_VERSION" in os.environ
if ON_DATABRICKS:
    LAKE, SRC, FMT = "abfss://datalake@insdl.dfs.core.windows.net", "abfss://landing@insdl.dfs.core.windows.net", "delta"
else:
    SRC, LAKE, FMT = sys.argv[1], sys.argv[2], "parquet"
spark = SparkSession.builder.appName("insurance-lakehouse").config("spark.sql.shuffle.partitions", "8").config("spark.ui.showConsoleProgress", "false").getOrCreate()
spark.sparkContext.setLogLevel("ERROR")
audit = []

def write(df, zone, name, partition_by=None):
    w = df.write.mode("overwrite").format(FMT)
    if partition_by: w = w.partitionBy(*partition_by)
    w.save(f"{LAKE}/{zone}/{name}")
    n = spark.read.format(FMT).load(f"{LAKE}/{zone}/{name}").count()
    audit.append((zone, name, n)); return n

# COMMAND ----------
# BRONZE - land files exactly as received + ingestion metadata (lineage)
bronze_med = (spark.read.option("header", True).option("inferSchema", False).csv(f"{SRC}/medical_insurance_cost.csv")
              .withColumn("_source_file", F.input_file_name()).withColumn("_ingested_at", F.current_timestamp()))
write(bronze_med, "bronze", "medical_cost")
bronze_rhb = (spark.read.csv(f"{SRC}/load/regional_health_benchmark.csv")
              .toDF("geo_id", "measure_id", "year", "value_type", "value", "low_ci", "high_ci", "source")
              .withColumn("_ingested_at", F.current_timestamp()))
write(bronze_rhb, "bronze", "places_benchmark")
bronze_notes = (spark.read.text(f"{SRC}/clinical_notes/*.txt", wholetext=True)
                .withColumn("_source_file", F.input_file_name()).withColumn("_ingested_at", F.current_timestamp()))
write(bronze_notes, "bronze", "clinical_notes")

# COMMAND ----------
# SILVER - typed, validated, de-duplicated. Failing rows go to a quarantine table.
num_cols = ["age", "bmi", "alcohol_drinks_per_week", "sleep_hours_per_day", "stress_level", "systolic_bp", "diastolic_bp",
            "cholesterol_mg_dl", "chronic_disease_count", "doctor_visits_per_year", "hospitalizations_last_year",
            "annual_income_usd", "dependent_count", "annual_medical_cost_usd"]
m = spark.read.format(FMT).load(f"{LAKE}/bronze/medical_cost")
for c in num_cols: m = m.withColumn(c, F.col(c).cast(DoubleType()))           # "numbers stored as text"
for c in ["diabetes", "heart_attack", "coronary_heart_disease"]: m = m.withColumn(c, F.col(c).cast("int"))
m = (m.withColumn("assessment_date", F.to_date("assessment_date"))
      .withColumn("county_fips", F.lpad("county_fips", 5, "0"))                  # keep leading zeros
      .dropDuplicates([c for c in m.columns if not c.startswith("_")]))
# impute missing BMI / sleep with the median of the same age band and sex
m = m.withColumn("age_band", F.floor(F.col("age") / 15))
for c in ["bmi", "sleep_hours_per_day"]:
    med = m.groupBy("age_band", "sex").agg(F.percentile_approx(c, 0.5).alias(f"{c}_med"))
    m = m.join(med, ["age_band", "sex"], "left").withColumn(c, F.coalesce(F.col(c), F.col(f"{c}_med"))).drop(f"{c}_med")
rules = ((F.col("bmi").between(10, 80)) & (F.col("systolic_bp").between(60, 260)) & (F.col("annual_medical_cost_usd") >= 0)
         & F.col("customer_id").isNotNull() & F.col("county_fips").rlike("^[0-9]{5}$"))
write(m.filter(~rules).withColumn("_reject_reason", F.lit("range/format check")), "silver", "quarantine_medical_cost")
# PHI minimisation: Silver keeps a salted hash of the business key for joins; the raw ID stays in Bronze (restricted)
silver_med = m.filter(rules).drop("age_band").withColumn("customer_key", F.sha2(F.concat(F.lit("salt-from-key-vault"), "customer_id"), 256))
write(silver_med, "silver", "medical_cost", partition_by=["state"])

rhb = (spark.read.format(FMT).load(f"{LAKE}/bronze/places_benchmark")
       .withColumn("geo_id", F.lpad("geo_id", 5, "0")).withColumn("year", F.col("year").cast("int"))
       .withColumn("value", F.col("value").cast(DoubleType())).filter(F.col("value").between(0, 100)))
write(rhb, "silver", "places_benchmark", partition_by=["year"])

notes = (spark.read.format(FMT).load(f"{LAKE}/bronze/clinical_notes")
         .withColumn("file_name", F.regexp_extract("_source_file", r"([^/]+\.txt)$", 1))
         .withColumn("customer_id", F.regexp_extract("value", r"CustomerID:\s*(\S+)", 1))
         .withColumn("specialty", F.trim(F.regexp_extract("value", r"SPECIALTY:\s*([^\n]+)", 1)))
         .withColumn("content_hash", F.sha2("value", 256)).withColumn("bytes", F.length("value")))
write(notes.select("file_name", "customer_id", "specialty", "content_hash", "bytes", "value"), "silver", "clinical_notes")

# COMMAND ----------
# GOLD - shaped like the logical model (Health_Risk_Profile, benchmark, note metadata) + analytics marts
latest_year = rhb.agg(F.max("year")).first()[0]
bench_wide = (rhb.filter((F.col("value_type") == "CRUDE") & (F.col("year") == latest_year))
              .groupBy("geo_id").pivot("measure_id", ["DIABETES", "CHD", "OBESITY", "CSMOKING"]).agg(F.first("value"))
              .toDF("geo_id", "region_diabetes_pct", "region_chd_pct", "region_obesity_pct", "region_smoking_pct"))
gold_profile = (silver_med.join(bench_wide, silver_med.county_fips == bench_wide.geo_id, "left")
                .select("customer_id", "assessment_date", F.col("county_fips").alias("geo_id"), "age", "sex", "state", "bmi",
                        "smoker_status", "exercise_level", "systolic_bp", "cholesterol_mg_dl", "diabetes", "coronary_heart_disease",
                        "chronic_disease_count", "hospitalizations_last_year", "annual_medical_cost_usd",
                        "region_diabetes_pct", "region_obesity_pct"))
write(gold_profile, "gold", "health_risk_profile")
write(notes.select("customer_id", "specialty", "content_hash", "bytes",
                   F.concat(F.lit(f"{LAKE}/silver/clinical-notes/"), "file_name").alias("data_lake_path")), "gold", "medical_document_metadata")

# Analytics mart for Power BI: risk by state x age band x smoker (feeds the "Risk by customer group" dashboard)
mart = (gold_profile.withColumn("age_band", F.concat((F.floor(F.col("age") / 10) * 10).cast("int").cast("string"), F.lit("s")))
        .groupBy("state", "age_band", "smoker_status")
        .agg(F.count("*").alias("members"), F.round(F.avg("annual_medical_cost_usd"), 0).alias("avg_cost"),
             F.round(F.expr("percentile_approx(annual_medical_cost_usd, 0.5)"), 0).alias("median_cost"),
             F.round(F.avg(F.greatest("diabetes", "coronary_heart_disease")) * 100, 1).alias("cardiometabolic_pct"),
             F.round(F.avg("region_diabetes_pct"), 1).alias("county_diabetes_pct")))
write(mart, "gold", "mart_risk_by_group")
# Rank within state: which groups are the costliest (window function)
w = Window.partitionBy("state").orderBy(F.desc("avg_cost"))
top = mart.filter("members >= 20").withColumn("rank_in_state", F.row_number().over(w)).filter("rank_in_state <= 2")

# COMMAND ----------
# STREAMING (near real time) - quote events from Azure Event Hubs (Kafka endpoint).
# On Databricks this cell runs as a separate continuous job; locally it is skipped.
QUOTE_EVENT = StructType([StructField("quote_id", LongType()), StructField("customer_id", StringType()),
                          StructField("plan", StringType()), StructField("risk_tier", StringType()),
                          StructField("quoted_premium", DoubleType()), StructField("event_time", TimestampType())])
if ON_DATABRICKS:
    events = (spark.readStream.format("kafka")
              .option("kafka.bootstrap.servers", "insurance-eh.servicebus.windows.net:9093")
              .option("subscribe", "quote-events").option("kafka.security.protocol", "SASL_SSL")
              .option("kafka.sasl.mechanism", "PLAIN")
              .option("kafka.sasl.jaas.config", dbutils.secrets.get("kv-insurance", "eventhub-jaas"))  # noqa: F821
              .load().select(F.from_json(F.col("value").cast("string"), QUOTE_EVENT).alias("e")).select("e.*"))
    (events.withWatermark("event_time", "10 minutes")
           .groupBy(F.window("event_time", "5 minutes"), "plan", "risk_tier")
           .agg(F.count("*").alias("quotes"), F.avg("quoted_premium").alias("avg_premium"))
           .writeStream.format("delta").outputMode("append")
           .option("checkpointLocation", f"{LAKE}/_checkpoints/quote_funnel")
           .start(f"{LAKE}/gold/stream_quote_funnel_5min"))

# COMMAND ----------
print("zone   | table                      | rows")
for z, n, c in audit: print(f"{z:6} | {n:26} | {c:,}")
print("\nTop-2 costliest groups per state (members >= 20):")
top.orderBy("state", "rank_in_state").show(10, truncate=False)
