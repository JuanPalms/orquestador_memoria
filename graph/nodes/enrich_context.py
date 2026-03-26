import logging
import os
from typing import Any

from graph.state import OrchestratorState

logger = logging.getLogger(__name__)

MAX_HISTORY_TURNS = int(os.getenv("MAX_HISTORY_TURNS", "10"))


def enrich_context(state: OrchestratorState) -> dict[str, Any]:
    """
    Nodo ENRICH_CONTEXT: enriquece la pregunta actual con el historial
    de la conversación para dar contexto al AGENTE_SUPERVISOR.

    Si no hay historial, la pregunta original se retorna sin modificar.
    """
    question = state["question"]
    history = state.get("conversation_history")

    if history is None or not history.turns:
        logger.info("No conversation history — sending original question.")
        return {"enriched_question": question}

    context = history.format_context_for_prompt(max_turns=MAX_HISTORY_TURNS)

    enriched = (
        f"{context}\n\n"
        f"Pregunta actual del usuario: {question}"
    )

    logger.info(
        "Context injected: %d chars of history prepended to question.",
        len(context),
    )
    return {"enriched_question": enriched}
