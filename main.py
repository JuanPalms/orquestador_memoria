"""
Script de prueba standalone del AGENTE_ORQUESTADOR_MEMORIA.

Permite probar el grafo directamente sin levantar el servidor FastAPI.
Útil para desarrollo local y depuración.

Uso:
    python main.py

Requisitos:
    - Variables de entorno configuradas en .env
    - Redis accesible (local o Azure)
    - AGENTE_SUPERVISOR corriendo en SUPERVISOR_URL
"""

from dotenv import load_dotenv
load_dotenv()

import asyncio
import json
import logging

from graph.graph import orchestrator_graph
from memory.redis_client import get_memory_client

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


async def check_redis() -> bool:
    """Verifica conectividad con Redis."""
    client = get_memory_client()
    ok = await client.ping()
    if ok:
        print("✓ Redis conectado correctamente")
    else:
        print("✗ No se pudo conectar a Redis — verifica REDIS_HOST y REDIS_PASSWORD")
    return ok


async def run_turn(question: str, session_id: str) -> dict:
    """Ejecuta un turno completo del orquestador."""
    print(f"\n{'='*60}")
    print(f"Sesión  : {session_id}")
    print(f"Pregunta: {question}")
    print(f"{'='*60}")

    initial_state = {
        "question": question,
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

    print(f"\nAgente usado       : {result.get('agente_usado', 'N/A')}")
    print(f"Respuesta          : {result.get('respuesta', 'N/A')}")
    if result.get("herramienta_usada"):
        print(f"Herramienta        : {result['herramienta_usada']}")
        print(f"Resultado tool     : {result['resultado_herramienta']}")
    if result.get("fuentes"):
        print(f"Fuentes RAG        : {result['fuentes']}")
    if result.get("error"):
        print(f"Error              : {result['error']}")

    return result


async def show_history(session_id: str) -> None:
    """Muestra el historial de la sesión desde Redis."""
    client = get_memory_client()
    history = await client.get_history(session_id)

    print(f"\n{'='*60}")
    print(f"Historial de sesión: {session_id}")
    print(f"Turnos almacenados : {len(history.turns)}")
    if history.ttl_seconds and history.ttl_seconds > 0:
        print(f"TTL restante       : {history.ttl_seconds}s")
    print(f"{'='*60}")
    for i, turn in enumerate(history.turns):
        prefix = "Usuario  " if turn.role == "user" else "Asistente"
        print(f"[{i+1}] {prefix}: {turn.content[:100]}{'...' if len(turn.content) > 100 else ''}")
        if turn.agent_used:
            print(f"       Agente: {turn.agent_used}")


async def main():
    print("\nAGENTE ORQUESTADOR DE MEMORIA — Test Standalone")
    print("=" * 60)

    # 1. Verificar Redis
    redis_ok = await check_redis()
    if not redis_ok:
        print("\nContinuando sin memoria Redis (funcionalidad degradada)...")

    # 2. Conversación de prueba multi-turno
    SESSION_ID = "test-session-001"

    # Turno 1: pregunta de cálculo
    await run_turn("¿Cuánto es 5 multiplicado por 8?", SESSION_ID)

    # Turno 2: pregunta con referencia al turno anterior
    await run_turn("¿Y si al resultado le sumo 10?", SESSION_ID)

    # Turno 3: pregunta de tipo RAG
    await run_turn("¿Qué información tienes sobre los fondos de pensiones?", SESSION_ID)

    # 3. Mostrar historial completo
    await show_history(SESSION_ID)

    # 4. Limpiar sesión de prueba
    client = get_memory_client()
    deleted = await client.clear_session(SESSION_ID)
    print(f"\n✓ Sesión de prueba '{SESSION_ID}' {'eliminada' if deleted else 'no encontrada'}.")
    await client.close()


if __name__ == "__main__":
    asyncio.run(main())
