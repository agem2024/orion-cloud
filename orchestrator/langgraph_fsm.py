"""
LangGraph Orchestrator - State Machine determinista.

Nota de arquitectura:
- El runtime de produccion FastAPI (Twilio Voice/WhatsApp/Web/Telegram) reside en `main.py`.
- Este modulo implementa la maquina de estados determinista usada por la capa
  modular V9 (`sofia_v9_app.py`) para triaje de emergencias y enrutamiento de citas.
"""
import re
from typing import TypedDict

_EMERGENCY_PATTERNS = re.compile(
    r"(smell\s+gas|gas\s+leak|olor\s+a\s+gas|fuga\s+de\s+gas|active\s+flooding|burst\s+pipe|inundacion|tuberia\s+rota)",
    re.IGNORECASE,
)


class SofiaState(TypedDict, total=False):
    call_id: str
    customer_phone: str
    transcript: str
    current_fsm_state: str
    collected_fields: dict
    confidence_score: float
    requires_human: bool


def triage_node(state: SofiaState) -> SofiaState:
    """Evalua deterministamente emergencias P0 y disponibilidad de campos minimos."""
    transcript = str(state.get("transcript") or "")
    fields = state.get("collected_fields") or {}
    issue_text = f"{transcript} {fields.get('issue', '')}".strip()

    if _EMERGENCY_PATTERNS.search(issue_text):
        state["requires_human"] = True
        state["current_fsm_state"] = "emergency_transfer"
        return state

    if fields.get("address"):
        state["current_fsm_state"] = "ready_to_book"
    else:
        state["current_fsm_state"] = "intake"
    return state


def routing_decision(state: SofiaState) -> str:
    """Enruta el flujo segun estado de emergencia o campos recolectados."""
    if state.get("requires_human"):
        return "transfer_to_human"
    fields = state.get("collected_fields") or {}
    if not fields.get("address"):
        return "collect_address"
    return "process_appointment"
