"""
Local Durable Persistence Layer (SQLite) for Sofia Lin Dispatch Bot.
Stores conversation messages, call events, and appointments locally as a
durable fallback and audit log alongside Supabase.
"""
import os
import json
import sqlite3
import logging
from datetime import datetime, timezone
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


def save_local_appointment(appt: Dict[str, Any]) -> Optional[int]:
    try:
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
                    appt.get("created_at") or datetime.now(timezone.utc).isoformat(),
                    1 if appt.get("confirmed") else 0,
                ),
            )
            conn.commit()
            return cur.lastrowid
    except Exception as e:
        logger.error(f"Error guardando cita en SQLite local store: {e}")
        return None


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


init_db()
