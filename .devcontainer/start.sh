#!/usr/bin/env bash
# Runs every time the codespace starts: starts the website on port 8000.
set -euo pipefail
cd "$(dirname "$0")/../part4_application"
until pg_isready -q; do sleep 1; done
if [ ! -f "$HOME/.dbma_demo_ready" ]; then bash scripts/reset_demo.sh && touch "$HOME/.dbma_demo_ready"; fi
pkill -f "uvicorn app.main:app" 2>/dev/null || true
nohup python3 -m uvicorn app.main:app --host 0.0.0.0 --port 8000 > /tmp/quote_to_policy.log 2>&1 &
echo "Quote-to-Policy is starting on port 8000 (log: /tmp/quote_to_policy.log)"
