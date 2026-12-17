#!/usr/bin/env bash
# Builds the full Part III + Part IV database. Usage: DB=insurance_app ./build_database.sh
set -euo pipefail
cd "$(dirname "$0")"
P3=../../part3_physical_design_ml/physical_model
PSQL="psql -v ON_ERROR_STOP=1 -q -d ${DB:-insurance_app}"
$PSQL -f $P3/01_schemas_and_tables.sql
$PSQL -f $P3/02_indexes.sql
$PSQL -f $P3/03_clustering_and_storage.sql
$PSQL -f 09_part4_column_changes.sql
$PSQL -f $P3/04_materialized_views.sql
$PSQL -f $P3/05_security.sql
$PSQL -f 10_part4_additions.sql
echo "database ${DB:-insurance_app} built"
