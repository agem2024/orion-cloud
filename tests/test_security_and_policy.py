import os
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

import main  # noqa: E402
import sofia_v9_app  # noqa: E402
from data_layer import local_store  # noqa: E402
from orchestrator import langgraph_fsm  # noqa: E402
from tools import write_tools  # noqa: E402


@pytest.fixture(autouse=True)
def _reset_rate_limits():
    main._RATE_LIMIT_BUCKETS.clear()
    yield
    main._RATE_LIMIT_BUCKETS.clear()


def test_health_version():
    client = TestClient(main.app)
    resp = client.get("/health/version")
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "ok"
    assert "local_store" in body


def test_admin_endpoints_auth_and_rate_limit(monkeypatch):
    monkeypatch.setenv("ADMIN_API_KEY", "unit-test-secret-key")
    client = TestClient(main.app)

    for path in ("/api/appointments", "/api/messages", "/api/call-events", "/voice/recordings/latest"):
        unauth = client.get(path)
        assert unauth.status_code == 403, f"Expected 403 on {path}"

    for path in ("/api/appointments", "/api/messages", "/api/call-events"):
        ok = client.get(path, headers={"X-API-Key": "unit-test-secret-key"})
        assert ok.status_code == 200, f"Expected 200 on {path} with valid key"

    # Trigger rate limit on /api/messages (limit 30/60s)
    last_status = None
    for _ in range(35):
        last_status = client.get("/api/messages", headers={"X-API-Key": "unit-test-secret-key"}).status_code
        if last_status == 429:
            break
    assert last_status == 429


def test_dispatch_telegram_origin_auth_and_rate_limit(monkeypatch):
    monkeypatch.setenv("ADMIN_API_KEY", "unit-test-secret-key")
    monkeypatch.delenv("DISPATCH_API_KEY", raising=False)
    client = TestClient(main.app)

    # Unauthorized request without key or allowed Origin/Referer -> 403
    unauth = client.post("/dispatchTelegramNotification", json={"text": "ping"})
    assert unauth.status_code == 403

    # Allowed website Origin without X-API-Key passes auth (returns 400 on empty text, avoiding external TG call)
    web_req = client.post(
        "/dispatchTelegramNotification",
        headers={"Origin": "https://www.morales-plumbing.com"},
        json={"text": ""},
    )
    assert web_req.status_code == 400

    # Rate limit on /dispatchTelegramNotification (limit 10/60s)
    statuses = []
    for _ in range(12):
        r = client.post(
            "/dispatchTelegramNotification",
            headers={"Origin": "https://www.morales-plumbing.com"},
            json={"text": ""},
        )
        statuses.append(r.status_code)
    assert 429 in statuses


def test_twilio_incoming_call_unbroken():
    from urllib.parse import unquote
    client = TestClient(main.app)
    resp = client.post("/incoming-call", data={"CallSid": "CA123", "From": "+14085550100"})
    assert resp.status_code == 200
    assert "Morales Plumbing" in unquote(resp.text)


def test_write_tools_idempotency_and_sqlite(tmp_path, monkeypatch):
    test_db = tmp_path / "test_sofia.db"
    monkeypatch.setattr(local_store, "DB_PATH", str(test_db))
    local_store.init_db()
    write_tools._PROCESSED_IDEMPOTENCY_KEYS.clear()

    first = write_tools.book_appointment(
        customer_id="cust-1",
        datetime_slot="2026-12-04 10:00",
        idempotency_key="idem-key-001",
        customer_name="Test Client",
        customer_address="100 Main St, San Jose, CA",
        issue="Water heater check",
    )
    assert first["status"] == "success"
    assert first["source"] == "local_sqlite"
    assert first["duplicate"] is False

    second = write_tools.book_appointment(
        customer_id="cust-1",
        datetime_slot="2026-12-04 10:00",
        idempotency_key="idem-key-001",
    )
    assert second["duplicate"] is True
    assert second["appointment_id"] == first["appointment_id"]


def test_langgraph_fsm_emergency_and_intake():
    emergency_state = {
        "call_id": "C1",
        "customer_phone": "+14085550101",
        "transcript": "I smell gas in the kitchen",
        "current_fsm_state": "triage",
        "collected_fields": {},
        "requires_human": False,
    }
    res = langgraph_fsm.triage_node(emergency_state)
    assert res["requires_human"] is True
    assert langgraph_fsm.routing_decision(res) == "transfer_to_human"

    normal_state = {
        "call_id": "C2",
        "customer_phone": "+14085550102",
        "transcript": "Slow kitchen drain",
        "current_fsm_state": "triage",
        "collected_fields": {},
        "requires_human": False,
    }
    res2 = langgraph_fsm.triage_node(normal_state)
    assert res2["requires_human"] is False
    assert langgraph_fsm.routing_decision(res2) == "collect_address"


def test_unified_visit_policy_in_prompts():
    for prompt_text in (main._SOFIA_SYSTEM_PROMPT, main.SYSTEM_PROMPT_SOFIA):
        assert "$68" in prompt_text
        assert "20 miles" in prompt_text
        assert "$0" in prompt_text
        assert "NO FIXED QUOTES" in prompt_text or "FORBIDDEN TO GIVE FIXED REPAIR PRICES" in prompt_text

    v9_src = (ROOT_DIR / "sofia_v9_app.py").read_text(encoding="utf-8")
    assert "$68" in v9_src
    assert "20 miles" in v9_src
    assert "NO FIXED QUOTES OVER THE PHONE" in v9_src


def test_telegram_webhook_secret_and_path_token(monkeypatch):
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "999999:AAtesttoken")
    monkeypatch.setenv("TELEGRAM_WEBHOOK_SECRET", "super-secret-tg-header")
    client = TestClient(main.app)

    # Wrong path token -> 403
    r_bad_path = client.post("/webhook/wrong-token", json={"update_id": 1})
    assert r_bad_path.status_code == 403

    # Missing secret header -> 403
    r_no_hdr = client.post("/telegram/webhook", json={"update_id": 2})
    assert r_no_hdr.status_code == 403

    # Wrong secret header -> 403
    r_bad_hdr = client.post(
        "/telegram/webhook",
        headers={"X-Telegram-Bot-Api-Secret-Token": "wrong-secret"},
        json={"update_id": 3},
    )
    assert r_bad_hdr.status_code == 403

    # Valid secret header -> 200
    r_ok = client.post(
        "/telegram/webhook",
        headers={"X-Telegram-Bot-Api-Secret-Token": "super-secret-tg-header"},
        json={"update_id": 4},
    )
    assert r_ok.status_code == 200
    assert r_ok.json().get("ok") is True
