"""Settings shared by the web app and the ML module (environment variables override defaults)."""
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]                     # part4_application/
DATABASE_URL = os.environ.get("DATABASE_URL", "postgresql+psycopg://postgres@/insurance_app?host=/tmp&port=5433")
LAKE_DIR = Path(os.environ.get("LAKE_DIR", ROOT / "lake"))     # data lake root (landing/bronze/silver/gold/models)
SQL_ECHO = os.environ.get("SQL_ECHO", "0") == "1"
QUOTE_VALID_DAYS = 30
