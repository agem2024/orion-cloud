"""
Cloud Sync Helpers (Supabase REST) for Sofia Lin Dispatch Bot.
Always uses short timeouts (3s) and fails closed silently so local SQLite
and live voice/chat flows never block or crash if Supabase is unreachable.
"""
import logging
import os
from typing import Any, Dict

import requests

logger = logging.getLogger("SOFIA_CLOUD_SYNC")

_TIMEOUT_SECONDS = 3.0


def _get_supabase_config() -> tuple[str, str]:
    url = (os.getenv("SUPABASE_URL") or "").strip().rstrip("/")
    key = (os.getenv("SUPABASE_KEY") or "").strip()
    return url, key


def _post_supabase(table: str, payload: Dict[str, Any]) -> tuple[bool, int, str]:
    url, key = _get_supabase_config()
    if not url or not key:
        return False, 0, "Supabase not configured"
    headers = {
        "apikey": key,
        "Authorization": f"Bearer {key}",
        "Content-Type": "application/json",
        "Prefer": "return=minimal",
    }
    try:
        resp = requests.post(
            f"{url}/rest/v1/{table}",
            headers=headers,
            json=payload,
            timeout=_TIMEOUT_SECONDS,
        )
        if resp.status_code in (200, 201, 204):
            return True, resp.status_code, ""
        return False, resp.status_code, (resp.text or "")[:200]
    except Exception as exc:
        logger.warning(f"[CLOUD_SYNC] {table} no disponible ({exc})")
        return False, 0, str(exc)


def sync_appointment_to_supabase(appt: Dict[str, Any]) -> bool:
    """
    Sincroniza cita con Supabase. Intenta primero el esquema completo; si recibe
    HTTP 400 por esquema legado, reintenta con el payload basico de 6 columnas.
    """
    full_payload = {
        "code": appt.get("code", ""),
        "customer_name": appt.get("name", ""),
        "customer_phone": appt.get("phone", ""),
        "email": appt.get("email", ""),
        "service_address": appt.get("address", ""),
        "issue_description": appt.get("customer_issue", ""),
        "technical_diagnosis": appt.get("technical_diagnosis", ""),
        "materials": appt.get("materials", ""),
        "safety_considerations": appt.get("safety_considerations", ""),
        "owner_status": appt.get("owner_status", ""),
        "property_type": appt.get("property_type", ""),
        "present_person": appt.get("present_person", ""),
        "access_notes": appt.get("access_notes", ""),
        "is_emergency": bool(appt.get("is_emergency", False)),
        "scheduled_time": appt.get("scheduled_time", ""),
        "google_calendar_link": appt.get("google_calendar_link") or "",
        "status": str(appt.get("status", "pending")).lower(),
        "channel": appt.get("source", "phone_call"),
        "confirmed": bool(appt.get("confirmed", False)),
    }
    ok, status_code, err = _post_supabase("appointments", full_payload)
    if ok:
        return True
    if status_code == 400:
        legacy_payload = {
            "customer_name": appt.get("name", ""),
            "customer_phone": appt.get("phone", ""),
            "service_address": appt.get("address", ""),
            "issue_description": (
                f"Codigo: {appt.get('code', '')} | Cliente: {appt.get('customer_issue', '')} | "
                f"Inmueble: {appt.get('property_type', '')} ({appt.get('owner_status', '')}) | "
                f"Presente: {appt.get('present_person', '')} | Accesos: {appt.get('access_notes', '')} | "
                f"Horario: {appt.get('scheduled_time', '')}"
            ),
            "status": "pending",
            "channel": appt.get("source", "phone_call"),
        }
        ok2, _, err2 = _post_supabase("appointments", legacy_payload)
        if not ok2 and err2:
            logger.warning(f"[CLOUD_SYNC] Fallo fallback legado appointments: {err2}")
        return ok2
    if err and status_code != 0:
        logger.warning(f"[CLOUD_SYNC] appointments HTTP {status_code}: {err}")
    return False


def sync_call_event_to_supabase(event: Dict[str, Any]) -> bool:
    payload = {
        "call_sid": str(event.get("call_sid", "")),
        "from_number": str(event.get("from_number", "")),
        "event_type": str(event.get("event_type", "")),
        "lang": str(event.get("lang", "en")),
        "detail": str(event.get("detail", ""))[:1000],
    }
    ok, _, _ = _post_supabase("call_events", payload)
    return ok


def sync_message_to_supabase(msg: Dict[str, Any]) -> bool:
    payload = {
        "session_id": str(msg.get("session_id", "")),
        "channel": str(msg.get("channel", "")),
        "role": str(msg.get("role", "")),
        "lang": str(msg.get("lang", "en")),
        "content": str(msg.get("content", "")),
    }
    ok, _, _ = _post_supabase("conversation_messages", payload)
    return ok


def sync_recording_to_supabase(rec: Dict[str, Any]) -> bool:
    payload = {
        "recording_sid": str(rec.get("recording_sid", "")),
        "call_sid": str(rec.get("call_sid", "")),
        "from_number": str(rec.get("from_number", "")),
        "duration": str(rec.get("duration", "0")),
        "channels": str(rec.get("channels", "2")),
        "status": str(rec.get("status", "completed")),
    }
    ok, _, _ = _post_supabase("call_recordings", payload)
    return ok
