"""
Local Durable Persistence Layer (SQLite) for Sofia Lin Dispatch Bot.
Stores conversation messages, call events, call recordings, and appointments
locally as a durable fallback and audit log alongside Supabase.
"""
import os
import json
import sqlite3
import logging
from datetime import datetime, timedelta, timezone
from typing import List, Dict, Any, Optional

logger = logging.getLogger("SOFIA_LOCAL_STORE")

_DEFAULT_DB_PATH = os.path.join(
    os.path.dirname(os.path.abspath(__file__)),
    "sofia_local.db"
)
DB_PATH = os.getenv("LOCAL_DB_PATH", _DEFAULT_DB_PATH)


def _get_conn() -> sqlite3.Connection:
    os.makedirs(os.path.dirname(os.path.abspath(DB_PATH)), exist_ok=True)
    conn = sqlite3.connect(DB_PATH, timeout=10.0)
    conn.row_factory = sqlite3.Row
    return conn


def init_db() -> None:
    try:
        with _get_conn() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS conversation_messages (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    session_id TEXT NOT NULL,
                    channel TEXT NOT NULL,
                    role TEXT NOT NULL,
                    lang TEXT NOT NULL,
                    content TEXT NOT NULL,
                    created_at TEXT NOT NULL
                )
                """
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_conv_session ON conversation_messages(session_id, id)"
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS call_events (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    call_sid TEXT NOT NULL,
                    from_number TEXT,
                    event_type TEXT NOT NULL,
                    lang TEXT,
                    detail TEXT,
                    created_at TEXT NOT NULL
                )
                """
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_call_sid ON call_events(call_sid, id)"
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS call_recordings (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    recording_sid TEXT NOT NULL UNIQUE,
                    call_sid TEXT,
                    from_number TEXT,
                    duration TEXT,
                    channels TEXT,
                    status TEXT,
                    created_at TEXT NOT NULL
                )
                """
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_rec_created ON call_recordings(id DESC)"
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS appointments (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    code TEXT NOT NULL,
                    name TEXT,
                    phone TEXT,
                    email TEXT,
                    address TEXT,
                    status TEXT,
                    owner_status TEXT,
                    property_type TEXT,
                    present_person TEXT,
                    access_notes TEXT,
                    customer_issue TEXT,
                    technical_diagnosis TEXT,
                    materials TEXT,
                    safety_considerations TEXT,
                    is_emergency INTEGER DEFAULT 0,
                    scheduled_time TEXT,
                    google_calendar_link TEXT,
                    source TEXT,
                    created_at TEXT NOT NULL,
                    confirmed INTEGER DEFAULT 0
                )
                """
            )
            conn.commit()
    except Exception as e:
        logger.error(f"Error inicializando SQLite local store: {e}")


def log_message(session_id: str, channel: str, role: str, lang: str, content: str) -> None:
    if not content:
        return
    try:
        now_iso = datetime.now(timezone.utc).isoformat()
        with _get_conn() as conn:
            conn.execute(
                """
                INSERT INTO conversation_messages (session_id, channel, role, lang, content, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (str(session_id), str(channel), str(role), str(lang or "en"), str(content), now_iso),
            )
            conn.commit()
    except Exception as e:
        logger.warning(f"Aviso log_message SQLite: {e}")


def get_recent_messages(session_id: Optional[str] = None, limit: int = 50) -> List[Dict[str, Any]]:
    try:
        lim = max(1, min(int(limit), 200))
        with _get_conn() as conn:
            if session_id:
                rows = conn.execute(
                    """
                    SELECT id, session_id, channel, role, lang, content, created_at
                    FROM conversation_messages
                    WHERE session_id = ?
                    ORDER BY id DESC
                    LIMIT ?
                    """,
                    (str(session_id), lim),
                ).fetchall()
            else:
                rows = conn.execute(
                    """
                    SELECT id, session_id, channel, role, lang, content, created_at
                    FROM conversation_messages
                    ORDER BY id DESC
                    LIMIT ?
                    """,
                    (lim,),
                ).fetchall()
        return [dict(r) for r in rows]
    except Exception as e:
        logger.warning(f"Aviso get_recent_messages SQLite: {e}")
        return []


def log_call_event(call_sid: str, from_number: str, event_type: str, lang: str = "en", detail: str = "") -> None:
    try:
        now_iso = datetime.now(timezone.utc).isoformat()
        with _get_conn() as conn:
            conn.execute(
                """
                INSERT INTO call_events (call_sid, from_number, event_type, lang, detail, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (str(call_sid), str(from_number or ""), str(event_type), str(lang or "en"), str(detail or "")[:1000], now_iso),
            )
            conn.commit()
    except Exception as e:
        logger.warning(f"Aviso log_call_event SQLite: {e}")


def get_recent_call_events(limit: int = 50) -> List[Dict[str, Any]]:
    try:
        lim = max(1, min(int(limit), 200))
        with _get_conn() as conn:
            rows = conn.execute(
                """
                SELECT id, call_sid, from_number, event_type, lang, detail, created_at
                FROM call_events
                ORDER BY id DESC
                LIMIT ?
                """,
                (lim,),
            ).fetchall()
        return [dict(r) for r in rows]
    except Exception as e:
        logger.warning(f"Aviso get_recent_call_events SQLite: {e}")
        return []


def log_recording(
    recording_sid: str,
    call_sid: str = "",
    from_number: str = "",
    duration: str = "0",
    channels: str = "2",
    status: str = "completed",
) -> None:
    if not recording_sid:
        return
    try:
        now_iso = datetime.now(timezone.utc).isoformat()
        with _get_conn() as conn:
            conn.execute(
                """
                INSERT INTO call_recordings (recording_sid, call_sid, from_number, duration, channels, status, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(recording_sid) DO UPDATE SET
                    call_sid = COALESCE(NULLIF(excluded.call_sid, ''), call_recordings.call_sid),
                    from_number = COALESCE(NULLIF(excluded.from_number, ''), call_recordings.from_number),
                    duration = excluded.duration,
                    channels = excluded.channels,
                    status = excluded.status
                """,
                (
                    str(recording_sid),
                    str(call_sid or ""),
                    str(from_number or ""),
                    str(duration or "0"),
                    str(channels or "2"),
                    str(status or "completed"),
                    now_iso,
                ),
            )
            conn.commit()
    except Exception as e:
        logger.warning(f"Aviso log_recording SQLite: {e}")


def get_recent_recordings(limit: int = 50) -> List[Dict[str, Any]]:
    try:
        lim = max(1, min(int(limit), 200))
        with _get_conn() as conn:
            rows = conn.execute(
                """
                SELECT id, recording_sid, call_sid, from_number, duration, channels, status, created_at
                FROM call_recordings
                ORDER BY id DESC
                LIMIT ?
                """,
                (lim,),
            ).fetchall()
        return [dict(r) for r in rows]
    except Exception as e:
        logger.warning(f"Aviso get_recent_recordings SQLite: {e}")
        return []


def save_local_appointment(appt: Dict[str, Any]) -> Optional[int]:
    try:
        created_at = appt.get("created_at") or datetime.now(timezone.utc).isoformat()
        with _get_conn() as conn:
            cur = conn.execute(
                """
                INSERT INTO appointments (
                    code, name, phone, email, address, status, owner_status,
                    property_type, present_person, access_notes, customer_issue,
                    technical_diagnosis, materials, safety_considerations,
                    is_emergency, scheduled_time, google_calendar_link,
                    source, created_at, confirmed
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    appt.get("code", ""),
                    appt.get("name", ""),
                    appt.get("phone", ""),
                    appt.get("email", ""),
                    appt.get("address", ""),
                    appt.get("status", "Pending"),
                    appt.get("owner_status", ""),
                    appt.get("property_type", ""),
                    appt.get("present_person", ""),
                    appt.get("access_notes", ""),
                    appt.get("customer_issue", ""),
                    appt.get("technical_diagnosis", ""),
                    appt.get("materials", ""),
                    appt.get("safety_considerations", ""),
                    1 if appt.get("is_emergency") else 0,
                    appt.get("scheduled_time", ""),
                    appt.get("google_calendar_link") or "",
                    appt.get("source", "phone"),
                    created_at,
                    1 if appt.get("confirmed") else 0,
                ),
            )
            conn.commit()
            return cur.lastrowid
    except Exception as e:
        logger.error(f"Error guardando cita en SQLite local store: {e}")
        return None


def update_local_appointment_enrichment(
    code: str,
    technical_diagnosis: str = "",
    materials: str = "",
    safety_considerations: str = "",
    google_calendar_link: str = "",
    property_type: str = "",
) -> None:
    if not code:
        return
    try:
        with _get_conn() as conn:
            conn.execute(
                """
                UPDATE appointments
                SET technical_diagnosis = COALESCE(NULLIF(?, ''), technical_diagnosis),
                    materials = COALESCE(NULLIF(?, ''), materials),
                    safety_considerations = COALESCE(NULLIF(?, ''), safety_considerations),
                    google_calendar_link = COALESCE(NULLIF(?, ''), google_calendar_link),
                    property_type = COALESCE(NULLIF(?, ''), property_type)
                WHERE code = ?
                """,
                (
                    str(technical_diagnosis or ""),
                    str(materials or ""),
                    str(safety_considerations or ""),
                    str(google_calendar_link or ""),
                    str(property_type or ""),
                    str(code),
                ),
            )
            conn.commit()
    except Exception as e:
        logger.warning(f"Aviso actualizando cita enriquecida {code}: {e}")


def list_local_appointments(limit: int = 50, legacy_json_path: Optional[str] = None) -> List[Dict[str, Any]]:
    results: List[Dict[str, Any]] = []
    seen_codes = set()
    try:
        lim = max(1, min(int(limit), 200))
        with _get_conn() as conn:
            rows = conn.execute(
                "SELECT * FROM appointments ORDER BY id DESC LIMIT ?",
                (lim,),
            ).fetchall()
            for r in rows:
                d = dict(r)
                d["is_emergency"] = bool(d.get("is_emergency"))
                d["confirmed"] = bool(d.get("confirmed"))
                results.append(d)
                if d.get("code"):
                    seen_codes.add(d["code"])
    except Exception as e:
        logger.warning(f"Aviso list_local_appointments SQLite: {e}")

    if legacy_json_path and os.path.exists(legacy_json_path) and len(results) < limit:
        try:
            with open(legacy_json_path, "r", encoding="utf-8") as f:
                legacy = json.load(f)
            if isinstance(legacy, list):
                for item in reversed(legacy):
                    code = item.get("code")
                    if code and code in seen_codes:
                        continue
                    results.append(item)
                    if code:
                        seen_codes.add(code)
                    if len(results) >= limit:
                        break
        except Exception as e:
            logger.warning(f"Aviso leyendo legacy JSON appointments: {e}")

    return results


def _parse_iso_utc(ts_str: str) -> Optional[datetime]:
    if not ts_str:
        return None
    try:
        dt = datetime.fromisoformat(str(ts_str).replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc)
    except Exception:
        return None


def get_period_metrics(days: int = 1) -> Dict[str, Any]:
    """Calcula metricas deterministas de operacion en los ultimos `days` dias."""
    days_clean = max(1, int(days))
    cutoff = datetime.now(timezone.utc) - timedelta(days=days_clean)

    call_sids = set()
    spam_blocked = 0
    transfers_initiated = 0
    transfers_completed = 0
    transfers_missed = 0
    partial_leads = 0
    emergencies_p0 = 0
    appointments_count = 0
    messages_total = 0
    messages_by_channel: Dict[str, int] = {}
    recordings_count = 0

    try:
        with _get_conn() as conn:
            for r in conn.execute("SELECT call_sid, event_type, created_at FROM call_events").fetchall():
                dt = _parse_iso_utc(r["created_at"])
                if dt is None or dt < cutoff:
                    continue
                ev = str(r["event_type"] or "")
                sid = str(r["call_sid"] or "")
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

            for r in conn.execute("SELECT channel, role, created_at FROM conversation_messages").fetchall():
                dt = _parse_iso_utc(r["created_at"])
                if dt is None or dt < cutoff:
                    continue
                if str(r["role"] or "") == "user":
                    messages_total += 1
                    ch = str(r["channel"] or "other")
                    messages_by_channel[ch] = messages_by_channel.get(ch, 0) + 1

            for r in conn.execute("SELECT created_at FROM appointments").fetchall():
                dt = _parse_iso_utc(r["created_at"])
                if dt is None or dt < cutoff:
                    continue
                appointments_count += 1

            for r in conn.execute("SELECT created_at FROM call_recordings").fetchall():
                dt = _parse_iso_utc(r["created_at"])
                if dt is None or dt < cutoff:
                    continue
                recordings_count += 1
    except Exception as e:
        logger.warning(f"Aviso calculando metricas SQLite: {e}")

    total_calls = len(call_sids)
    metrics_source = "local_sqlite"

    # Mezclar metricas durables desde Supabase (cuando este disponible) para resistir reinicios efimeros en Render
    try:
        from data_layer.cloud_sync import get_supabase_period_metrics
        sb_metrics = get_supabase_period_metrics(days=days_clean)
        if sb_metrics:
            avail = sb_metrics.get("available_tables") or {}
            used_cloud = False
            if avail.get("call_events"):
                total_calls = max(total_calls, int(sb_metrics.get("total_calls", 0)))
                spam_blocked = max(spam_blocked, int(sb_metrics.get("spam_blocked", 0)))
                transfers_initiated = max(transfers_initiated, int(sb_metrics.get("transfers_initiated", 0)))
                transfers_completed = max(transfers_completed, int(sb_metrics.get("transfers_completed", 0)))
                transfers_missed = max(transfers_missed, int(sb_metrics.get("transfers_missed", 0)))
                partial_leads = max(partial_leads, int(sb_metrics.get("partial_leads", 0)))
                emergencies_p0 = max(emergencies_p0, int(sb_metrics.get("emergencies_p0", 0)))
                used_cloud = True
            if avail.get("conversation_messages"):
                sb_msg_total = int(sb_metrics.get("messages_total", 0))
                sb_ch = sb_metrics.get("messages_by_channel") or {}
                for ch_k, ch_v in sb_ch.items():
                    messages_by_channel[ch_k] = max(messages_by_channel.get(ch_k, 0), int(ch_v))
                messages_total = max(messages_total, sb_msg_total, sum(messages_by_channel.values()))
                used_cloud = True
            if avail.get("appointments"):
                appointments_count = max(appointments_count, int(sb_metrics.get("appointments_count", 0)))
                used_cloud = True
            if avail.get("call_recordings"):
                recordings_count = max(recordings_count, int(sb_metrics.get("recordings_count", 0)))
                used_cloud = True
            if used_cloud:
                metrics_source = "supabase+sqlite"
    except Exception as sb_err:
        logger.warning(f"Aviso consultando metricas cloud Supabase: {sb_err}")

    denom = max(total_calls - spam_blocked, 0)
    conversion_rate_pct = min(round((appointments_count / denom) * 100.0, 1), 100.0) if denom > 0 else 0.0

    return {
        "period_days": days_clean,
        "metrics_source": metrics_source,
        "total_calls": total_calls,
        "spam_blocked": spam_blocked,
        "transfers_initiated": transfers_initiated,
        "transfers_completed": transfers_completed,
        "transfers_missed": transfers_missed,
        "partial_leads": partial_leads,
        "emergencies_p0": emergencies_p0,
        "appointments_count": appointments_count,
        "conversion_rate_pct": conversion_rate_pct,
        "messages_total": messages_total,
        "messages_by_channel": messages_by_channel,
        "recordings_count": recordings_count,
    }


init_db()
