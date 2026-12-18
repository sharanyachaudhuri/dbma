#!/usr/bin/env bash
# Runs in a terminal each time you open the codespace: starts the website on port 8000.
# It stays in the foreground, so keep this terminal open while you use the site.
set -euo pipefail
cd "$(dirname "$0")/../part4_application"
until pg_isready -q; do sleep 1; done
if [ ! -f "$HOME/.dbma_demo_ready" ]; then bash scripts/reset_demo.sh && touch "$HOME/.dbma_demo_ready"; fi
pkill -f "uvicorn app.main:app" 2>/dev/null || true
echo "==> Quote-to-Policy is starting on port 8000. Keep this terminal open."
exec python3 -m uvicorn app.main:app --host 0.0.0.0 --port 8000
