"""
Cloud Sync Helpers (Supabase REST) for Sofia Lin Dispatch Bot.
Provides both write sync and durable read fallback with short timeouts (3.5s)
and fail-closed behavior so live voice/chat flows never block or crash if Supabase
is unreachable or missing tables.
"""
import logging
import os
import threading
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

import requests

logger = logging.getLogger("SOFIA_CLOUD_SYNC")

_TIMEOUT_SECONDS = 3.5
_THREAD_LOCAL = threading.local()
_MISSING_TABLE_WARNED: set[str] = set()


def _get_http_session() -> requests.Session:
    sess = getattr(_THREAD_LOCAL, "session", None)
    if sess is None:
        sess = requests.Session()
        _THREAD_LOCAL.session = sess
    return sess


def _get_supabase_config() -> tuple[str, str]:
    url = (os.getenv("SUPABASE_URL") or "").strip().rstrip("/")
    key = (os.getenv("SUPABASE_KEY") or "").strip()
    return url, key


def _supabase_headers(key: str, prefer: str = "") -> Dict[str, str]:
    headers = {
        "apikey": key,
        "Authorization": f"Bearer {key}",
        "Content-Type": "application/json",
    }
    if prefer:
        headers["Prefer"] = prefer
    return headers


def _post_supabase(table: str, payload: Dict[str, Any]) -> tuple[bool, int, str]:
    url, key = _get_supabase_config()
    if not url or not key:
        return False, 0, "Supabase not configured"
    headers = _supabase_headers(key, prefer="return=minimal")
    try:
        resp = _get_http_session().post(
            f"{url}/rest/v1/{table}",
            headers=headers,
            json=payload,
            timeout=_TIMEOUT_SECONDS,
        )
        if resp.status_code in (200, 201, 204):
            return True, resp.status_code, ""
        err_txt = (resp.text or "")[:200]
        if resp.status_code == 404 and table not in _MISSING_TABLE_WARNED:
            _MISSING_TABLE_WARNED.add(table)
            logger.warning(
                f"[CLOUD_SYNC] Tabla '{table}' no existe en Supabase (HTTP 404). "
                "Ejecuta data_layer/supabase_schema.sql en Supabase SQL Editor."
            )
        return False, resp.status_code, err_txt
    except Exception as exc:
        logger.warning(f"[CLOUD_SYNC] {table} no disponible ({exc})")
        return False, 0, str(exc)


def fetch_supabase_rows(
    table: str,
    select: str = "*",
    since_iso: str = "",
    limit: int = 500,
    order: str = "id.desc",
    extra_params: Optional[Dict[str, str]] = None,
) -> Optional[List[Dict[str, Any]]]:
    """Lee filas desde Supabase REST con timeout corto. Devuelve None si no esta disponible."""
    url, key = _get_supabase_config()
    if not url or not key:
        return None
    params: Dict[str, Any] = {
        "select": select,
        "limit": max(1, min(int(limit), 2000)),
    }
    if order:
        params["order"] = order
    if since_iso:
        params["created_at"] = f"gte.{since_iso}"
    if extra_params:
        params.update(extra_params)

    try:
        resp = _get_http_session().get(
            f"{url}/rest/v1/{table}",
            headers=_supabase_headers(key),
            params=params,
            timeout=_TIMEOUT_SECONDS,
        )
        if resp.status_code == 200:
            data = resp.json()
            return data if isinstance(data, list) else []
        if resp.status_code == 404 and table not in _MISSING_TABLE_WARNED:
            _MISSING_TABLE_WARNED.add(table)
            logger.warning(
                f"[CLOUD_SYNC] Lectura '{table}' devolvio HTTP 404. "
                "Aplica data_layer/supabase_schema.sql en Supabase."
            )
        elif resp.status_code != 404:
            logger.warning(f"[CLOUD_SYNC] Lectura '{table}' HTTP {resp.status_code}: {(resp.text or '')[:160]}")
        return None
    except Exception as exc:
        logger.warning(f"[CLOUD_SYNC] Error leyendo '{table}' de Supabase: {exc}")
        return None


def get_supabase_period_metrics(days: int = 1) -> Optional[Dict[str, Any]]:
    """
    Calcula metricas de periodo desde Supabase para sobrevivir reinicios efimeros en Render.
    Retorna None si Supabase no esta configurado o ninguna tabla responde.
    """
    url, key = _get_supabase_config()
    if not url or not key:
        return None

    days_clean = max(1, int(days))
    cutoff_iso = (datetime.now(timezone.utc) - timedelta(days=days_clean)).isoformat()

    ev_rows = fetch_supabase_rows("call_events", select="call_sid,event_type,created_at", since_iso=cutoff_iso, limit=2000)
    msg_rows = fetch_supabase_rows("conversation_messages", select="channel,role,created_at", since_iso=cutoff_iso, limit=2000)
    appt_rows = fetch_supabase_rows("appointments", select="id,created_at", since_iso=cutoff_iso, limit=2000)
    rec_rows = fetch_supabase_rows("call_recordings", select="id,created_at", since_iso=cutoff_iso, limit=2000)

    if ev_rows is None and msg_rows is None and appt_rows is None and rec_rows is None:
        return None

    out: Dict[str, Any] = {
        "period_days": days_clean,
        "available_tables": {
            "call_events": ev_rows is not None,
            "conversation_messages": msg_rows is not None,
            "appointments": appt_rows is not None,
            "call_recordings": rec_rows is not None,
        },
    }

    if ev_rows is not None:
        call_sids = set()
        spam_blocked = 0
        transfers_initiated = 0
        transfers_completed = 0
        transfers_missed = 0
        partial_leads = 0
        emergencies_p0 = 0
        for r in ev_rows:
            sid = str(r.get("call_sid") or "")
            ev = str(r.get("event_type") or "")
            if sid:
                call_sids.add(sid)
            if ev == "spam_blocked":
                spam_blocked += 1
            elif ev == "transfer_human":
                transfers_initiated += 1
            elif ev == "transfer_completed":
                transfers_completed += 1
            elif ev == "transfer_missed":
                transfers_missed += 1
            elif ev == "partial_lead_hangup":
                partial_leads += 1
            elif ev == "emergency_p0":
                emergencies_p0 += 1
        out.update({
            "total_calls": len(call_sids),
            "spam_blocked": spam_blocked,
            "transfers_initiated": transfers_initiated,
            "transfers_completed": transfers_completed,
            "transfers_missed": transfers_missed,
            "partial_leads": partial_leads,
            "emergencies_p0": emergencies_p0,
        })

    if msg_rows is not None:
        messages_total = 0
        messages_by_channel: Dict[str, int] = {}
        for r in msg_rows:
            if str(r.get("role") or "") == "user":
                messages_total += 1
                ch = str(r.get("channel") or "other")
                messages_by_channel[ch] = messages_by_channel.get(ch, 0) + 1
        out["messages_total"] = messages_total
        out["messages_by_channel"] = messages_by_channel

    if appt_rows is not None:
        out["appointments_count"] = len(appt_rows)

    if rec_rows is not None:
        out["recordings_count"] = len(rec_rows)

    return out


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
