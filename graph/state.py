from typing import TypedDict

from memory.conversation import SessionHistory


class OrchestratorState(TypedDict):
    # Input
    question: str           # Pregunta original del usuario
    session_id: str         # Identificador de sesión

    # Memoria
    conversation_history: SessionHistory  # Historial cargado de Redis

    # Enriquecimiento
    enriched_question: str  # Pregunta con contexto de historial inyectado

    # Respuesta del supervisor
    supervisor_response: dict  # Payload raw de la respuesta del supervisor

    # Campos de respuesta final (normalizados)
    respuesta: str
    agente_usado: str
    fuentes: list[str]
    herramienta_usada: str
    resultado_herramienta: str

    # Control de flujo
    error: str | None
