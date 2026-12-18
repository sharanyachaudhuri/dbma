#!/usr/bin/env bash
# Image build step: create the database, build the demo, train the models, then stop the database.
set -euo pipefail
cd "$(dirname "$0")/../part4_application"
initdb -D "$PGDATA" -U postgres -A trust -E UTF8 --locale=C.UTF-8 >/dev/null
bash ../deploy/pg.sh start
bash scripts/reset_demo.sh
bash ../deploy/pg.sh stop
echo "demo database built"
