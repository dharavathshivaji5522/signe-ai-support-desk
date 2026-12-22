"""Runtime settings for the Signe support agents.

Every value can be overridden with an environment variable, so the same code runs
locally, in tests, and in production (Render, Railway, Docker) without edits.
"""

from __future__ import annotations

import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent


def _int(name: str, default: int) -> int:
    try:
        return int(os.environ.get(name, default))
    except ValueError:
        return default


# Models
MODEL = os.environ.get("SIGNE_MODEL", "gpt-5.2")
GUARDRAIL_MODEL = os.environ.get("SIGNE_GUARDRAIL_MODEL", "gpt-4.1-mini")

# Business rules (edit to match Signe's real policy)
REFUND_AUTO_APPROVE_LIMIT_INR = _int("SIGNE_REFUND_AUTO_APPROVE_LIMIT", 500)
RETURN_WINDOW_DAYS = _int("SIGNE_RETURN_WINDOW_DAYS", 7)
BULK_MIN_QUANTITY = _int("SIGNE_BULK_MIN_QTY", 20)

# Storage
DB_PATH = Path(os.environ.get("SIGNE_DB_PATH", BASE_DIR / "data" / "signe.db"))
SEED_PATH = Path(os.environ.get("SIGNE_SEED_PATH", BASE_DIR / "data" / "seed.json"))
POLICY_PATH = Path(os.environ.get("SIGNE_POLICY_PATH", BASE_DIR / "knowledge" / "policies.md"))

# Optional integrations: leave empty to run fully offline
ZOHO_DESK_BASE_URL = os.environ.get("ZOHO_DESK_BASE_URL", "https://desk.zoho.in/api/v1")
ZOHO_DESK_ORG_ID = os.environ.get("ZOHO_DESK_ORG_ID", "")
ZOHO_DESK_DEPARTMENT_ID = os.environ.get("ZOHO_DESK_DEPARTMENT_ID", "")
ZOHO_DESK_OAUTH_TOKEN = os.environ.get("ZOHO_DESK_OAUTH_TOKEN", "")

WHATSAPP_TOKEN = os.environ.get("WHATSAPP_TOKEN", "")
WHATSAPP_PHONE_NUMBER_ID = os.environ.get("WHATSAPP_PHONE_NUMBER_ID", "")
WHATSAPP_VERIFY_TOKEN = os.environ.get("WHATSAPP_VERIFY_TOKEN", "")
WHATSAPP_GRAPH_VERSION = os.environ.get("WHATSAPP_GRAPH_VERSION", "v21.0")
OWNER_WHATSAPP_NUMBER = os.environ.get("SIGNE_OWNER_WHATSAPP", "")

# Admin endpoints (/admin/*) require this token
ADMIN_TOKEN = os.environ.get("SIGNE_ADMIN_TOKEN", "")

# CORS for the web UI
ALLOWED_ORIGINS = [
    o.strip()
    for o in os.environ.get("SIGNE_ALLOWED_ORIGINS", "http://localhost:3000").split(",")
    if o.strip()
]


def zoho_enabled() -> bool:
    return bool(ZOHO_DESK_ORG_ID and ZOHO_DESK_DEPARTMENT_ID and ZOHO_DESK_OAUTH_TOKEN)


def whatsapp_enabled() -> bool:
    return bool(WHATSAPP_TOKEN and WHATSAPP_PHONE_NUMBER_ID)
