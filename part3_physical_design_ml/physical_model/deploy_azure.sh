#!/usr/bin/env bash
# =====================================================================
# deploy_azure.sh - deploys the physical model to
# Azure Database for PostgreSQL - Flexible Server (PostgreSQL 16).
# Requires: Azure CLI (az login), psql.  Cost-conscious settings for a
# student subscription; production sizing is in the report (section 2.6).
# =====================================================================
set -euo pipefail
RG=rg-insurance-eda
LOC=eastus2
SERVER=pg-insurance-eda-$RANDOM
DB=insurance_eda
ADMIN=edaadmin
PASS=${PGPASSWORD:?set PGPASSWORD first}
MYIP=$(curl -s https://api.ipify.org)

az group create -n $RG -l $LOC

# Burstable B2s, 64 GB Premium SSD, zone-redundant HA off for the prototype,
# 7-day backups. Data is encrypted at rest by default (service-managed keys).
az postgres flexible-server create -g $RG -n $SERVER -l $LOC \
  --version 16 --tier Burstable --sku-name Standard_B2s --storage-size 64 \
  --admin-user $ADMIN --admin-password "$PASS" \
  --backup-retention 7 --public-access $MYIP --yes

# Enforce TLS and enable the extensions the design uses
az postgres flexible-server parameter set -g $RG -s $SERVER -n require_secure_transport --value on
az postgres flexible-server parameter set -g $RG -s $SERVER -n azure.extensions --value PG_CRON,PG_TRGM,PGAUDIT,PG_STAT_STATEMENTS
az postgres flexible-server parameter set -g $RG -s $SERVER -n shared_preload_libraries --value pg_cron,pgaudit,pg_stat_statements
az postgres flexible-server parameter set -g $RG -s $SERVER -n cron.database_name --value $DB
az postgres flexible-server parameter set -g $RG -s $SERVER -n pgaudit.log --value "read,write,role"
# Planner settings for SSD storage
az postgres flexible-server parameter set -g $RG -s $SERVER -n random_page_cost --value 1.1
az postgres flexible-server parameter set -g $RG -s $SERVER -n enable_partitionwise_join --value on
az postgres flexible-server parameter set -g $RG -s $SERVER -n enable_partitionwise_aggregate --value on
az postgres flexible-server restart -g $RG -n $SERVER

az postgres flexible-server db create -g $RG -s $SERVER -d $DB

export PGHOST=$SERVER.postgres.database.azure.com PGUSER=$ADMIN PGDATABASE=$DB PGSSLMODE=require
for f in 01_schemas_and_tables.sql 02_indexes.sql; do psql -v ON_ERROR_STOP=1 -f $f; done
# (load Gold data here: Databricks JDBC write or ADF copy activity, see report 4.3)
for f in 03_clustering_and_storage.sql 04_materialized_views.sql 05_security.sql 06_maintenance_azure.sql; do
  psql -v ON_ERROR_STOP=1 -f $f
done
echo "Deployed to $PGHOST"
