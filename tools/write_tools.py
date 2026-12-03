"""
Write Tools - Acciones mutables con Idempotencia y Persistencia Local SQLite.

Nota de arquitectura:
- La ruta de produccion en vivo para Twilio/Web/Telegram reside en `main.py`
  (que escribe en Supabase principal + respaldo SQLite en `data_layer/local_store.py`).
- Este modulo corresponde a la capa modular V9 (`sofia_v9_app.py`) y ejecuta
  persistencia real en SQLite local con control de idempotencia en memoria.
"""
import uuid
from typing import Any, Dict, Optional

from data_layer.local_store import save_local_appointment

_PROCESSED_IDEMPOTENCY_KEYS: Dict[str, Dict[str, Any]] = {}


def book_appointment(
    customer_id: str,
    datetime_slot: str,
    idempotency_key: Optional[str] = None,
    customer_name: str = "",
    customer_phone: str = "",
    customer_address: str = "",
    issue: str = "",
) -> dict:
    """
    Crea una cita en el almacenamiento local SQLite asegurando idempotencia.
    Requiere que el Policy Engine lo apruebe antes de ejecutarse.
    """
    if not idempotency_key:
        idempotency_key = str(uuid.uuid4())

    if idempotency_key in _PROCESSED_IDEMPOTENCY_KEYS:
        cached = dict(_PROCESSED_IDEMPOTENCY_KEYS[idempotency_key])
        cached["duplicate"] = True
        return cached

    code = f"MP-{uuid.uuid4().hex[:6].upper()}"
    row_id = save_local_appointment(
        {
            "code": code,
            "name": customer_name or customer_id,
            "phone": customer_phone or customer_id,
            "address": customer_address,
            "customer_issue": issue,
            "scheduled_time": datetime_slot,
            "status": "Pending",
            "source": "v9_write_tools",
            "confirmed": False,
        }
    )

    result = {
        "status": "success" if row_id is not None else "error",
        "appointment_id": code,
        "local_row_id": row_id,
        "idempotency_key": idempotency_key,
        "source": "local_sqlite",
        "duplicate": False,
    }
    if row_id is not None:
        _PROCESSED_IDEMPOTENCY_KEYS[idempotency_key] = result
    return result
