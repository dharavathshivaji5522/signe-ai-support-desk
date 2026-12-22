from __future__ import annotations as _annotations

from typing import Any

from chatkit.agents import AgentContext
from pydantic import BaseModel


class SigneAgentContext(BaseModel):
    """What the agents know about the customer in this conversation."""

    customer_name: str | None = None
    order_id: str | None = None
    product: str | None = None
    size: str | None = None
    order_status: str | None = None
    verified: bool = False
    exchange_id: str | None = None
    refund_id: str | None = None
    ticket_id: str | None = None
    channel: str = "web"
    phone: str | None = None  # Internal only (not surfaced to UI)


class SigneAgentChatContext(AgentContext[dict]):
    """AgentContext wrapper used during ChatKit runs. Holds SigneAgentContext in `state`."""

    state: SigneAgentContext


class HeadlessChatContext:
    """Minimal stand-in for ChatKit's context, used by WhatsApp and the eval runner.

    Tools only need `.state` and an async `.stream()` for progress updates.
    """

    def __init__(self, state: SigneAgentContext) -> None:
        self.state = state

    async def stream(self, event: Any) -> None:  # progress updates have no UI here
        return None


def create_initial_context(channel: str = "web") -> SigneAgentContext:
    return SigneAgentContext(channel=channel)


def public_context(ctx: SigneAgentContext) -> dict:
    """Fields shown in the UI. Phone numbers never leave the backend."""
    data = ctx.model_dump()
    data.pop("phone", None)
    return {k: v for k, v in data.items() if v not in (None, False) or k == "verified"}
