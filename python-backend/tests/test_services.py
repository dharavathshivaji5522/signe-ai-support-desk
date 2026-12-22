"""Business-rule tests. These run offline: no model calls."""

from signe import config, knowledge, services


def test_verification_requires_matching_phone_digits():
    assert services.verify_customer("SGN-1001", "0001").ok
    assert services.verify_customer("1001", "0001").ok  # bare number is normalised
    assert not services.verify_customer("SGN-1001", "9999").ok
    assert not services.verify_customer("SGN-9999", "0001").ok


def test_order_status_includes_tracking_for_shipped_orders():
    res = services.order_status("SGN-1001")
    assert "Delhivery" in res.message and "DL0000001001" in res.message


def test_exchange_rules():
    assert services.create_exchange("SGN-1002", "XL").ok  # delivered, in window, in stock
    assert not services.create_exchange("SGN-1002", "M").ok  # out of stock
    personalised = services.create_exchange("SGN-1005", "L")
    assert not personalised.ok and personalised.data == {"needs_owner": True}
    assert not services.create_exchange("SGN-1006", "L").ok  # outside window
    assert not services.create_exchange("SGN-1001", "L").ok  # not delivered yet
    assert services.create_exchange("SGN-1007", "L").ok  # size change before printing


def test_small_eligible_refund_is_auto_approved():
    res = services.request_refund("SGN-1004", "did not like the colour")
    assert res.data["status"] == "approved"


def test_refund_above_limit_goes_to_owner_with_ticket():
    res = services.request_refund("SGN-1005", "print error on sleeve")
    assert res.data["status"] == "pending_owner_approval"
    assert res.data["ticket_id"].startswith("TKT-")
    assert 1499 > config.REFUND_AUTO_APPROVE_LIMIT_INR


def test_refund_outside_window_goes_to_owner():
    assert services.request_refund("SGN-1006", "changed mind").data["status"] == (
        "pending_owner_approval"
    )


def test_duplicate_refund_is_refused():
    services.request_refund("SGN-1004", "changed mind")
    assert not services.request_refund("SGN-1004", "changed mind").ok


def test_cancel_before_printing_refunds_in_full():
    res = services.cancel_order("SGN-1007")
    assert res.ok and "approved" in res.message
    assert not services.cancel_order("SGN-1003").ok  # already in production


def test_bulk_quote_uses_tier_pricing():
    res = services.bulk_quote("fest t-shirt", 60)
    assert res.data["unit_price"] == 419 and res.data["total"] == 25140
    assert not services.bulk_quote("hoodie", 5).ok


def test_size_recommendation_and_stock():
    assert services.recommend_size(39).data["size"] == "M"
    assert services.recommend_size(39, "oversized").data["size"] == "L"
    assert not services.check_stock("oversized tee", "M").ok
    assert services.check_stock("TEE-FEST", "large").ok


def test_rupee_formatting():
    assert services.rs(499) == "Rs 499"
    assert services.rs(125000) == "Rs 1,25,000"


def test_policy_search_finds_relevant_section():
    assert knowledge.search("how long does delivery take")[0][0] == "Shipping and delivery times"
    assert knowledge.search("can I get my money back")[0][0] == "Returns and refunds"


def test_metrics_count_tickets():
    services.bulk_quote("fest t-shirt", 25)
    assert services.metrics_summary()["tickets_by_category"] == {"bulk_enquiry": 1}


def test_order_tools_refuse_until_verified():
    from types import SimpleNamespace

    from signe.context import create_initial_context
    from signe.tools import _require_verified

    state = create_initial_context()
    ctx = SimpleNamespace(context=SimpleNamespace(state=state))
    assert _require_verified(ctx, "SGN-1001")  # returns an error message
    state.verified, state.order_id = True, "SGN-1001"
    assert _require_verified(ctx, "sgn1001") is None
    assert _require_verified(ctx, "SGN-1002")  # verified for a different order


def test_policy_search_handles_delivery_time_questions():
    for q in ["how long does a personalised hoodie take", "when will my order arrive"]:
        assert knowledge.search(q)[0][0] == "Shipping and delivery times"
