"""NaqshaCheck AI entry point for Streamlit Community Cloud.

`streamlit run streamlit_app.py` sees the FastAPI `app` below and serves it
directly, so the Streamlit URL runs exactly the same React frontend and FastAPI
backend as `python run.py` on localhost:8000. There is one codebase and one UI.

Keys: add ANTHROPIC_API_KEY (and optionally OPENAI_API_KEY) in the app's
Secrets on share.streamlit.io, or in .env when running locally.
"""
from __future__ import annotations

import os
import sys
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "backend"))

# Load .env for local runs, then Streamlit secrets files, into environment variables.
try:
    from dotenv import load_dotenv

    load_dotenv(ROOT / ".env")
except Exception:
    pass

for secrets_file in (ROOT / ".streamlit" / "secrets.toml", Path.home() / ".streamlit" / "secrets.toml"):
    try:
        data = tomllib.loads(secrets_file.read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError):
        continue
    for key, value in data.items():
        if isinstance(value, (str, int, float, bool)) and not os.getenv(key):
            os.environ[key] = str(value)

from fastapi import FastAPI  # noqa: E402

from app.main import app as naqsha_app, lifespan  # noqa: E402

app = FastAPI(title="NaqshaCheck AI", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
app.mount("/", naqsha_app)
