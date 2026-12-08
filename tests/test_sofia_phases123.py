import sys
from datetime import datetime
from pathlib import Path
from unittest.mock import MagicMock, patch
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

import main  # noqa: E402
from data_layer import local_store  # noqa: E402
from services.schedule_parser import parse_scheduled_window  # noqa: E402


@pytest.fixture(autouse=True)
def _isolated_env(tmp_path, monkeypatch):
    test_db = tmp_path / "test_phases123.db"
    monkeypatch.setattr(local_store, "DB_PATH", str(test_db))
    local_store.init_db()
    main._RATE_LIMIT_BUCKETS.clear()
    main.text_sessions.clear()
    main.voice_call_languages.clear()
    monkeypatch.setenv("ADMIN_API_KEY", "phase123-admin-secret")
    monkeypatch.setenv("MEDIA_SIGNING_SECRET", "phase123-media-secret")
    monkeypatch.setenv("ENFORCE_TWILIO_SIGNATURE", "false")
    monkeypatch.delenv("TWILIO_ACCOUNT_SID", raising=False)
    monkeypatch.delenv("TWILIO_AUTH_TOKEN", raising=False)
    monkeypatch.delenv("SUPABASE_URL", raising=False)
    monkeypatch.delenv("SUPABASE_KEY", raising=False)
    yield
    main._RATE_LIMIT_BUCKETS.clear()
    main.text_sessions.clear()
    main.voice_call_languages.clear()


def test_recording_status_saves_sqlite_and_signed_urls(monkeypatch):
    sent_payloads = []

    class _FakeAsyncClient:
        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return False

        async def post(self, url, json=None, **kwargs):
            sent_payloads.append((url, json))
            resp = MagicMock()
            resp.status_code = 200
            return resp

    monkeypatch.setattr(main.httpx, "AsyncClient", _FakeAsyncClient)
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "123456:fake-tg-token")
    monkeypatch.setenv("TELEGRAM_OWNER_ID", "5989183300")

    client = TestClient(main.app)
    rec_sid = "RE" + ("a1" * 16)
    resp = client.post(
        "/voice/recording-status",
        data={
            "RecordingSid": rec_sid,
            "CallSid": "CA999000111",
            "RecordingDuration": "42",
            "RecordingChannels": "2",
            "RecordingStatus": "completed",
        },
    )
    assert resp.status_code == 200
    assert resp.json()["recording_sid"] == rec_sid

    recs = local_store.get_recent_recordings(limit=5)
    assert len(recs) == 1
    assert recs[0]["recording_sid"] == rec_sid
    assert recs[0]["duration"] == "42"

    assert len(sent_payloads) == 1
    tg_text = sent_payloads[0][1]["text"]
    assert "sig=" in tg_text
    assert "exp=" in tg_text

    # Signed token validation for recording stream and latest panel
    sig, exp = main._sign_resource_token(f"recording:{rec_sid}", ttl_seconds=3600)
    assert main._verify_resource_token(f"recording:{rec_sid}", sig, str(exp)) is True
    assert main._verify_resource_token(f"recording:{rec_sid}", "bad-sig", str(exp)) is False
    assert main._verify_resource_token(f"recording:{rec_sid}", sig, "1") is False

    # Bad signature returns 403
    bad_stream = client.get(f"/voice/recording/{rec_sid}.mp3?sig=bad&exp={exp}")
    assert bad_stream.status_code == 403

    # Latest panel allows valid signed link and emits signed audio URLs
    p_sig, p_exp = main._sign_resource_token("recordings:latest", ttl_seconds=3600)
    panel = client.get(f"/voice/recordings/latest?sig={p_sig}&exp={p_exp}")
    assert panel.status_code == 200
    assert rec_sid in panel.text
    assert "sig=" in panel.text


def test_schedule_parser_windows_and_dates():
    pt = ZoneInfo("America/Los_Angeles")
    ref = datetime(2026, 12, 3, 9, 0, tzinfo=pt)  # Thursday 9:00 AM PT

    # Emergency / ASAP -> +15 min, 2h duration
    s1, e1 = parse_scheduled_window("ASAP", is_emergency=True, now_pt=ref)
    assert s1 == datetime(2026, 12, 3, 9, 15, tzinfo=pt)
    assert (e1 - s1).total_seconds() == 7200

    # Tomorrow 2-4 PM -> Dec 4, 14:00-16:00 PT
    s2, e2 = parse_scheduled_window("tomorrow 2-4 PM", is_emergency=False, now_pt=ref)
    assert s2 == datetime(2026, 12, 4, 14, 0, tzinfo=pt)
    assert e2 == datetime(2026, 12, 4, 16, 0, tzinfo=pt)

    # Spanish manana 10-12 PM -> Dec 4, 10:00-12:00 PT
    s3, _ = parse_scheduled_window("manana 10-12 PM", is_emergency=False, now_pt=ref)
    assert s3 == datetime(2026, 12, 4, 10, 0, tzinfo=pt)

    # Explicit ISO datetime
    s4, _ = parse_scheduled_window("2026-12-10T16:30", is_emergency=False, now_pt=ref)
    assert s4 == datetime(2026, 12, 10, 16, 30, tzinfo=pt)

    # Past same-day window rolls to next day
    s5, _ = parse_scheduled_window("8-10 AM", is_emergency=False, now_pt=ref)
    assert s5 == datetime(2026, 12, 4, 8, 0, tzinfo=pt)


def test_telegram_webhook_owner_commands_no_nameerror(monkeypatch):
    sent = []

    async def _fake_send(chat_id, text):
        sent.append((chat_id, text))
        return True

    monkeypatch.setattr(main, "send_telegram_message", _fake_send)
    monkeypatch.setenv("TELEGRAM_OWNER_ID", "5989183300")

    client = TestClient(main.app)
    for cmd in ("/status", "/stats", "/reporte"):
        r = client.post(
            "/telegram/webhook",
            json={"message": {"chat": {"id": 5989183300}, "from": {"id": 5989183300, "language_code": "es"}, "text": cmd}},
        )
        assert r.status_code == 200
        assert r.json() == {"ok": True}

    assert len(sent) == 3
    assert "MORALES PLUMBING" in sent[0][1]
    assert "METRICAS 7 DIAS" in sent[1][1]
    assert "REPORTE DIARIO" in sent[2][1]


def test_transfer_resilience_and_missed_alert(monkeypatch):
    alerts = []
    monkeypatch.setattr(main, "_send_urgent_owner_alert", lambda title, details: alerts.append((title, details)))

    client = TestClient(main.app)
    # 1. Request human transfer with plumbing context
    r1 = client.post(
        "/voice/process-turn",
        data={"CallSid": "CA_TR_01", "From": "+14085550155", "SpeechResult": "I have a water leak, transfer me to a human dispatcher"},
    )
    assert r1.status_code == 200
    assert "<Dial" in r1.text
    assert 'timeout="20"' in r1.text
    assert "/voice/transfer-status" in r1.text

    # 2. Missed transfer -> Sofia recovers call with Gather + sends urgent alert
    r2 = client.post(
        "/voice/transfer-status?lang=es&from_num=%2B14085550155",
        data={"CallSid": "CA_TR_01", "DialCallStatus": "no-answer", "From": "+14085550155"},
    )
    assert r2.status_code == 200
    assert "<Gather" in r2.text
    assert len(alerts) == 1
    assert "TRANSFERENCIA NO CONTESTADA" in alerts[0][0]

    # 3. Completed transfer -> clean hangup
    r3 = client.post(
        "/voice/transfer-status?lang=en",
        data={"CallSid": "CA_TR_02", "DialCallStatus": "completed"},
    )
    assert r3.status_code == 200
    assert "<Hangup" in r3.text


def test_p0_emergency_and_call_status_partial_lead(monkeypatch):
    alerts = []
    emails = []
    monkeypatch.setattr(main, "_send_urgent_owner_alert", lambda title, details: alerts.append((title, details)))
    monkeypatch.setattr(main, "_send_partial_lead_email", lambda *args: emails.append(args))
    monkeypatch.setattr(main, "call_llm_hybrid", lambda *args, **kwargs: "Please shut off your main valve immediately and confirm your address.")

    client = TestClient(main.app)
    r1 = client.post(
        "/voice/process-turn",
        data={"CallSid": "CA_EMERG_01", "From": "+14085550177", "SpeechResult": "I smell gas in my kitchen"},
    )
    assert r1.status_code == 200
    assert any("EMERGENCIA P0" in a[0] for a in alerts)

    # Simulate abrupt hangup reported by Twilio StatusCallback
    r2 = client.post(
        "/voice/call-status",
        data={"CallSid": "CA_EMERG_01", "From": "+14085550177", "CallStatus": "completed", "CallDuration": "28"},
    )
    assert r2.status_code == 200
    events = [ev["event_type"] for ev in local_store.get_recent_call_events(limit=10)]
    assert "emergency_p0" in events
    assert "call_completed" in events
    assert "partial_lead_hangup" in events
    assert any("LEAD PARCIAL CUELGUE" in a[0] for a in alerts)


def test_clean_booking_close_no_gather(monkeypatch):
    monkeypatch.setattr(
        main,
        "sofia_text_chat",
        lambda *args, **kwargs: "[ORDEN] *MORALES PLUMBING*\n*Codigo:* `MP-4321`\nVentana Horaria Asignada: 2-4 PM",
    )
    client = TestClient(main.app)
    resp = client.post(
        "/voice/process-turn",
        data={"CallSid": "CA_BOOK_01", "From": "+14085550188", "SpeechResult": "Yes confirm my appointment for 2 to 4 PM"},
    )
    assert resp.status_code == 200
    assert "<Play>" in resp.text
    assert "<Hangup" in resp.text
    assert "<Gather" not in resp.text


def test_twilio_signature_enforcement(monkeypatch):
    monkeypatch.setenv("ENFORCE_TWILIO_SIGNATURE", "true")
    monkeypatch.setenv("TWILIO_AUTH_TOKEN", "test-twilio-auth-token")
    client = TestClient(main.app)

    bad = client.post("/incoming-call", data={"CallSid": "CA_SIG_1", "From": "+14085550100"})
    assert bad.status_code == 403

    from twilio.request_validator import RequestValidator
    validator = RequestValidator("test-twilio-auth-token")
    params = {"CallSid": "CA_SIG_1", "From": "+14085550100"}
    sig = validator.compute_signature("http://testserver/incoming-call", params)
    good = client.post(
        "/incoming-call",
        data=params,
        headers={"X-Twilio-Signature": sig},
    )
    assert good.status_code == 200


def test_reports_dashboard_and_isolated_web_chat(monkeypatch):
    monkeypatch.setattr(main, "call_llm_hybrid", lambda *args, **kwargs: "How can we assist you at Morales Plumbing?")
    client = TestClient(main.app)

    # Ping short-circuit does not pollute conversation_messages
    ping = client.post("/api/chat", json={"message": "__ping__", "lang": "en"})
    assert ping.status_code == 200
    assert ping.json()["response"] == "ok"
    assert len(local_store.get_recent_messages(limit=10)) == 0

    # Isolated web sessions
    r1 = client.post("/api/chat", json={"message": "Tengo una fuga en San Jose", "lang": "es", "session_id": "visitor_a"})
    assert r1.status_code == 200
    assert r1.json()["session_id"] == "web_visitor_a"
    msgs = local_store.get_recent_messages(session_id="web_visitor_a", limit=10)
    assert len(msgs) == 2

    # Summary endpoint
    rep = client.get("/api/reports/summary?period=weekly", headers={"X-API-Key": "phase123-admin-secret"})
    assert rep.status_code == 200
    body = rep.json()
    assert body["period"] == "weekly"
    assert body["metrics"]["messages_total"] >= 1

    # Executive dashboard (requires auth)
    unauth_dash = client.get("/admin/dashboard")
    assert unauth_dash.status_code == 403

    dash = client.get("/admin/dashboard", headers={"X-API-Key": "phase123-admin-secret"})
    assert dash.status_code == 200
    assert "MORALES PLUMBING - CENTRO EJECUTIVO SOFIA LIN" in dash.text
    assert "Lic. C-36 #1156542" in dash.text


def test_workflows_yaml_updated():
    keep_awake = (ROOT_DIR / ".github" / "workflows" / "keep-awake.yml").read_text(encoding="utf-8")
    assert "/health/version" in keep_awake
    assert "orion-cloud-1.onrender.com/voice\n" not in keep_awake

    reports_wf = ROOT_DIR / ".github" / "workflows" / "sofia-reports.yml"
    assert reports_wf.exists()
    assert "/api/reports/dispatch" in reports_wf.read_text(encoding="utf-8")


def test_manager_owner_transfer_and_no_false_partial_lead(monkeypatch):
    monkeypatch.setattr(main, "call_llm_hybrid", lambda *args, **kwargs: "Con mucho gusto le informo sobre nuestra evaluacion inicial sin costo.")
    client = TestClient(main.app)

    # Turn 1: inquiry creates text_sessions["phone_CA_MGR_01"]
    r1 = client.post(
        "/voice/process-turn",
        data={"CallSid": "CA_MGR_01", "From": "+14085550199", "SpeechResult": "Hola, quiero saber sobre una consulta"},
    )
    assert r1.status_code == 200
    assert "phone_CA_MGR_01" in main.text_sessions

    # Turn 2: asks for manager general / encargado / dueno / Alex Espinosa after stating plumbing issue -> triggers <Dial>
    for phrase in (
        "Pasame con el manager general por favor",
        "Quiero hablar con el encargado",
        "Comuniqueme con el dueno Alex Espinosa",
    ):
        call_id = f"CA_MGR_{abs(hash(phrase)) % 10000}"
        main.text_sessions[f"phone_{call_id}"] = [{"role": "user", "content": "Tengo una fuga de agua en mi casa"}]
        r2 = client.post(
            "/voice/process-turn",
            data={"CallSid": call_id, "From": "+14085550199", "SpeechResult": phrase},
        )
        assert r2.status_code == 200
        assert "<Dial" in r2.text
        assert "/voice/transfer-status" in r2.text

    # Completed transfer clears session so call-status does not log partial_lead_hangup
    r3 = client.post(
        "/voice/transfer-status?lang=es",
        data={"CallSid": "CA_MGR_01", "DialCallStatus": "completed", "From": "+14085550199"},
    )
    assert r3.status_code == 200
    assert "phone_CA_MGR_01" not in main.text_sessions

    r4 = client.post(
        "/voice/call-status",
        data={"CallSid": "CA_MGR_01", "From": "+14085550199", "CallStatus": "completed", "CallDuration": "40"},
    )
    assert r4.status_code == 200
    events = [ev["event_type"] for ev in local_store.get_recent_call_events(limit=10)]
    assert "transfer_completed" in events
    assert "partial_lead_hangup" not in events


def test_anti_bypass_transfer_screening_and_expanded_spam(monkeypatch):
    main._TRANSFER_SCREEN_ATTEMPTS.clear()
    client = TestClient(main.app)

    # 1. Unqualified "transfer to human / owner / representative" must NOT <Dial>
    for idx, phrase in enumerate((
        "Transfiere al dueno",
        "Transfer me to a human",
        "Representative",
        "Speak to Alex",
    )):
        sid = f"CA_BYPASS_{idx}"
        r = client.post(
            "/voice/process-turn",
            data={"CallSid": sid, "From": "+14085550111", "SpeechResult": phrase},
        )
        assert r.status_code == 200
        assert "<Dial" not in r.text
        assert "<Gather" in r.text

    # 2. 3rd repeated unqualified transfer attempt -> polite rejection + <Hangup>
    for attempt in range(2):
        r_rep = client.post(
            "/voice/process-turn",
            data={"CallSid": "CA_BYPASS_0", "From": "+14085550111", "SpeechResult": "Solo pasame con un humano"},
        )
        assert r_rep.status_code == 200
        assert "<Dial" not in r_rep.text
        if attempt == 0:
            assert "<Gather" in r_rep.text
        else:
            assert "<Hangup" in r_rep.text

    # 3. Caller who gives plumbing context or P0 emergency DOES get transferred
    r_ok = client.post(
        "/voice/process-turn",
        data={"CallSid": "CA_QUAL_01", "From": "+14085550112", "SpeechResult": "I smell gas, talk to the owner"},
    )
    assert r_ok.status_code == 200
    assert "<Dial" in r_ok.text

    # 4. Expanded B2B/robocall spam phrases -> immediate <Hangup>
    for idx, spam_phrase in enumerate((
        "We are calling to verify your Google Business Profile listing",
        "Your vehicle extended warranty is expiring",
        "Press 1 to speak with an account manager about merchant services",
    )):
        r_spam = client.post(
            "/voice/process-turn",
            data={"CallSid": f"CA_SPAM_{idx}", "From": "+14085550113", "SpeechResult": spam_phrase},
        )
        assert r_spam.status_code == 200
        assert "<Dial" not in r_spam.text
        assert "<Hangup" in r_spam.text
