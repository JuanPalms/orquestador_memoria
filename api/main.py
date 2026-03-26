from __future__ import annotations

import logging
import time
import uuid
from contextlib import asynccontextmanager

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

load_dotenv()

from graph.graph import orchestrator_graph
from memory.conversation import SessionHistory
from memory.redis_client import get_memory_client

# ---------------------------------------------------------------------------
# Logging
# ---------------------------------------------------------------------------
logging.basicConfig(
    level=logging.INFO,
    format='{"time": "%(asctime)s", "level": "%(levelname)s", "name": "%(name)s", "message": %(message)s}',
)
logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Lifespan: verificar conectividad Redis al arrancar
# ---------------------------------------------------------------------------
@asynccontextmanager
async def lifespan(app: FastAPI):
    client = get_memory_client()
    redis_ok = await client.ping()
    if redis_ok:
        logger.info('"Redis connection verified successfully."')
    else:
        logger.warning('"Redis connection FAILED — memory features may be degraded."')
    yield
    await client.close()
    logger.info('"Redis connection closed."')


app = FastAPI(
    title="Agente Orquestador de Memoria",
    description="Capa de memoria conversacional de corto plazo usando Azure Cache for Redis. Orquesta el flujo hacia el Agente Supervisor.",
    version="1.0.0",
    lifespan=lifespan,
)


# ---------------------------------------------------------------------------
# Modelos de Request / Response
# ---------------------------------------------------------------------------
class InvokeRequest(BaseModel):
    question: str = Field(..., description="Pregunta del usuario")
    session_id: str | None = Field(
        default=None,
        description="ID de sesión. Si no se proporciona, se genera uno automáticamente.",
    )


class InvokeResponse(BaseModel):
    pregunta: str
    session_id: str
    respuesta: str
    agente_usado: str
    fuentes: list[str] = Field(default_factory=list)
    herramienta_usada: str = ""
    resultado_herramienta: str = ""
    turnos_en_sesion: int = Field(description="Número de turnos en el historial después de esta interacción")


class HistoryResponse(BaseModel):
    session_id: str
    turnos: list[dict]
    ttl_seconds: int | None


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------
@app.get("/health")
async def health():
    return {"status": "ok"}


@app.post("/invoke", response_model=InvokeResponse)
async def invoke(request: InvokeRequest):
    trace_id = str(uuid.uuid4())
    session_id = request.session_id or str(uuid.uuid4())
    start = time.time()

    logger.info(
        '"event": "invoke_start", "trace_id": "%s", "session_id": "%s", "question_len": %d',
        trace_id,
        session_id,
        len(request.question),
    )

    try:
        initial_state = {
            "question": request.question,
            "session_id": session_id,
            "conversation_history": None,
            "enriched_question": "",
            "supervisor_response": {},
            "respuesta": "",
            "agente_usado": "",
            "fuentes": [],
            "herramienta_usada": "",
            "resultado_herramienta": "",
            "error": None,
        }

        result = await orchestrator_graph.ainvoke(initial_state)

        # Contar turnos en sesión después de guardar
        memory_client = get_memory_client()
        history = await memory_client.get_history(session_id)
        # Cada turno de usuario es un elemento en la lista; contamos pares
        turns_count = len(history.turns) // 2

        latency_ms = int((time.time() - start) * 1000)
        logger.info(
            '"event": "invoke_end", "trace_id": "%s", "session_id": "%s", "agente_usado": "%s", "latency_ms": %d',
            trace_id,
            session_id,
            result.get("agente_usado", ""),
            latency_ms,
        )

        return InvokeResponse(
            pregunta=request.question,
            session_id=session_id,
            respuesta=result.get("respuesta", ""),
            agente_usado=result.get("agente_usado", ""),
            fuentes=result.get("fuentes") or [],
            herramienta_usada=result.get("herramienta_usada") or "",
            resultado_herramienta=result.get("resultado_herramienta") or "",
            turnos_en_sesion=turns_count,
        )

    except Exception as exc:
        latency_ms = int((time.time() - start) * 1000)
        logger.error(
            '"event": "invoke_error", "trace_id": "%s", "session_id": "%s", "error": "%s", "latency_ms": %d',
            trace_id,
            session_id,
            str(exc),
            latency_ms,
        )
        raise HTTPException(status_code=500, detail=f"Error interno: {exc}") from exc


@app.get("/sessions/{session_id}/history", response_model=HistoryResponse)
async def get_session_history(session_id: str):
    """Retorna el historial completo de una sesión."""
    client = get_memory_client()
    history: SessionHistory = await client.get_history(session_id)

    return HistoryResponse(
        session_id=session_id,
        turnos=[turn.model_dump() for turn in history.turns],
        ttl_seconds=history.ttl_seconds,
    )


@app.delete("/sessions/{session_id}")
async def delete_session(session_id: str):
    """Elimina el historial de una sesión de Redis."""
    client = get_memory_client()
    deleted = await client.clear_session(session_id)

    if not deleted:
        raise HTTPException(status_code=404, detail=f"Sesión '{session_id}' no encontrada.")

    logger.info('"event": "session_deleted", "session_id": "%s"', session_id)
    return {"message": f"Sesión '{session_id}' eliminada correctamente."}
