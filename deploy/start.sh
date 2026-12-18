#!/usr/bin/env bash
# Container start: start PostgreSQL with the demo built into the image, then the website.
# Every restart starts again from the same clean demo data.
set -euo pipefail
cd "$(dirname "$0")/../part4_application"
bash ../deploy/pg.sh start
exec python3 -m uvicorn app.main:app --host 0.0.0.0 --port "${PORT:-10000}" --proxy-headers --forwarded-allow-ips="*"
