"""WhatsApp channel: the same agents, answering real customers on WhatsApp.

Meta calls GET /whatsapp/webhook once to verify the URL, then POSTs each incoming
message. We reply 200 immediately and run the agents in the background, because
Meta retries webhooks that take too long.
"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field
from typing import Any

from agents import InputGuardrailTripwireTriggered, Runner
from agents.exceptions import MaxTurnsExceeded
from fastapi import APIRouter, BackgroundTasks, HTTPException, Request
from fastapi.responses import PlainTextResponse

from signe import config, db
from signe.agents import ALL_AGENTS, triage_agent
from signe.context import HeadlessChatContext, SigneAgentContext, create_initial_context
from signe.integrations import whatsapp

logger = logging.getLogger(__name__)
router = APIRouter()

REFUSAL = "Sorry, I can only help with Signe orders, sizes, exchanges, refunds and bulk orders."
FALLBACK = "Sorry, something went wrong on our side. The Signe team will reply to you shortly."


@dataclass
class WhatsAppSession:
    context: SigneAgentContext
    input_items: list[Any] = field(default_factory=list)
    agent_name: str = triage_agent.name


_sessions: dict[str, WhatsAppSession] = {}
_seen_message_ids: set[str] = set()
_AGENTS = {a.name: a for a in ALL_AGENTS}


async def handle_message(sender: str, text: str) -> str:
    """Run one customer message through the agents and return the reply text."""
    session = _sessions.get(sender)
    if session is None:
        ctx = create_initial_context(channel="whatsapp")
        ctx.phone = f"+{sender.lstrip('+')}"
        session = _sessions[sender] = WhatsAppSession(context=ctx)
    session.input_items.append({"role": "user", "content": text})
    tickets_before = session.context.ticket_id
    started = time.monotonic()
    blocked = False
    try:
        result = await Runner.run(
            _AGENTS.get(session.agent_name, triage_agent),
            session.input_items,
            context=HeadlessChatContext(session.context),
            max_turns=12,
        )
        reply = str(result.final_output)
        session.input_items = result.to_input_list()
        session.agent_name = result.last_agent.name
        tools = [
            getattr(i.raw_item, "name", "") for i in result.new_items if i.type == "tool_call_item"
        ]
    except InputGuardrailTripwireTriggered:
        reply, tools, blocked = REFUSAL, [], True
        session.input_items.append({"role": "assistant", "content": reply})
    except MaxTurnsExceeded:
        reply, tools = FALLBACK, []
    db.log_turn(
        "whatsapp",
        sender,
        session.agent_name,
        tools,
        escalated=session.context.ticket_id != tickets_before,
        blocked=blocked,
        latency_ms=int((time.monotonic() - started) * 1000),
    )
    return reply


async def _process(sender: str, text: str) -> None:
    try:
        reply = await handle_message(sender, text)
    except Exception:
        logger.exception("WhatsApp handling failed")
        reply = FALLBACK
    whatsapp.send_text(sender, reply)


@router.get("/whatsapp/webhook")
async def verify(request: Request) -> PlainTextResponse:
    params = request.query_params
    if (
        params.get("hub.mode") == "subscribe"
        and config.WHATSAPP_VERIFY_TOKEN
        and params.get("hub.verify_token") == config.WHATSAPP_VERIFY_TOKEN
    ):
        return PlainTextResponse(params.get("hub.challenge", ""))
    raise HTTPException(status_code=403, detail="Verification failed")


@router.post("/whatsapp/webhook")
async def receive(request: Request, background: BackgroundTasks) -> dict[str, str]:
    payload = await request.json()
    for message_id, sender, text in whatsapp.extract_text_messages(payload):
        if message_id in _seen_message_ids:  # Meta can deliver the same message twice
            continue
        _seen_message_ids.add(message_id)
        background.add_task(_process, sender, text)
    return {"status": "received"}
