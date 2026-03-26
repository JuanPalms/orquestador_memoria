from __future__ import annotations

import json
import logging
import os
from typing import Any

import redis.asyncio as aioredis
from redis.asyncio import Redis

from memory.conversation import ConversationTurn, SessionHistory

logger = logging.getLogger(__name__)


def _build_redis_client() -> Redis:
    """Construye el cliente Redis con configuración para Azure Managed Redis.

    Azure Managed Redis usa puerto 10000 (SSL) y hostname *.redis.azure.net,
    a diferencia de Azure Cache for Redis que usaba puerto 6380 y *.redis.cache.windows.net.
    El valor se puede sobreescribir con la variable de entorno REDIS_PORT.
    """
    host = os.getenv("REDIS_HOST", "localhost")
    port = int(os.getenv("REDIS_PORT", "10000"))   # Azure Managed Redis: 10000
    password = os.getenv("REDIS_PASSWORD", "")
    ssl = os.getenv("REDIS_SSL", "true").lower() == "true"

    return aioredis.Redis(
        host=host,
        port=port,
        password=password if password else None,
        ssl=ssl,
        ssl_cert_reqs=None,          # Azure usa certificados de CA pública
        decode_responses=True,
        socket_connect_timeout=5,
        socket_timeout=5,
        retry_on_timeout=True,
    )


class RedisMemoryClient:
    """
    Cliente de memoria de corto plazo usando Azure Cache for Redis.

    Estructura de datos:
        Key  : session:{session_id}:history
        Type : Redis List — cada elemento es un ConversationTurn serializado como JSON
        TTL  : SESSION_TTL_SECONDS (default 7200 = 2 horas), se resetea en cada turno
    """

    def __init__(self) -> None:
        self._client: Redis = _build_redis_client()
        self._ttl: int = int(os.getenv("SESSION_TTL_SECONDS", "7200"))
        self._max_turns: int = int(os.getenv("MAX_HISTORY_TURNS", "10"))

    def _key(self, session_id: str) -> str:
        return f"session:{session_id}:history"

    async def ping(self) -> bool:
        """Verifica conectividad con Redis. Retorna True si exitoso."""
        try:
            await self._client.ping()
            return True
        except Exception as exc:
            logger.error("Redis ping failed: %s", exc)
            return False

    async def get_history(self, session_id: str) -> SessionHistory:
        """
        Lee el historial completo de la sesión desde Redis.
        Retorna un SessionHistory vacío si la sesión no existe.
        """
        key = self._key(session_id)
        try:
            raw_turns: list[str] = await self._client.lrange(key, 0, -1)
            ttl = await self._client.ttl(key)

            turns = []
            for raw in raw_turns:
                data: dict[str, Any] = json.loads(raw)
                turns.append(ConversationTurn(**data))

            return SessionHistory(session_id=session_id, turns=turns, ttl_seconds=ttl if ttl > 0 else None)
        except Exception as exc:
            logger.error("Error loading session history [%s]: %s", session_id, exc)
            return SessionHistory(session_id=session_id)

    async def save_turn(
        self,
        session_id: str,
        user_message: str,
        assistant_message: str,
        agent_used: str | None = None,
        fuentes: list[str] | None = None,
        herramienta_usada: str | None = None,
        resultado_herramienta: str | None = None,
    ) -> None:
        """
        Agrega un par usuario/asistente al historial de la sesión.
        Mantiene como máximo MAX_HISTORY_TURNS*2 entradas.
        Resetea el TTL de la sesión.
        """
        key = self._key(session_id)
        try:
            user_turn = ConversationTurn.from_user(user_message)
            assistant_turn = ConversationTurn.from_assistant(
                content=assistant_message,
                agent_used=agent_used,
                fuentes=fuentes or [],
                herramienta_usada=herramienta_usada,
                resultado_herramienta=resultado_herramienta,
            )

            pipe = self._client.pipeline()
            pipe.rpush(key, user_turn.model_dump_json())
            pipe.rpush(key, assistant_turn.model_dump_json())
            # Conservar solo los últimos MAX_HISTORY_TURNS pares (× 2 elementos)
            pipe.ltrim(key, -(self._max_turns * 2), -1)
            # Resetear TTL en cada interacción
            pipe.expire(key, self._ttl)
            await pipe.execute()

            logger.debug("Session [%s] updated. TTL reset to %ds.", session_id, self._ttl)
        except Exception as exc:
            logger.error("Error saving turn for session [%s]: %s", session_id, exc)

    async def clear_session(self, session_id: str) -> bool:
        """Elimina el historial completo de una sesión. Retorna True si existía."""
        key = self._key(session_id)
        try:
            deleted = await self._client.delete(key)
            return deleted > 0
        except Exception as exc:
            logger.error("Error clearing session [%s]: %s", session_id, exc)
            return False

    async def get_ttl(self, session_id: str) -> int:
        """Retorna el TTL restante en segundos. -2 si la clave no existe."""
        try:
            return await self._client.ttl(self._key(session_id))
        except Exception:
            return -2

    async def close(self) -> None:
        """Cierra la conexión con Redis."""
        await self._client.aclose()


# Singleton para reutilizar a través de la aplicación
_memory_client: RedisMemoryClient | None = None


def get_memory_client() -> RedisMemoryClient:
    global _memory_client
    if _memory_client is None:
        _memory_client = RedisMemoryClient()
    return _memory_client
