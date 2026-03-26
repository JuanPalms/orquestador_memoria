import logging
import os
from typing import Any

import httpx

from graph.state import OrchestratorState

logger = logging.getLogger(__name__)

SUPERVISOR_URL = os.getenv("SUPERVISOR_URL", "http://supervisor-agent:8000")
TIMEOUT = float(os.getenv("SUB_AGENT_TIMEOUT_SECONDS", "120"))


def dispatch(state: OrchestratorState) -> dict[str, Any]:
    """
    Nodo DISPATCH: envía la pregunta enriquecida al AGENTE_SUPERVISOR via HTTP POST.

    Utiliza la `enriched_question` que incluye el contexto del historial previo.
    El supervisor se encarga del routing hacia AGENTE_RAG o AGENTE_CALCULOS.
    """
    enriched_question = state.get("enriched_question") or state["question"]
    session_id = state["session_id"]

    url = f"{SUPERVISOR_URL}/invoke"
    payload = {
        "question": enriched_question,
        "session_id": session_id,
    }

    logger.info("Dispatching to supervisor [%s] for session [%s].", url, session_id)

    try:
        with httpx.Client(timeout=TIMEOUT) as client:
            response = client.post(url, json=payload)
            response.raise_for_status()
            data = response.json()

        logger.info(
            "Supervisor responded — agente_usado=%s, session=%s",
            data.get("agente_usado"),
            session_id,
        )
        return {"supervisor_response": data, "error": None}

    except httpx.TimeoutException:
        msg = f"Tiempo de espera agotado al contactar al supervisor ({TIMEOUT}s)."
        logger.error("Timeout dispatching to supervisor for session [%s].", session_id)
        return {
            "supervisor_response": {},
            "error": msg,
            "respuesta": msg,
            "agente_usado": "error",
        }
    except httpx.HTTPStatusError as exc:
        msg = f"Error del supervisor: {exc.response.status_code} — {exc.response.text}"
        logger.error("HTTP error from supervisor [%s]: %s", session_id, msg)
        return {
            "supervisor_response": {},
            "error": msg,
            "respuesta": "Ocurrió un error al procesar tu solicitud.",
            "agente_usado": "error",
        }
    except Exception as exc:
        msg = f"Error inesperado al contactar al supervisor: {exc}"
        logger.error("Unexpected dispatch error [%s]: %s", session_id, exc)
        return {
            "supervisor_response": {},
            "error": msg,
            "respuesta": "Ocurrió un error al procesar tu solicitud.",
            "agente_usado": "error",
        }
