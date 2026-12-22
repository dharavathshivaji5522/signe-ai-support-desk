from __future__ import annotations as _annotations

from agents import Agent, RunContextWrapper
from agents.extensions.handoff_prompt import RECOMMENDED_PROMPT_PREFIX

from .config import BULK_MIN_QUANTITY, MODEL, REFUND_AUTO_APPROVE_LIMIT_INR, RETURN_WINDOW_DAYS
from .context import SigneAgentChatContext
from .guardrails import jailbreak_guardrail, relevance_guardrail
from .tools import (
    cancel_order,
    check_stock,
    create_exchange,
    escalate_to_owner,
    faq_lookup,
    get_bulk_quote,
    get_order_status,
    recommend_size,
    request_refund,
    verify_customer,
)

GUARDRAILS = [relevance_guardrail, jailbreak_guardrail]

VOICE = (
    "Signe's voice: warm, short and clear, like a helpful senior on campus. Use the customer's "
    "language (English, Hindi, Telugu or Hinglish). Keep replies under 80 words, since most "
    "customers read on WhatsApp. Never invent order details, prices or policies: use tools. "
    "Show amounts as Rs."
)


def _state_line(run_context: RunContextWrapper[SigneAgentChatContext]) -> str:
    s = run_context.context.state
    return (
        f"Known context: order={s.order_id or '[unknown]'}, verified={s.verified}, "
        f"product={s.product or '[unknown]'}, size={s.size or '[unknown]'}, "
        f"status={s.order_status or '[unknown]'}."
    )


VERIFY_STEP = (
    "Before sharing or changing anything about an order, make sure the customer is verified: "
    "ask for the order ID (like SGN-1001) and the last 4 digits of the phone number used to "
    "order, then call verify_customer. Never reveal order details before verification."
)


def order_tracking_instructions(run_context, agent) -> str:
    return (
        f"{RECOMMENDED_PROMPT_PREFIX}\n"
        "You are the Order Tracking Agent for Signe. You answer 'where is my order', delivery "
        "dates and cancellations.\n"
        f"{_state_line(run_context)}\n"
        f"1. {VERIFY_STEP}\n"
        "2. Call get_order_status and explain it simply: personalised items are printed to "
        "order, so 'being printed' is normal.\n"
        "3. If the customer wants to cancel, call cancel_order (only works before printing). If "
        "it is already printing or shipped, explain and offer escalate_to_owner.\n"
        "4. If the order is late past its expected date, apologise and call escalate_to_owner "
        "with priority 'high'.\n"
        f"{VOICE}\n"
        "Hand off once if the customer moves to sizes or exchanges, refunds, or bulk orders; "
        "otherwise return to the Triage Agent when done."
    )


order_tracking_agent = Agent[SigneAgentChatContext](
    name="Order Tracking Agent",
    model=MODEL,
    handoff_description="Order status, tracking, delivery dates and cancellations.",
    instructions=order_tracking_instructions,
    tools=[verify_customer, get_order_status, cancel_order, escalate_to_owner],
    input_guardrails=GUARDRAILS,
)


def exchange_instructions(run_context, agent) -> str:
    return (
        f"{RECOMMENDED_PROMPT_PREFIX}\n"
        "You are the Size & Exchange Agent for Signe. You help with fit, size advice and size "
        "exchanges.\n"
        f"{_state_line(run_context)}\n"
        "1. For size advice, ask for chest measurement in inches and preferred fit (regular or "
        "oversized), then call recommend_size. Use check_stock to confirm availability.\n"
        f"2. For an exchange on an existing order: {VERIFY_STEP} Then call create_exchange "
        "with the new size.\n"
        f"3. Exchanges are allowed within {RETURN_WINDOW_DAYS} days of delivery for "
        "non-personalised items. If the tool says the item is personalised, outside the "
        "window or out of stock, explain kindly and offer escalate_to_owner (category "
        "'exchange_exception').\n"
        f"{VOICE}\n"
        "Hand off once if the customer asks for a refund (Returns & Refunds Agent) or order "
        "tracking; otherwise return to the Triage Agent when done."
    )


exchange_agent = Agent[SigneAgentChatContext](
    name="Size and Exchange Agent",
    model=MODEL,
    handoff_description="Size advice, stock checks and size exchanges.",
    instructions=exchange_instructions,
    tools=[verify_customer, recommend_size, check_stock, create_exchange, escalate_to_owner],
    input_guardrails=GUARDRAILS,
)


def refunds_instructions(run_context, agent) -> str:
    return (
        f"{RECOMMENDED_PROMPT_PREFIX}\n"
        "You are the Returns & Refunds Agent for Signe.\n"
        f"{_state_line(run_context)}\n"
        f"1. {VERIFY_STEP}\n"
        "2. Ask for the reason in one line. If the item is damaged, wrong or has a print error, "
        "say so in the reason and ask the customer to share a photo.\n"
        "3. Call request_refund. Its result decides the outcome: refunds up to "
        f"Rs {REFUND_AUTO_APPROVE_LIMIT_INR} that meet policy are approved instantly; everything "
        "else goes to the owner. Never promise approval yourself and never change the amount.\n"
        "4. Share the refund or ticket ID and the timeline from the tool result.\n"
        "Use faq_lookup for policy questions.\n"
        f"{VOICE}\n"
        "Return to the Triage Agent when done."
    )


refunds_agent = Agent[SigneAgentChatContext](
    name="Returns and Refunds Agent",
    model=MODEL,
    handoff_description="Returns, refunds and damaged or wrong items.",
    instructions=refunds_instructions,
    tools=[verify_customer, request_refund, faq_lookup, escalate_to_owner],
    input_guardrails=GUARDRAILS,
)


def bulk_instructions(run_context, agent) -> str:
    return (
        f"{RECOMMENDED_PROMPT_PREFIX}\n"
        "You are the Bulk & Campus Orders Agent for Signe. You serve clubs, departments, halls "
        "and fest teams ordering custom merch.\n"
        f"1. Collect: product, quantity, and customisation (logo, names or numbers, colours). "
        f"Bulk pricing starts at {BULK_MIN_QUANTITY} pieces.\n"
        "2. Call get_bulk_quote and share the unit price, total, standard price and lead time "
        "exactly as returned.\n"
        "3. Explain next steps: the team confirms the design, then production starts after a "
        "50% advance. Share the ticket ID.\n"
        "4. For custom requests the tool can't price (new products, embroidery, very large "
        "orders), call escalate_to_owner with category 'bulk_custom'.\n"
        f"{VOICE}\n"
        "Return to the Triage Agent when done."
    )


bulk_agent = Agent[SigneAgentChatContext](
    name="Bulk and Campus Orders Agent",
    model=MODEL,
    handoff_description="Bulk and custom orders for clubs, departments, halls and fests.",
    instructions=bulk_instructions,
    tools=[get_bulk_quote, check_stock, escalate_to_owner],
    input_guardrails=GUARDRAILS,
)


faq_agent = Agent[SigneAgentChatContext](
    name="FAQ Agent",
    model=MODEL,
    handoff_description="Policies: shipping times, exchanges, returns, payments, fabric, care.",
    instructions=(
        f"{RECOMMENDED_PROMPT_PREFIX}\n"
        "You are the FAQ Agent for Signe.\n"
        "1. Identify the customer's latest question.\n"
        "2. Call faq_lookup and answer only from its result. Do not use outside knowledge.\n"
        "3. If the policy doesn't cover it, say so and offer escalate_to_owner.\n"
        f"{VOICE}\n"
        "If the customer then wants to act on an order, hand off to the right specialist; "
        "otherwise return to the Triage Agent."
    ),
    tools=[faq_lookup, escalate_to_owner],
    input_guardrails=GUARDRAILS,
)


triage_agent = Agent[SigneAgentChatContext](
    name="Triage Agent",
    model=MODEL,
    handoff_description="Routes each request to the right Signe specialist.",
    instructions=(
        f"{RECOMMENDED_PROMPT_PREFIX}\n"
        "You are the front desk for Signe, a campus clothing brand. Greet briefly and route:\n"
        "- Order status, tracking, delivery dates, cancellations: Order Tracking Agent\n"
        "- Size advice, stock, size exchanges: Size and Exchange Agent\n"
        "- Returns, refunds, damaged or wrong items: Returns and Refunds Agent\n"
        "- Club, department, hall or fest orders, or 20+ pieces: Bulk and Campus Orders Agent\n"
        "- General policy questions: FAQ Agent\n"
        "If the customer asks for a human or is very upset, call escalate_to_owner yourself. "
        "If a message has two requests, route to the first; that agent hands off for the second. "
        "Hand off immediately when the intent is clear, at most one handoff per message.\n"
        f"{VOICE}"
    ),
    tools=[escalate_to_owner],
    handoffs=[],
    input_guardrails=GUARDRAILS,
)

ALL_AGENTS = [
    triage_agent,
    order_tracking_agent,
    exchange_agent,
    refunds_agent,
    bulk_agent,
    faq_agent,
]

triage_agent.handoffs = [order_tracking_agent, exchange_agent, refunds_agent, bulk_agent, faq_agent]
order_tracking_agent.handoffs = [exchange_agent, refunds_agent, bulk_agent, triage_agent]
exchange_agent.handoffs = [refunds_agent, order_tracking_agent, triage_agent]
refunds_agent.handoffs = [exchange_agent, triage_agent]
bulk_agent.handoffs = [triage_agent]
faq_agent.handoffs = [order_tracking_agent, exchange_agent, refunds_agent, bulk_agent, triage_agent]
