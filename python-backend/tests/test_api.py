from agents import HandoffOutputItem
from fastapi.testclient import TestClient

from main import app
from server import SigneServer
from signe.agents import exchange_agent, order_tracking_agent, refunds_agent, triage_agent


def test_health():
    with TestClient(app) as client:
        assert client.get("/health").json() == {"status": "healthy"}


def test_bootstrap_lists_signe_agents():
    with TestClient(app) as client:
        snapshot = client.get("/chatkit/bootstrap").json()
        assert snapshot["current_agent"] == "Triage Agent"
        names = {a["name"] for a in snapshot["agents"]}
        assert {"Order Tracking Agent", "Bulk and Campus Orders Agent"} <= names
        state = client.get("/chatkit/state", params={"thread_id": snapshot["thread_id"]})
        assert state.json() == snapshot


def test_admin_endpoints_require_token():
    with TestClient(app) as client:
        assert client.get("/admin/metrics").status_code == 401
        ok = client.get("/admin/metrics", headers={"X-Admin-Token": "test-admin"})
        assert ok.status_code == 200 and "auto_resolution_rate" in ok.json()


def test_whatsapp_webhook_verification():
    with TestClient(app) as client:
        good = client.get(
            "/whatsapp/webhook",
            params={
                "hub.mode": "subscribe",
                "hub.verify_token": "test-verify",
                "hub.challenge": "42",
            },
        )
        assert good.text == "42"
        bad = client.get(
            "/whatsapp/webhook",
            params={"hub.mode": "subscribe", "hub.verify_token": "wrong", "hub.challenge": "42"},
        )
        assert bad.status_code == 403


def test_handoff_records_one_event_and_switches_agent():
    server = SigneServer()
    for source, target in [
        (triage_agent, order_tracking_agent),
        (triage_agent, exchange_agent),
        (exchange_agent, refunds_agent),
    ]:
        item = HandoffOutputItem(
            agent=source,
            source_agent=source,
            target_agent=target,
            raw_item={"type": "function_call_output", "call_id": "t", "output": target.name},
        )
        events, active = server._record_events([item], source.name, "test")
        assert active == target.name
        assert [e.type for e in events] == ["handoff"]
