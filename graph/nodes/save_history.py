import logging
from typing import Any

from graph.state import OrchestratorState
from memory.redis_client import get_memory_client

logger = logging.getLogger(__name__)


async def save_history(state: OrchestratorState) -> dict[str, Any]:
    """
    Nodo SAVE_HISTORY: persiste el turno actual (usuario + asistente) en Redis.

    - Guarda la pregunta ORIGINAL (no la enriquecida) como turno del usuario.
    - Guarda la respuesta del supervisor con todos sus metadatos.
    - Resetea el TTL de la sesión.

    Si hay error (Redis caído, timeout), falla silenciosamente para no interrumpir
    la respuesta al usuario.
    """
    session_id = state["session_id"]
    error = state.get("error")

    # No guardar en historial si hubo error del supervisor
    if error:
        logger.warning(
            "Skipping history save for session [%s] due to error: %s",
            session_id,
            error,
        )
        return {}

    user_message = state["question"]  # pregunta original, sin el contexto inyectado
    assistant_message = state.get("respuesta", "")
    agent_used = state.get("agente_usado", "")
    fuentes = state.get("fuentes", [])
    herramienta_usada = state.get("herramienta_usada", "")
    resultado_herramienta = state.get("resultado_herramienta", "")

    client = get_memory_client()

    try:
        await client.save_turn(
            session_id=session_id,
            user_message=user_message,
            assistant_message=assistant_message,
            agent_used=agent_used if agent_used else None,
            fuentes=fuentes,
            herramienta_usada=herramienta_usada if herramienta_usada else None,
            resultado_herramienta=resultado_herramienta if resultado_herramienta else None,
        )
        logger.info("Turn saved to Redis for session [%s].", session_id)
    except Exception as exc:
        logger.error("Failed to save history for session [%s]: %s", session_id, exc)

    return {}
