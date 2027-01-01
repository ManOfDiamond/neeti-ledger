"""Vercel serverless entrypoint for NeetiLedger.

Routes all /api/* requests through the existing NeetiHandler subclass.
Uses /tmp/neeti_ledger.db by default on Vercel (override with NEETI_DB_PATH).
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

# Ensure repository root is importable inside Vercel's Python runtime.
ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

os.environ.setdefault("NEETI_DB_PATH", "/tmp/neeti_ledger.db")

from backend.app import NeetiHandler, bootstrap_database  # noqa: E402

# Create schema & seed curated baseline on cold start (if DB is empty).
bootstrap_database()


class handler(NeetiHandler):  # noqa: N801 - Vercel expects lowercase `handler`
    """Serverless request handler compatible with @vercel/python."""
