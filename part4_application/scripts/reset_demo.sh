#!/usr/bin/env bash
# Rebuilds the database and the data lake from scratch and runs the INITIAL pipeline.
# Usage: PGHOST=... PGPORT=... PGUSER=... scripts/reset_demo.sh
set -euo pipefail
cd "$(dirname "$0")/.."
DB=${DB:-insurance_app}
psql -q -d postgres -c "DROP DATABASE IF EXISTS $DB" -c "CREATE DATABASE $DB"
DB=$DB db/build_database.sh
psql -q -v ON_ERROR_STOP=1 -d $DB -f db/20_reference_data.sql
rm -rf lake demo_batches
python3 scripts/make_demo_batches.py
python3 -m ml_module run --trigger INITIAL
