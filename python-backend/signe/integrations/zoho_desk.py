"""Optional Zoho Desk integration for human-handoff tickets.

Runs only when ZOHO_DESK_ORG_ID, ZOHO_DESK_DEPARTMENT_ID and ZOHO_DESK_OAUTH_TOKEN
are set. Otherwise tickets stay in the local SQLite table. Uses the standard
library so the project needs no extra HTTP dependency.

API reference: https://desk.zoho.com/DeskAPIDocument#Tickets#Tickets_Createaticket
"""

from __future__ import annotations

import json
import logging
import urllib.error
import urllib.request

from .. import config

logger = logging.getLogger(__name__)

PRIORITY_MAP = {"low": "Low", "normal": "Medium", "high": "High", "urgent": "High"}


def create_ticket(
    ticket_id: str,
    category: str,
    priority: str,
    summary: str,
    customer_contact: str | None,
) -> str | None:
    """Create the ticket in Zoho Desk and return its Zoho id, or None if disabled or failed."""
    if not config.zoho_enabled():
        return None
    body = {
        "subject": f"[{ticket_id}] {category.replace('_', ' ').title()}",
        "departmentId": config.ZOHO_DESK_DEPARTMENT_ID,
        "description": summary,
        "priority": PRIORITY_MAP.get(priority, "Medium"),
        "channel": "Chat",
        "contact": {"lastName": "Signe customer", "phone": customer_contact or ""},
    }
    req = urllib.request.Request(
        f"{config.ZOHO_DESK_BASE_URL}/tickets",
        data=json.dumps(body).encode(),
        method="POST",
        headers={
            "Authorization": f"Zoho-oauthtoken {config.ZOHO_DESK_OAUTH_TOKEN}",
            "orgId": config.ZOHO_DESK_ORG_ID,
            "Content-Type": "application/json",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            return str(json.loads(resp.read()).get("id"))
    except (urllib.error.URLError, TimeoutError, ValueError) as exc:
        # The local ticket already exists, so a Zoho outage never loses a handoff.
        logger.warning("Zoho Desk ticket creation failed for %s: %s", ticket_id, exc)
        return None
