from __future__ import annotations

from datetime import datetime, timezone
from typing import Literal

from pydantic import BaseModel, Field


class ConversationTurn(BaseModel):
    """Representa un único turno dentro de la conversación almacenada en Redis."""

    role: Literal["user", "assistant"]
    content: str
    timestamp: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())

    # Campos específicos de respuesta del asistente
    agent_used: str | None = None
    fuentes: list[str] = Field(default_factory=list)
    herramienta_usada: str | None = None
    resultado_herramienta: str | None = None

    @classmethod
    def from_user(cls, content: str) -> "ConversationTurn":
        return cls(role="user", content=content)

    @classmethod
    def from_assistant(
        cls,
        content: str,
        agent_used: str | None = None,
        fuentes: list[str] | None = None,
        herramienta_usada: str | None = None,
        resultado_herramienta: str | None = None,
    ) -> "ConversationTurn":
        return cls(
            role="assistant",
            content=content,
            agent_used=agent_used,
            fuentes=fuentes or [],
            herramienta_usada=herramienta_usada,
            resultado_herramienta=resultado_herramienta,
        )


class SessionHistory(BaseModel):
    """Historial completo de una sesión."""

    session_id: str
    turns: list[ConversationTurn] = Field(default_factory=list)
    ttl_seconds: int | None = None

    def format_context_for_prompt(self, max_turns: int = 10) -> str:
        """
        Formatea los últimos N pares (usuario/asistente) como texto de contexto
        para inyectar en la pregunta actual.
        """
        if not self.turns:
            return ""

        # Tomar los últimos max_turns*2 elementos (pares usuario/asistente)
        recent = self.turns[-(max_turns * 2):]

        lines = ["Contexto de la conversación anterior:"]
        turn_num = 1
        i = 0
        while i < len(recent):
            if recent[i].role == "user":
                lines.append(f"[Turno {turn_num}] Usuario: {recent[i].content}")
                # Buscar el siguiente turno del asistente
                if i + 1 < len(recent) and recent[i + 1].role == "assistant":
                    asst = recent[i + 1]
                    extra = ""
                    if asst.herramienta_usada:
                        extra = f" (Herramienta: {asst.herramienta_usada}, Resultado: {asst.resultado_herramienta})"
                    lines.append(f"[Turno {turn_num}] Asistente: {asst.content}{extra}")
                    i += 2
                else:
                    i += 1
                turn_num += 1
            else:
                i += 1

        return "\n".join(lines)
