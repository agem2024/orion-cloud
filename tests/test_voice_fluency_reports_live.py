import json
import re
import sys
from pathlib import Path
from unittest.mock import MagicMock

import pytest
from fastapi.testclient import TestClient

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

import main  # noqa: E402
from data_layer import cloud_sync, local_store  # noqa: E402
from services import reporting  # noqa: E402


@pytest.fixture(autouse=True)
def _clean_state(tmp_path, monkeypatch):
    test_db = tmp_path / "test_voice_fluency.db"
    monkeypatch.setattr(local_store, "DB_PATH", str(test_db))
    local_store.init_db()
    main._RATE_LIMIT_BUCKETS.clear()
    main.text_sessions.clear()
    main.call_slot_state.clear()
    main.voice_call_languages.clear()
    main._TRANSFER_SCREEN_ATTEMPTS.clear()
    main._TTS_CACHE.clear()
    monkeypatch.setenv("ADMIN_API_KEY", "local-test-admin-key")
    monkeypatch.setenv("ENFORCE_TWILIO_SIGNATURE", "false")
    monkeypatch.delenv("SUPABASE_URL", raising=False)
    monkeypatch.delenv("SUPABASE_KEY", raising=False)
    monkeypatch.delenv("TWILIO_ACCOUNT_SID", raising=False)
    monkeypatch.delenv("TWILIO_AUTH_TOKEN", raising=False)
    yield
    main._RATE_LIMIT_BUCKETS.clear()
    main.text_sessions.clear()
    main.call_slot_state.clear()
    main.voice_call_languages.clear()
    main._TRANSFER_SCREEN_ATTEMPTS.clear()
    main._TTS_CACHE.clear()


def test_sanitize_text_for_speech_preserves_contractions_and_ranges():
    en_in = "I'd be happy to help! Don't worry, we'll send an on-site C-36 plumber between 8-10 AM (Plan Free: $0.00). What's your address?"
    en_out = main.sanitize_text_for_speech(en_in, "en")
    assert "I'd" in en_out
    assert "Don't" in en_out
    assert "we'll" in en_out
    assert "What's" in en_out
    assert "I d " not in en_out
    assert "Don t " not in en_out
    assert "8 to 10 AM" in en_out
    assert "on site" in en_out
    assert "on, site" not in en_out
    assert "zero dollars" in en_out

    en_extra = main.sanitize_text_for_speech(
        "Save 10% at 10:30 AM ($1,500 or $19.99/mo) in 2.5 hours via [Morales Plumbing](https://www.morales-plumbing.com).",
        "en",
    )
    assert "10 percent" in en_extra
    assert "10:30 AM" in en_extra
    assert "1500 dollars" in en_extra
    assert "19 dollars and 99 cents per month" in en_extra
    assert "2.5 hours" in en_extra
    assert "Morales Plumbing" in en_extra
    assert "https://" not in en_extra

    es_in = "Claro que si! Tenemos ventanas de 8-10 AM o 2-4 PM (Plan Free: $0.00). ¿Cual es su direccion?"
    es_out = main.sanitize_text_for_speech(es_in, "es")
    assert "8 a 10 AM" in es_out
    assert "2 a 4 PM" in es_out
    assert "cero dólares" in es_out
    assert "8, 10 AM" not in es_out


def test_detect_customer_language_everyday_spanish_and_english():
    assert main.detect_customer_language("Dos a cuatro de la tarde") == "es"
    assert main.detect_customer_language("Mañana entre diez y doce") == "es"
    assert main.detect_customer_language("Si, 1234 Blossom Hill Road") == "es"
    assert main.detect_customer_language("I live in Santa Clara") == "en"
    assert main.detect_customer_language("Two to four PM please") == "en"
    assert main.detect_customer_language("Mi inidoro está tapado") == "es"
    assert main.detect_customer_language("Can you put PO number 4455 on the invoice?") == "en"
    assert main.detect_customer_language("My name is Gabi and my sink is leaking") == "en"
    assert main.detect_customer_language("We have a clog at our Chinese restaurant in San Jose") == "en"
    assert main.detect_customer_language("No, I do not speak Spanish, English please") == "en"


def test_warranty_question_not_blocked_as_spam_while_extended_warranty_is(monkeypatch):
    monkeypatch.setattr(
        main,
        "call_llm_hybrid",
        lambda *args, **kwargs: json.dumps({
            "reply": "Yes, our licensed C-36 work includes workmanship warranty details on your written quote. What plumbing issue can we help with?",
            "lang": "en",
            "fields": {},
            "ready_to_book": False,
        }),
    )
    client = TestClient(main.app)

    real_customer = client.post(
        "/voice/process-turn",
        data={
            "CallSid": "CA_WARRANTY_REAL",
            "From": "+14085550120",
            "SpeechResult": "Do you offer a warranty on water heater installation?",
        },
    )
    assert real_customer.status_code == 200
    assert "<Gather" in real_customer.text
    assert "<Hangup" not in real_customer.text

    spam_caller = client.post(
        "/voice/process-turn",
        data={
            "CallSid": "CA_WARRANTY_SPAM",
            "From": "+14085550121",
            "SpeechResult": "Your vehicle extended warranty is expiring today",
        },
    )
    assert spam_caller.status_code == 200
    assert "<Hangup" in spam_caller.text
    assert "<Gather" not in spam_caller.text


def test_unified_single_call_voice_turn_tracks_slots_and_books_in_one_llm_call(monkeypatch):
    llm_calls = []

    def _fake_llm(user_prompt, system_prompt="", max_tokens=1200, json_mode=False):
        llm_calls.append({"json_mode": json_mode, "max_tokens": max_tokens, "prompt": user_prompt})
        if len(llm_calls) == 1:
            return json.dumps({
                "reply": "Entiendo perfectamente esa fuga en San Jose. ¿Cual es su nombre y que horario prefiere?",
                "lang": "es",
                "fields": {
                    "issue": "Fuga debajo del lavabo de cocina",
                    "address": "1234 Blossom Hill Rd, San Jose",
                    "property_type": "Casa Unifamiliar",
                },
                "ready_to_book": False,
            })
        assert "+14085550190" in user_prompt
        assert "1234 Blossom Hill Rd, San Jose" in user_prompt
        return json.dumps({
            "reply": "Perfecto Carlos, le agendamos mañana de 10 a 12.",
            "lang": "es",
            "fields": {
                "name": "Carlos Perez",
                "time_window": "tomorrow 10-12 PM",
            },
            "ready_to_book": True,
        })

    monkeypatch.setattr(main, "call_llm_hybrid", _fake_llm)
    saved_calls = []
    monkeypatch.setattr(
        main,
        "save_appointment",
        lambda **kwargs: (saved_calls.append(kwargs), "MP-8899")[1],
    )

    client = TestClient(main.app)
    r1 = client.post(
        "/voice/process-turn",
        data={
            "CallSid": "CA_UNIFIED_01",
            "From": "+14085550190",
            "SpeechResult": "Hola tengo una fuga debajo del lavabo en 1234 Blossom Hill Rd San Jose",
        },
    )
    assert r1.status_code == 200
    assert len(llm_calls) == 1
    assert "<Gather" in r1.text
    assert 'language="es-US"' in r1.text

    r2 = client.post(
        "/voice/process-turn",
        data={
            "CallSid": "CA_UNIFIED_01",
            "From": "+14085550190",
            "SpeechResult": "Soy Carlos Perez, mañana de diez a doce",
        },
    )
    assert r2.status_code == 200
    assert len(llm_calls) == 2
    assert len(saved_calls) == 1
    assert saved_calls[0]["name"] == "Carlos Perez"
    assert saved_calls[0]["phone"] == "+14085550190"
    assert saved_calls[0]["address"] == "1234 Blossom Hill Rd, San Jose"
    assert "<Play>" in r2.text
    assert "<Hangup" in r2.text
    assert "<Gather" not in r2.text


def test_reports_html_formatting_and_supabase_cloud_metrics_merge(monkeypatch):
    monkeypatch.setenv("SUPABASE_URL", "https://example.supabase.co")
    monkeypatch.setenv("SUPABASE_KEY", "fake-anon-key")

    def _fake_fetch(table, **kwargs):
        if table == "call_events":
            return [
                {"call_sid": "CA_1", "event_type": "incoming", "created_at": "2026-12-21T10:00:00+00:00"},
                {"call_sid": "CA_2", "event_type": "spam_blocked", "created_at": "2026-12-21T11:00:00+00:00"},
                {"call_sid": "CA_1", "event_type": "emergency_p0", "created_at": "2026-12-21T10:01:00+00:00"},
            ]
        if table == "conversation_messages":
            return [
                {"channel": "phone_call", "role": "user", "created_at": "2026-12-21T10:00:30+00:00"},
                {"channel": "telegram", "role": "user", "created_at": "2026-12-21T12:00:00+00:00"},
            ]
        if table == "appointments":
            return [{"id": 1, "created_at": "2026-12-21T10:05:00+00:00"}]
        if table == "call_recordings":
            return [{"id": 1, "created_at": "2026-12-21T10:06:00+00:00"}]
        return None

    monkeypatch.setattr(cloud_sync, "fetch_supabase_rows", _fake_fetch)

    metrics = local_store.get_period_metrics(days=1)
    assert metrics["metrics_source"] == "supabase+sqlite"
    assert metrics["total_calls"] == 2
    assert metrics["spam_blocked"] == 1
    assert metrics["emergencies_p0"] == 1
    assert metrics["appointments_count"] == 1
    assert metrics["conversion_rate_pct"] == 100.0
    assert metrics["messages_total"] == 2
    assert metrics["messages_by_channel"]["phone_call"] == 1

    rep = reporting.build_kpi_report(
        period="daily",
        metrics=metrics,
        dashboard_url="https://orion-cloud-1.onrender.com/admin/dashboard?sig=abc&exp=999",
        recordings_url="https://orion-cloud-1.onrender.com/voice/recordings/latest?sig=def&exp=999",
    )
    assert rep["telegram_parse_mode"] == "HTML"
    assert "<b>MORALES PLUMBING - REPORTE DIARIO" in rep["telegram_text"]
    assert "<a href=" in rep["telegram_text"]
    assert "*MORALES" not in rep["telegram_text"]
    assert "phone_call: 1" in rep["telegram_text"]


def test_telegram_voice_uses_active_gemini_35_model(monkeypatch):
    sent = []
    used_models = []

    class _FakeModels:
        def generate_content(self, model=None, contents=None, **kwargs):
            used_models.append(model)
            resp = MagicMock()
            resp.text = "Tengo una fuga en San Jose"
            return resp

    class _FakeGenaiClient:
        models = _FakeModels()

    async def _fake_send(chat_id, text, parse_mode="Markdown"):
        sent.append((chat_id, text))
        return True

    class _FakeHttpClient:
        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return False

        async def get(self, url, **kwargs):
            resp = MagicMock()
            resp.status_code = 200
            if "getFile" in url:
                resp.json.return_value = {"result": {"file_path": "voice/file_1.oga"}}
            else:
                resp.content = b"OggS-fake-voice"
            return resp

    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "123456:fake-test-token")
    monkeypatch.setenv("TELEGRAM_OWNER_ID", "100001")
    monkeypatch.setenv("GEMINI_API_KEY", "fake-gemini-key")
    monkeypatch.setattr(main.httpx, "AsyncClient", _FakeHttpClient)
    monkeypatch.setattr(main, "_get_gemini_client", lambda *args, **kwargs: _FakeGenaiClient())
    monkeypatch.setattr(main, "sofia_text_chat", lambda text, uid, lang: f"Entendido: {text}")
    monkeypatch.setattr(main, "send_telegram_message", _fake_send)

    client = TestClient(main.app)
    r = client.post(
        "/telegram/webhook",
        json={
            "message": {
                "chat": {"id": 100001},
                "from": {"id": 100001, "language_code": "es"},
                "voice": {"file_id": "AwACAgIA_fake"},
            }
        },
    )
    assert r.status_code == 200
    assert used_models == ["gemini-3-flash-preview"]
    assert len(sent) == 1
    assert "Tengo una fuga en San Jose" in sent[0][1]


def test_incoming_call_gather_optimization():
    client = TestClient(main.app)
    r_gather = client.post("/incoming-call", data={"CallSid": "CA_OPT_1", "From": "+14085550130"})
    assert r_gather.status_code == 200
    assert 'speechModel="phone_call"' in r_gather.text
    assert 'enhanced="true"' in r_gather.text
    assert 'speechTimeout="1"' in r_gather.text
    assert 'timeout="7"' in r_gather.text


def test_sofia_reports_workflow_hardening():
    wf = (ROOT_DIR / ".github" / "workflows" / "sofia-reports.yml").read_text(encoding="utf-8")
    assert "SOFIA_ADMIN_API_KEY" in wf
    assert "permissions: {}" in wf
    assert "type: choice" in wf
    assert "/health/version" in wf
    assert "--retry" in wf
    assert "/api/reports/dispatch" in wf


def test_p0_runs_before_spam_and_word_boundaries_prevent_false_positives(monkeypatch):
    alerts = []
    monkeypatch.setattr(main, "_send_urgent_owner_alert", lambda title, details="": alerts.append((title, details)))
    monkeypatch.setattr(
        main,
        "call_llm_hybrid",
        lambda *args, **kwargs: json.dumps({
            "reply": "We can help right away. What is your full address?",
            "lang": "en",
            "fields": {},
            "ready_to_book": False,
        }),
    )
    client = TestClient(main.app)

    safe_utterances = [
        ("CA_FP_1", "Hi my name is Angie, I smell gas in my kitchen"),
        ("CA_FP_2", "I live on Paseo de San Antonio and water is flooding my hallway"),
        ("CA_FP_3", "I need help changing my kitchen faucet"),
        ("CA_FP_4", "My home warranty covers my water heater, can you inspect it?"),
        ("CA_FP_5", "Hay una inundación en mi cocina, tengo una tubería rota"),
    ]
    for cid, text in safe_utterances:
        resp = client.post("/voice/process-turn", data={"CallSid": cid, "From": "+14085550170", "SpeechResult": text})
        assert resp.status_code == 200
        assert "<Hangup" not in resp.text, f"False-positive hangup on: {text}"
        assert "<Gather" in resp.text, f"Missing Gather on: {text}"

    alerts.clear()
    p0_xfer = client.post(
        "/voice/process-turn",
        data={
            "CallSid": "CA_P0_XFER",
            "From": "+14085550171",
            "SpeechResult": "I smell gas in the house, transfer me to the owner right now",
        },
    )
    assert p0_xfer.status_code == 200
    assert "<Dial" in p0_xfer.text
    assert "911" in p0_xfer.text or "evacuate" in p0_xfer.text.lower()
    assert len(alerts) >= 1
    events = local_store.get_recent_call_events(limit=20)
    assert any(e.get("call_sid") == "CA_P0_XFER" and e.get("event_type") == "emergency_p0" for e in events)


def test_empty_speech_turn1_retries_gather_instead_of_hanging_up():
    client = TestClient(main.app)
    resp = client.post(
        "/voice/process-turn?retry=0",
        data={"CallSid": "CA_EMPTY_1", "From": "+14085550172", "SpeechResult": ""},
    )
    assert resp.status_code == 200
    assert "<Gather" in resp.text
    assert "<Hangup" not in resp.text


def test_tts_path_traversal_stays_inside_cache_dir(monkeypatch):
    fake_mp3 = b"\xff\xfb\x90\x00" + (b"\x00" * 32)

    async def _fake_el(text, lang="en"):
        return fake_mp3

    monkeypatch.setattr(main, "get_elevenlabs_tts", _fake_el)
    client = TestClient(main.app)
    r_trav = client.get("/voice/tts?text=Hello+path+safety&lang=../../../../tmp/evil")
    assert r_trav.status_code == 200
    assert r_trav.headers["content-type"].startswith("audio/mpeg")
    cache_root = Path(main._TTS_DISK_CACHE_DIR).resolve()
    for f in cache_root.glob("*"):
        assert f.resolve().is_relative_to(cache_root)


def test_gemini_client_enforces_minimum_10s_deadline(monkeypatch):
    captured = {}

    class _FakeClient:
        def __init__(self, api_key=None, http_options=None):
            captured["timeout"] = getattr(http_options, "timeout", None)
            retry_opts = getattr(http_options, "retry_options", None)
            captured["attempts"] = getattr(retry_opts, "attempts", None)

    import google.genai as _genai
    main._GEMINI_CLIENT_CACHE.clear()
    monkeypatch.setattr(_genai, "Client", _FakeClient)
    main._get_gemini_client("fake-key-for-unit-test", timeout_ms=3000)
    assert captured["timeout"] >= 10000
    assert captured["attempts"] == 1
    main._GEMINI_CLIENT_CACHE.clear()


def test_reports_dispatch_accepts_derived_hmac_when_admin_key_unset(monkeypatch):
    monkeypatch.delenv("ADMIN_API_KEY", raising=False)
    monkeypatch.setenv("TWILIO_AUTH_TOKEN", "unit-test-signing-seed-only")
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "123456:fake-test-token")
    monkeypatch.setattr(main, "_send_email_universal", lambda *args, **kwargs: True)

    async def _fake_tg(chat_id, text, parse_mode="Markdown"):
        assert parse_mode == "HTML"
        return True

    monkeypatch.setattr(main, "send_telegram_message", _fake_tg)
    client = TestClient(main.app)

    # Without key from non-localhost Host -> 403
    r_bad = client.post(
        "/api/reports/dispatch?period=daily",
        headers={"Host": "orion-cloud-1.onrender.com", "X-API-Key": "wrong-key"},
    )
    assert r_bad.status_code == 403

    # With derived one-way HMAC key -> 200
    derived = main._get_derived_report_dispatch_key()
    assert len(derived) == 64
    r_ok = client.post(
        "/api/reports/dispatch?period=daily",
        headers={"Host": "orion-cloud-1.onrender.com", "X-API-Key": derived},
    )
    assert r_ok.status_code == 200
    body = r_ok.json()
    assert body["telegram_sent"] is True
    assert body["email_sent"] is True


def test_zero_secrets_or_emojis_in_runtime_modules():
    secret_patterns = [
        re.compile(r"AIza[0-9A-Za-z\-_]{25,}"),
        re.compile(r"sk_[0-9A-Za-z\-_]{20,}"),
        re.compile(r"sk-[0-9A-Za-z\-_]{20,}"),
        re.compile(r"\bAC[0-9a-fA-F]{32}\b"),
        re.compile(r"\b\d{8,12}:[A-Za-z0-9_\-]{30,}\b"),
        re.compile(r"eyJ[A-Za-z0-9_\-]{20,}\.[A-Za-z0-9_\-]{20,}"),
    ]
    emoji_re = re.compile(r"[\U00010000-\U0010ffff]")
    files_to_check = [
        ROOT_DIR / "main.py",
        ROOT_DIR / "services" / "reporting.py",
        ROOT_DIR / "data_layer" / "cloud_sync.py",
        ROOT_DIR / "data_layer" / "local_store.py",
        ROOT_DIR / ".github" / "workflows" / "sofia-reports.yml",
        ROOT_DIR / ".github" / "workflows" / "keep-awake.yml",
        ROOT_DIR / "tests" / "test_voice_fluency_reports_live.py",
    ]
    for path in files_to_check:
        text = path.read_text(encoding="utf-8")
        assert not text.startswith("\ufeff"), f"UTF-8 BOM detected in {path.name}"
        for pat in secret_patterns:
            if path.name == "test_voice_fluency_reports_live.py":
                continue
            assert not pat.search(text), f"Potential secret pattern leaked in {path.name}"
        assert not emoji_re.search(text), f"Emoji detected in {path.name}"
