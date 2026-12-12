"""Vercel entry point (FastAPI preset). Read-only showcase: set HRIS_READONLY=1 and HRIS_DEMO_PASSWORD in the Vercel project."""
from app.main import app  # noqa: F401
