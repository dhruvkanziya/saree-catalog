"""Reads all settings from the .env file, in one place."""
import os
from pathlib import Path

from dotenv import load_dotenv

BACKEND_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BACKEND_DIR / ".env")

AI_MODE = os.getenv("AI_MODE", "mock").strip().lower()
TEXT_MODEL = os.getenv("TEXT_MODEL", "gemini-3.8-flash")
IMAGE_MODEL = os.getenv("IMAGE_MODEL", "gemini-3.1-flash-image")

DATA_DIR = Path(os.getenv("DATA_DIR") or BACKEND_DIR / "data")
DATA_DIR.mkdir(parents=True, exist_ok=True)

# Empty = keep images on this computer. On Cloud Run, give a Cloud Storage bucket name.
GCS_BUCKET = os.getenv("GCS_BUCKET", "").strip()

DATABASE_URL = os.getenv("DATABASE_URL", "").strip() or f"sqlite:///{DATA_DIR / 'app.db'}"
# Supabase gives "postgresql://..."; SQLAlchemy needs to know which driver to use.
for prefix in ("postgresql://", "postgres://"):
    if DATABASE_URL.startswith(prefix):
        DATABASE_URL = "postgresql+psycopg://" + DATABASE_URL[len(prefix):]
