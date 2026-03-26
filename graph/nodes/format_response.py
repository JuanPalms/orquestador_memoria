import logging
from typing import Any

from graph.state import OrchestratorState

logger = logging.getLogger(__name__)


def format_response(state: OrchestratorState) -> dict[str, Any]:
    """
    Nodo FORMAT_RESPONSE: normaliza la respuesta raw del AGENTE_SUPERVISOR
    hacia los campos canónicos del OrchestratorState.

    Los campos del supervisor son directamente compatibles con los del estado,
    por lo que este nodo actúa principalmente como paso de normalización explícita.
    """
    supervisor_response = state.get("supervisor_response", {})
    error = state.get("error")

    if error or not supervisor_response:
        return {
            "respuesta": state.get("respuesta", "Lo siento, no pude procesar tu solicitud."),
            "agente_usado": state.get("agente_usado", "error"),
            "fuentes": [],
            "herramienta_usada": "",
            "resultado_herramienta": "",
        }

    return {
        "respuesta": supervisor_response.get("respuesta", ""),
        "agente_usado": supervisor_response.get("agente_usado", ""),
        "fuentes": supervisor_response.get("fuentes") or [],
        "herramienta_usada": supervisor_response.get("herramienta_usada") or "",
        "resultado_herramienta": supervisor_response.get("resultado_herramienta") or "",
    }
