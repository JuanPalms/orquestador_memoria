import logging
from typing import Any

from graph.state import OrchestratorState
from memory.redis_client import get_memory_client

logger = logging.getLogger(__name__)


async def load_history(state: OrchestratorState) -> dict[str, Any]:
    """
    Nodo LOAD_HISTORY: carga el historial de la sesión desde Azure Cache for Redis.

    Si Redis no está disponible o la sesión no existe, retorna un historial vacío
    sin interrumpir el flujo (falla silenciosa con log de error).
    """
    session_id = state["session_id"]
    client = get_memory_client()

    try:
        history = await client.get_history(session_id)
        logger.info(
            "Session [%s] loaded — %d turns in history.",
            session_id,
            len(history.turns),
        )
        return {"conversation_history": history}
    except Exception as exc:
        logger.error("load_history failed for session [%s]: %s", session_id, exc)
        from memory.conversation import SessionHistory
        return {"conversation_history": SessionHistory(session_id=session_id)}
