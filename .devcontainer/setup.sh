#!/usr/bin/env bash
# Runs once, when the codespace is created: installs the tools and builds the demo database.
set -euo pipefail
cd "$(dirname "$0")/.."
echo "==> Installing the PostgreSQL client"
sudo apt-get update -qq && sudo apt-get install -y -qq --no-install-recommends postgresql-client >/dev/null
echo "==> Installing the Python packages"
python3 -m pip install -q --upgrade pip
python3 -m pip install -q -r requirements.txt
echo "==> Waiting for the database"
until pg_isready -q; do sleep 1; done
echo "==> Building the demo database and training the first models"
cd part4_application
bash scripts/reset_demo.sh
touch "$HOME/.dbma_demo_ready"
