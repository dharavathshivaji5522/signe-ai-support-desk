"""Agent tools. Each one is a thin wrapper over services.py.

Order-specific tools refuse to act until the customer is verified for that order
(order ID + last 4 digits of the phone used to order), so the model can never
leak or change someone else's order.
"""

from __future__ import annotations as _annotations

import logging

from agents import RunContextWrapper, function_tool
from chatkit.types import ProgressUpdateEvent

from . import knowledge, services
from .context import SigneAgentChatContext

logger = logging.getLogger(__name__)
Ctx = RunContextWrapper[SigneAgentChatContext]


async def _progress(context: Ctx, text: str) -> None:
    try:
        await context.context.stream(ProgressUpdateEvent(text=text))
    except Exception:  # progress is cosmetic; never fail a tool because of it
        logger.debug("Progress update skipped", exc_info=True)


def _require_verified(context: Ctx, order_id: str) -> str | None:
    state = context.context.state
    oid = services._norm_order_id(order_id)
    if not state.verified or state.order_id != oid:
        return (
            f"Not verified for {oid}. Ask the customer for the order ID and the last 4 digits "
            "of the phone number used to order, then call verify_customer."
        )
    return None


@function_tool
async def verify_customer(context: Ctx, order_id: str, phone_last4: str) -> str:
    """Verify the customer owns an order using the order ID and last 4 phone digits."""
    await _progress(context, f"Verifying order {order_id}...")
    res = services.verify_customer(order_id, phone_last4)
    if not res.ok or not res.data:
        return res.message
    o = res.data
    state = context.context.state
    state.verified = True
    state.order_id = o["order_id"]
    state.customer_name = o["customer_name"]
    state.product = o["product_name"]
    state.size = o["size"]
    state.order_status = o["status"]
    state.phone = o["phone"]
    return f"Verified {o['customer_name']} for order {o['order_id']}."


@function_tool
async def get_order_status(context: Ctx, order_id: str) -> str:
    """Get status, courier, tracking number and expected date for a verified order."""
    if err := _require_verified(context, order_id):
        return err
    await _progress(context, "Checking order status...")
    res = services.order_status(order_id)
    if res.ok and res.data:
        context.context.state.order_status = res.data["status"]
    return res.message


@function_tool
async def cancel_order(context: Ctx, order_id: str) -> str:
    """Cancel a verified order that has not started printing, and refund it."""
    if err := _require_verified(context, order_id):
        return err
    res = services.cancel_order(order_id)
    if res.ok:
        context.context.state.order_status = "cancelled"
    return res.message


@function_tool
async def recommend_size(context: Ctx, chest_inches: float, fit: str = "regular") -> str:
    """Recommend a size from the chest measurement in inches. fit: 'regular' or 'oversized'."""
    return services.recommend_size(chest_inches, fit).message


@function_tool
async def check_stock(context: Ctx, product: str, size: str) -> str:
    """Check whether a product is in stock in a size. product can be a name or product ID."""
    await _progress(context, f"Checking stock for {product} in {size}...")
    return services.check_stock(product, size).message


@function_tool
async def create_exchange(context: Ctx, order_id: str, new_size: str) -> str:
    """Create a size exchange for a verified order (or change size before printing)."""
    if err := _require_verified(context, order_id):
        return err
    await _progress(context, "Creating exchange...")
    res = services.create_exchange(order_id, new_size)
    if res.ok and res.data:
        context.context.state.exchange_id = res.data["exchange_id"]
    if res.ok and not res.data:
        context.context.state.size = new_size.upper()
    return res.message


@function_tool
async def request_refund(context: Ctx, order_id: str, reason: str) -> str:
    """Request a refund for a verified order. Small eligible refunds are auto-approved;
    everything else is sent to the owner for approval."""
    if err := _require_verified(context, order_id):
        return err
    await _progress(context, "Processing refund request...")
    res = services.request_refund(order_id, reason)
    if res.data:
        context.context.state.refund_id = res.data.get("refund_id")
        context.context.state.ticket_id = res.data.get("ticket_id") or (
            context.context.state.ticket_id
        )
    return res.message


@function_tool
async def get_bulk_quote(context: Ctx, product: str, quantity: int, customisation: str = "") -> str:
    """Quote bulk pricing for clubs, departments, halls or fests, and log the enquiry."""
    await _progress(context, "Preparing bulk quote...")
    res = services.bulk_quote(product, quantity, customisation)
    if res.data:
        context.context.state.ticket_id = res.data["ticket_id"]
    return res.message


@function_tool
async def escalate_to_owner(
    context: Ctx, summary: str, priority: str = "normal", category: str = "general"
) -> str:
    """Hand the conversation to the Signe team. Use for anything outside policy, angry
    customers, exceptions, or when the customer asks for a human."""
    state = context.context.state
    res = services.create_ticket(
        category=category,
        priority=priority,
        summary=summary,
        order_id=state.order_id,
        customer_contact=state.phone,
    )
    state.ticket_id = res.data["ticket_id"] if res.data else None
    return (
        f"{res.message} Tell the customer the Signe team will reply within working hours "
        "(10 am to 8 pm IST) and share the ticket ID."
    )


@function_tool
async def faq_lookup(context: Ctx, question: str) -> str:
    """Look up Signe's policies (shipping, exchanges, refunds, bulk orders, payment, care)."""
    hits = knowledge.search(question)
    if not hits:
        return "No policy found for this. Offer to escalate to the Signe team."
    return "\n\n".join(f"{title}: {body}" for title, body in hits)
