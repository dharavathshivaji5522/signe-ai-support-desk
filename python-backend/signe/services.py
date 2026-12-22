"""Signe business logic.

Pure functions with no LLM calls. The agent tools in tools.py are thin wrappers
around these, which keeps the rules testable offline (see tests/test_services.py)
and keeps money and stock decisions out of the model's hands.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from . import config, db
from .integrations import whatsapp, zoho_desk

SIZES = ["S", "M", "L", "XL", "XXL"]


@dataclass
class Result:
    ok: bool
    message: str
    data: dict[str, Any] | None = None


# ---------------------------------------------------------------- helpers


def _norm_order_id(order_id: str) -> str:
    oid = order_id.strip().upper().replace(" ", "")
    if re.fullmatch(r"\d{3,6}", oid):
        oid = f"SGN-{oid}"
    if oid.startswith("SGN") and "-" not in oid:
        oid = f"SGN-{oid[3:]}"
    return oid


def _norm_size(size: str) -> str | None:
    s = size.strip().upper().replace("EXTRA LARGE", "XL").replace("2XL", "XXL")
    aliases = {"SMALL": "S", "MEDIUM": "M", "LARGE": "L", "XXXL": "XXL"}
    s = aliases.get(s, s)
    return s if s in SIZES else None


def rs(amount: int) -> str:
    """Format rupees Indian-style: 125000 -> Rs 1,25,000."""
    s = str(int(amount))
    if len(s) > 3:
        head, tail = s[:-3], s[-3:]
        groups = []
        while len(head) > 2:
            groups.insert(0, head[-2:])
            head = head[:-2]
        if head:
            groups.insert(0, head)
        s = ",".join(groups) + "," + tail
    return f"Rs {s}"


def _days_since(iso: str | None) -> int | None:
    if not iso:
        return None
    return (db.now() - datetime.fromisoformat(iso)).days


def find_product(conn, query: str) -> dict[str, Any] | None:
    q = query.strip().lower()
    product = db.row(conn, "SELECT * FROM products WHERE lower(product_id)=?", (q,))
    if product:
        return product
    best, best_score = None, 0
    for p in db.rows(conn, "SELECT * FROM products"):
        words = set(re.findall(r"[a-z]+", p["name"].lower()))
        score = len(words & set(re.findall(r"[a-z]+", q)))
        if score > best_score:
            best, best_score = p, score
    return best


def _get_order(conn, order_id: str) -> dict[str, Any] | None:
    return db.row(
        conn,
        "SELECT o.*, p.name AS product_name, p.personalised FROM orders o "
        "JOIN products p USING (product_id) WHERE o.order_id=?",
        (_norm_order_id(order_id),),
    )


# ---------------------------------------------------------------- identity


def verify_customer(order_id: str, phone_last4: str) -> Result:
    """Customers prove ownership with the last 4 digits of the phone used to order."""
    digits = re.sub(r"\D", "", phone_last4)[-4:]
    with db.connection() as conn:
        order = _get_order(conn, order_id)
    if not order:
        return Result(False, f"No order found with ID {_norm_order_id(order_id)}.")
    if len(digits) != 4 or not order["phone"].endswith(digits):
        return Result(False, "Those phone digits don't match this order. Nothing was shared.")
    return Result(True, "Verified.", order)


# ---------------------------------------------------------------- orders


STATUS_TEXT = {
    "placed": "Order received and queued for printing",
    "in_production": "Being printed and stitched",
    "shipped": "Shipped",
    "delivered": "Delivered",
    "cancelled": "Cancelled",
}


def order_status(order_id: str) -> Result:
    with db.connection() as conn:
        o = _get_order(conn, order_id)
    if not o:
        return Result(False, f"No order found with ID {_norm_order_id(order_id)}.")
    parts = [
        f"Order {o['order_id']}: {o['product_name']} (size {o['size']}, qty {o['quantity']})",
        f"Status: {STATUS_TEXT.get(o['status'], o['status'])}",
    ]
    if o["status"] == "shipped":
        parts.append(f"Courier: {o['courier']}, tracking number {o['awb']}")
    if o["eta"] and o["status"] in {"placed", "in_production", "shipped"}:
        parts.append(f"Expected by {o['eta'][:10]}")
    if o["delivered_at"]:
        parts.append(f"Delivered on {o['delivered_at'][:10]}")
    return Result(True, ". ".join(parts) + ".", o)


def cancel_order(order_id: str) -> Result:
    with db.connection() as conn:
        o = _get_order(conn, order_id)
        if not o:
            return Result(False, f"No order found with ID {_norm_order_id(order_id)}.")
        if o["status"] != "placed":
            return Result(
                False,
                f"Order {o['order_id']} is already '{o['status']}', so it can't be cancelled "
                "automatically. Escalate to the owner if the customer still wants to cancel.",
            )
        conn.execute("UPDATE orders SET status='cancelled' WHERE order_id=?", (o["order_id"],))
        conn.execute(
            "UPDATE stock SET quantity=quantity+? WHERE product_id=? AND size=?",
            (o["quantity"], o["product_id"], o["size"]),
        )
    refund = request_refund(o["order_id"], "Cancelled before printing")
    return Result(True, f"Order {o['order_id']} cancelled. {refund.message}", o)


# ---------------------------------------------------------------- sizing and stock


def size_chart() -> dict[str, list[int]]:
    with db.connection() as conn:
        r = db.row(conn, "SELECT value FROM meta WHERE key='size_chart'")
    return json.loads(r["value"]) if r else {}


def recommend_size(chest_inches: float, fit: str = "regular") -> Result:
    chart = size_chart()
    pick = None
    for size in SIZES:
        low, high = chart.get(size, [0, 0])
        if low <= chest_inches <= high:
            pick = size
            break
    if pick is None:
        pick = "S" if chest_inches < chart.get("S", [36])[0] else "XXL"
    if fit.lower().startswith("over") and pick != "XXL":
        pick = SIZES[SIZES.index(pick) + 1]
        note = "One size up for a relaxed, oversized look."
    else:
        note = "True to the size chart for a regular fit."
    low, high = chart.get(pick, [0, 0])
    return Result(True, f"Recommended size {pick} (chest {low}-{high} in). {note}", {"size": pick})


def check_stock(product: str, size: str) -> Result:
    s = _norm_size(size)
    if not s:
        return Result(False, f"'{size}' isn't a size we stock. Sizes: {', '.join(SIZES)}.")
    with db.connection() as conn:
        p = find_product(conn, product)
        if not p:
            return Result(False, f"No product matching '{product}'.")
        all_stock = db.rows(
            conn, "SELECT size, quantity FROM stock WHERE product_id=?", (p["product_id"],)
        )
    qty = next((r["quantity"] for r in all_stock if r["size"] == s), 0)
    available = [
        r["size"]
        for r in sorted(all_stock, key=lambda r: SIZES.index(r["size"]))
        if r["quantity"] > 0
    ]
    if qty > 0:
        return Result(True, f"{p['name']} in {s}: in stock ({qty} left).", {"qty": qty})
    return Result(
        False,
        f"{p['name']} in {s} is out of stock. Available sizes: {', '.join(available) or 'none'}.",
        {"available": available},
    )


# ---------------------------------------------------------------- exchanges


def create_exchange(order_id: str, to_size: str) -> Result:
    s = _norm_size(to_size)
    if not s:
        return Result(False, f"'{to_size}' isn't a valid size. Sizes: {', '.join(SIZES)}.")
    with db.connection() as conn:
        o = _get_order(conn, order_id)
        if not o:
            return Result(False, f"No order found with ID {_norm_order_id(order_id)}.")
        if o["size"] == s:
            return Result(False, f"Order {o['order_id']} is already size {s}.")
        if o["status"] == "placed":
            conn.execute("UPDATE orders SET size=? WHERE order_id=?", (s, o["order_id"]))
            return Result(True, f"Updated order {o['order_id']} to size {s} before printing.")
        if o["status"] != "delivered":
            return Result(
                False,
                f"Order {o['order_id']} is '{o['status']}'. Size exchanges open after delivery.",
            )
        days = _days_since(o["delivered_at"]) or 0
        if days > config.RETURN_WINDOW_DAYS:
            return Result(
                False,
                f"Delivered {days} days ago, outside the {config.RETURN_WINDOW_DAYS}-day "
                "exchange window. Escalate to the owner for an exception.",
            )
        if o["personalised"]:
            return Result(
                False,
                f"{o['product_name']} is personalised, so a new size needs a reprint. "
                "Escalate to the owner to approve the reprint.",
                {"needs_owner": True},
            )
        stock = db.row(
            conn,
            "SELECT quantity FROM stock WHERE product_id=? AND size=?",
            (o["product_id"], s),
        )
        if not stock or stock["quantity"] <= 0:
            return Result(False, f"Size {s} is out of stock for {o['product_name']}.")
        exchange_id = db.next_id(conn, "exchanges", "exchange_id", "EXC")
        conn.execute(
            "INSERT INTO exchanges VALUES (?,?,?,?,?,?)",
            (exchange_id, o["order_id"], o["size"], s, "pickup_scheduled", db.now().isoformat()),
        )
        conn.execute(
            "UPDATE stock SET quantity=quantity-1 WHERE product_id=? AND size=?",
            (o["product_id"], s),
        )
    return Result(
        True,
        f"Exchange {exchange_id} created: {o['product_name']} size {o['size']} to {s}. "
        "We'll pick up the old piece and ship the new size within 3-5 days.",
        {"exchange_id": exchange_id},
    )


# ---------------------------------------------------------------- refunds


def request_refund(order_id: str, reason: str) -> Result:
    """Auto-approve small, eligible refunds. Anything else goes to the owner."""
    defective = any(
        k in reason.lower() for k in ["defect", "damag", "torn", "print error", "wrong"]
    )
    with db.connection() as conn:
        o = _get_order(conn, order_id)
        if not o:
            return Result(False, f"No order found with ID {_norm_order_id(order_id)}.")
        existing = db.row(conn, "SELECT * FROM refunds WHERE order_id=?", (o["order_id"],))
        if existing:
            return Result(
                False,
                f"Refund {existing['refund_id']} already exists for this order "
                f"(status: {existing['status']}).",
            )
        eligible, why = True, ""
        if o["status"] in {"in_production", "shipped"}:
            eligible, why = False, f"order is '{o['status']}'"
        elif o["status"] == "delivered":
            days = _days_since(o["delivered_at"]) or 0
            if days > config.RETURN_WINDOW_DAYS:
                eligible, why = False, f"delivered {days} days ago"
            elif o["personalised"] and not defective:
                eligible, why = False, "personalised items are refundable only if defective"
        amount = o["amount_inr"]
        refund_id = db.next_id(conn, "refunds", "refund_id", "RFD")
        if o["status"] == "cancelled" or (
            eligible and amount <= config.REFUND_AUTO_APPROVE_LIMIT_INR
        ):
            status = "approved"
        else:
            status = "pending_owner_approval"
        conn.execute(
            "INSERT INTO refunds VALUES (?,?,?,?,?,?)",
            (refund_id, o["order_id"], amount, reason, status, db.now().isoformat()),
        )
    if status == "approved":
        return Result(
            True,
            f"Refund {refund_id} of {rs(amount)} approved. It reaches the original payment "
            "method in 5-7 working days.",
            {"refund_id": refund_id, "status": status},
        )
    reason_text = why or f"amount {rs(amount)} is above the auto-approve limit"
    ticket = create_ticket(
        category="refund_approval",
        priority="high",
        summary=f"Refund {refund_id} for {o['order_id']} ({rs(amount)}) needs approval: "
        f"{reason_text}. Customer reason: {reason}",
        order_id=o["order_id"],
        customer_contact=o["phone"],
    )
    return Result(
        True,
        f"Refund request {refund_id} logged and sent to the Signe team for approval "
        f"({reason_text}). Ticket {ticket.data['ticket_id']}. We'll reply within 24 hours.",
        {"refund_id": refund_id, "status": status, "ticket_id": ticket.data["ticket_id"]},
    )


# ---------------------------------------------------------------- bulk orders


def bulk_quote(product: str, quantity: int, customisation: str = "") -> Result:
    with db.connection() as conn:
        p = find_product(conn, product)
    if not p:
        return Result(False, f"No product matching '{product}'.")
    if quantity < config.BULK_MIN_QUANTITY:
        return Result(
            False,
            f"Bulk pricing starts at {config.BULK_MIN_QUANTITY} pieces. For {quantity} pieces, "
            f"the regular price is {rs(p['price_inr'])} each.",
        )
    unit = p["price_inr"]
    for min_qty, price in json.loads(p["bulk_tiers"]):
        if quantity >= min_qty:
            unit = price
    total = unit * quantity
    ticket = create_ticket(
        category="bulk_enquiry",
        priority="normal",
        summary=f"Bulk quote: {quantity} x {p['name']} at {rs(unit)} = {rs(total)}. "
        f"Customisation: {customisation or 'not specified'}",
    )
    return Result(
        True,
        f"Quote: {quantity} x {p['name']} at {rs(unit)} each = {rs(total)} "
        f"(standard {rs(p['price_inr'])}). Production takes about {p['lead_time_days']} days "
        f"after design approval. The team will confirm the design and payment "
        f"(ticket {ticket.data['ticket_id']}).",
        {"unit_price": unit, "total": total, "ticket_id": ticket.data["ticket_id"]},
    )


# ---------------------------------------------------------------- tickets (human handoff)


def create_ticket(
    category: str,
    priority: str,
    summary: str,
    order_id: str | None = None,
    customer_contact: str | None = None,
) -> Result:
    priority = priority if priority in {"low", "normal", "high", "urgent"} else "normal"
    with db.connection() as conn:
        ticket_id = db.next_id(conn, "tickets", "ticket_id", "TKT")
        conn.execute(
            "INSERT INTO tickets (ticket_id, category, priority, summary, order_id,"
            " customer_contact, status, created_at) VALUES (?,?,?,?,?,?,?,?)",
            (
                ticket_id,
                category,
                priority,
                summary,
                order_id,
                customer_contact,
                "open",
                db.now().isoformat(),
            ),
        )
    external = zoho_desk.create_ticket(ticket_id, category, priority, summary, customer_contact)
    if external:
        with db.connection() as conn:
            conn.execute(
                "UPDATE tickets SET external_ref=? WHERE ticket_id=?", (external, ticket_id)
            )
    if config.OWNER_WHATSAPP_NUMBER and priority in {"high", "urgent"}:
        whatsapp.send_text(config.OWNER_WHATSAPP_NUMBER, f"[Signe {ticket_id}] {summary}")
    return Result(True, f"Ticket {ticket_id} created.", {"ticket_id": ticket_id})


# ---------------------------------------------------------------- metrics


def metrics_summary() -> dict[str, Any]:
    with db.connection() as conn:
        turns = db.rows(conn, "SELECT * FROM turns")
        tickets = db.rows(conn, "SELECT category, COUNT(*) AS n FROM tickets GROUP BY category")
        refunds = db.rows(conn, "SELECT status, COUNT(*) AS n FROM refunds GROUP BY status")
    total = len(turns)
    escalated = sum(t["escalated"] for t in turns)
    blocked = sum(t["blocked"] for t in turns)
    latencies = sorted(t["latency_ms"] for t in turns if t["latency_ms"] is not None)
    by_agent: dict[str, int] = {}
    for t in turns:
        by_agent[t["final_agent"] or "unknown"] = by_agent.get(t["final_agent"] or "unknown", 0) + 1
    answered = total - blocked
    return {
        "turns": total,
        "auto_resolved_turns": answered - escalated,
        "auto_resolution_rate": round((answered - escalated) / answered, 3) if answered else None,
        "escalated_turns": escalated,
        "blocked_by_guardrails": blocked,
        "median_latency_ms": latencies[len(latencies) // 2] if latencies else None,
        "turns_by_final_agent": by_agent,
        "tickets_by_category": {t["category"]: t["n"] for t in tickets},
        "refunds_by_status": {r["status"]: r["n"] for r in refunds},
    }
