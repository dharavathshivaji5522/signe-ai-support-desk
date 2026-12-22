"""WhatsApp Cloud API helpers: send replies and parse incoming webhook messages.

Docs: https://developers.facebook.com/docs/whatsapp/cloud-api
"""

from __future__ import annotations

import json
import logging
import urllib.error
import urllib.request
from typing import Any

from .. import config

logger = logging.getLogger(__name__)


def send_text(to: str, text: str) -> bool:
    """Send a plain-text WhatsApp message. Returns False when disabled or on failure."""
    if not config.whatsapp_enabled():
        logger.info("WhatsApp disabled; would send to %s: %s", to, text[:80])
        return False
    url = (
        f"https://graph.facebook.com/{config.WHATSAPP_GRAPH_VERSION}/"
        f"{config.WHATSAPP_PHONE_NUMBER_ID}/messages"
    )
    body = {
        "messaging_product": "whatsapp",
        "to": to.lstrip("+"),
        "type": "text",
        "text": {"body": text[:4000]},
    }
    req = urllib.request.Request(
        url,
        data=json.dumps(body).encode(),
        method="POST",
        headers={
            "Authorization": f"Bearer {config.WHATSAPP_TOKEN}",
            "Content-Type": "application/json",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=10):
            return True
    except (urllib.error.URLError, TimeoutError) as exc:
        logger.warning("WhatsApp send failed: %s", exc)
        return False


def extract_text_messages(payload: dict[str, Any]) -> list[tuple[str, str, str]]:
    """Return (message_id, sender_phone, text) for each incoming text message in a webhook."""
    out: list[tuple[str, str, str]] = []
    for entry in payload.get("entry", []):
        for change in entry.get("changes", []):
            for msg in change.get("value", {}).get("messages", []) or []:
                if msg.get("type") == "text":
                    out.append((msg.get("id", ""), msg.get("from", ""), msg["text"]["body"]))
    return out
