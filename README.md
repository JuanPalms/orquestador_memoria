# AGENTE_ORQUESTADOR_MEMORIA

Capa de **memoria conversacional de corto plazo** para el sistema multi-agente de Profuturo. Actua como punto de entrada del cliente, mantiene el historial de sesiones en Azure Cache for Redis y enriquece cada pregunta con el contexto de turnos anteriores antes de enviarla al AGENTE_SUPERVISOR.

## Grafo del agente

![Grafo del Orquestador de Memoria](docs/grafo_orquestador.png)

## Posicion en la arquitectura

```
                    ┌─────────────────┐
                    │     Cliente      │
                    └────────┬────────┘
                             │  POST /invoke {question, session_id}
                             ▼
               ┌──────────────────────────────┐
               │  AGENTE_ORQUESTADOR_MEMORIA  │  ◄── Este agente (puerto 8004)
               │  - Carga historial Redis     │
               │  - Enriquece pregunta        │
               │  - Despacha al supervisor    │
               │  - Guarda turno en Redis     │
               └──────────────┬───────────────┘
                              │  POST /invoke (pregunta enriquecida)
                              ▼
                    ┌─────────────────┐
                    │ AGENTE_SUPERVISOR│  (puerto 8001)
                    │  LLM Router     │
                    └────┬───────┬────┘
                         │       │
              route=rag  │       │  route=calculos
                         ▼       ▼
               ┌──────────┐  ┌──────────────┐
               │AGENTE_RAG│  │AGENTE_CALCULOS│
               │(puerto   │  │(puerto 8003)  │
               │ 8002)    │  │               │
               └──────────┘  └──────────────┘
```

**Sin este agente**, el sistema funciona pero no tiene memoria: cada pregunta se procesa de forma aislada. **Con este agente**, el usuario puede hacer preguntas que referencien turnos anteriores (por ejemplo: "cuanto es 2 por 5" → "y si sumamos 5" → responde correctamente 15).

## Como funciona la memoria

### Estructura de datos en Redis

```
Key  : session:{session_id}:history
Type : Redis List
TTL  : 7200 segundos (2 horas), se resetea en cada interaccion
Max  : 10 pares usuario/asistente (20 entradas)
```

Cada entrada es un `ConversationTurn` serializado como JSON:

```json
{
  "role": "user",
  "content": "cuanto es 2 por 5",
  "timestamp": "2026-02-24T01:16:18.525Z",
  "agent_used": null,
  "fuentes": [],
  "herramienta_usada": null,
  "resultado_herramienta": null
}
```

```json
{
  "role": "assistant",
  "content": "2 por 5 es igual a 10.",
  "timestamp": "2026-02-24T01:16:21.341Z",
  "agent_used": "calculos",
  "fuentes": [],
  "herramienta_usada": "calculator",
  "resultado_herramienta": "{\"operation\": \"multiply\", \"a\": 2, \"b\": 5, \"result\": 10}"
}
```

### Enriquecimiento de contexto

En el segundo turno de la sesion, la pregunta "y si sumamos 5" se transforma en:

```
Contexto de la conversacion anterior:
[Turno 1] Usuario: cuanto es 2 por 5
[Turno 1] Asistente: 2 por 5 es igual a 10. (Herramienta: calculator, Resultado: {"operation": "multiply", "a": 2, "b": 5, "result": 10})

Pregunta actual del usuario: y si sumamos 5
```

Esta pregunta enriquecida es lo que recibe el AGENTE_SUPERVISOR, permitiendo que los sub-agentes downstream interpreten correctamente la referencia al turno anterior.

## Flujo del grafo LangGraph

El grafo es **lineal** (sin condicionales). Cada nodo maneja sus propios errores de forma silenciosa para no interrumpir el flujo.

### 1. LOAD_HISTORY (`graph/nodes/load_history.py`)

- **Entrada**: `session_id` del estado
- **Accion**: `await client.get_history(session_id)` — lee toda la lista de Redis
- **Salida**: `conversation_history` (SessionHistory con los turnos previos)
- **Si falla**: retorna historial vacio, la pregunta se procesa sin contexto

### 2. ENRICH_CONTEXT (`graph/nodes/enrich_context.py`)

- **Entrada**: `question` + `conversation_history`
- **Accion**: si hay historial, llama `history.format_context_for_prompt()` y lo antepone a la pregunta
- **Salida**: `enriched_question` (texto con contexto + pregunta actual)
- **Si no hay historial**: retorna la pregunta original sin modificar

### 3. DISPATCH (`graph/nodes/dispatch.py`)

- **Entrada**: `enriched_question` + `session_id`
- **Accion**: `httpx.Client` POST a `{SUPERVISOR_URL}/invoke` con la pregunta enriquecida
- **Salida**: `supervisor_response` (dict con respuesta, agente_usado, fuentes, etc.)
- **Si falla**: escribe error en el estado con mensaje descriptivo (timeout, HTTP error, etc.)

### 4. FORMAT_RESPONSE (`graph/nodes/format_response.py`)

- **Entrada**: `supervisor_response`
- **Accion**: extrae y normaliza los campos `respuesta`, `agente_usado`, `fuentes`, `herramienta_usada`, `resultado_herramienta`
- **Salida**: campos normalizados en el estado
- **Si hubo error**: retorna mensaje de error generico

### 5. SAVE_HISTORY (`graph/nodes/save_history.py`)

- **Entrada**: `question` (original, sin contexto) + campos de respuesta
- **Accion**: `await client.save_turn(...)` — agrega par usuario/asistente a la lista en Redis, aplica `LTRIM` para mantener el maximo de turnos, y resetea el TTL
- **Salida**: nada (no modifica el estado)
- **Si hubo error del supervisor**: no guarda nada (para no contaminar el historial)
- **Si Redis falla**: log de error, continua sin interrumpir la respuesta

## Estado del grafo (TypedDict)

```python
class OrchestratorState(TypedDict):
    # Input
    question: str               # Pregunta original del usuario
    session_id: str             # Identificador de sesion

    # Memoria
    conversation_history: SessionHistory  # Historial cargado de Redis

    # Enriquecimiento
    enriched_question: str      # Pregunta + contexto de historial

    # Respuesta del supervisor
    supervisor_response: dict   # Payload raw del supervisor

    # Campos normalizados
    respuesta: str
    agente_usado: str
    fuentes: list[str]
    herramienta_usada: str
    resultado_herramienta: str

    # Control de flujo
    error: str | None
```

## Estructura del proyecto

```
AGENTE_ORQUESTADOR_MEMORIA/
├── api/
│   ├── __init__.py
│   └── main.py                  # FastAPI: /health, POST /invoke, GET/DELETE /sessions
├── graph/
│   ├── __init__.py
│   ├── consts.py                # Nombres de nodos: LOAD_HISTORY, ENRICH_CONTEXT, etc.
│   ├── state.py                 # OrchestratorState (TypedDict)
│   ├── graph.py                 # StateGraph lineal, instancia compilada
│   └── nodes/
│       ├── __init__.py
│       ├── load_history.py      # async — carga historial desde Redis
│       ├── enrich_context.py    # sync  — inyecta contexto en la pregunta
│       ├── dispatch.py          # sync  — POST al supervisor via httpx
│       ├── format_response.py   # sync  — normaliza respuesta
│       └── save_history.py      # async — persiste turno en Redis
├── memory/
│   ├── __init__.py
│   ├── conversation.py          # Modelos Pydantic: ConversationTurn, SessionHistory
│   └── redis_client.py          # RedisMemoryClient (singleton async)
├── docs/
│   └── grafo_orquestador.png    # Diagrama visual del grafo
├── main.py                      # Script de prueba standalone (multi-turno)
├── Dockerfile                   # python:3.10-slim + gcc + curl
├── docker-compose.yml           # Servicio standalone, red profuturo-network
├── deployment_cli.sh            # Deploy a Azure Container Apps
├── requirements.txt
├── CLAUDE.md
├── .env
├── .dockerignore
└── .gitignore
```

## API

### GET /health

```json
{"status": "ok"}
```

### POST /invoke

Punto de entrada principal. Procesa una pregunta dentro de una sesion con memoria.

**Request:**

```json
{
  "question": "cuanto es 2 por 5",
  "session_id": "mi-sesion-001"
}
```

Si no se proporciona `session_id`, se genera uno automaticamente (UUID).

**Response:**

```json
{
  "pregunta": "cuanto es 2 por 5",
  "session_id": "mi-sesion-001",
  "respuesta": "2 por 5 es igual a 10.",
  "agente_usado": "calculos",
  "fuentes": [],
  "herramienta_usada": "calculator",
  "resultado_herramienta": "{\"operation\": \"multiply\", \"a\": 2, \"b\": 5, \"result\": 10}",
  "turnos_en_sesion": 1
}
```

### GET /sessions/{session_id}/history

Retorna el historial completo de una sesion desde Redis.

**Response:**

```json
{
  "session_id": "mi-sesion-001",
  "turnos": [
    {"role": "user", "content": "cuanto es 2 por 5", "timestamp": "...", ...},
    {"role": "assistant", "content": "2 por 5 es igual a 10.", "agent_used": "calculos", ...}
  ],
  "ttl_seconds": 7150
}
```

### DELETE /sessions/{session_id}

Elimina el historial de una sesion. Retorna 404 si la sesion no existe.

```json
{"message": "Sesion 'mi-sesion-001' eliminada correctamente."}
```

## Stack tecnologico

| Componente | Tecnologia |
|---|---|
| Framework de agente | LangGraph 0.2.73 (StateGraph) |
| API | FastAPI 0.115 + Uvicorn |
| Memoria | Azure Cache for Redis (SSL, puerto 6380) |
| Cliente Redis | redis-py 5.2 (async, hiredis) |
| Cliente HTTP | httpx 0.28 (sincrono, para llamadas al supervisor) |
| Modelos | Pydantic 2.10 |
| Contenedor | Docker (python:3.10-slim) |
| Despliegue | Azure Container Apps + ACR `crprofuturo` |

## Variables de entorno

| Variable | Descripcion | Default |
|---|---|---|
| `REDIS_HOST` | Hostname de Azure Cache for Redis | — |
| `REDIS_PORT` | Puerto de Redis | `6380` |
| `REDIS_PASSWORD` | Access key de Redis | — |
| `REDIS_SSL` | Usar SSL para la conexion | `true` |
| `SESSION_TTL_SECONDS` | Tiempo de vida de sesion en segundos | `7200` |
| `MAX_HISTORY_TURNS` | Maximo de pares usuario/asistente a inyectar | `10` |
| `SUPERVISOR_URL` | URL base del AGENTE_SUPERVISOR | `http://supervisor-agent:8000` |
| `SUB_AGENT_TIMEOUT_SECONDS` | Timeout HTTP para llamadas al supervisor | `120` |
| `LANGSMITH_TRACING` | Habilitar tracing en LangSmith | `false` |
| `LANGSMITH_API_KEY` | API key de LangSmith | — |
| `LANGSMITH_PROJECT` | Nombre del proyecto en LangSmith | `Orchestrator-Memory-Agent-Profuturo` |

## Ejecucion

### Docker Compose (local)

Requiere que el AGENTE_SUPERVISOR este corriendo en la red `profuturo-network`.

```bash
# Crear red si no existe
docker network create profuturo-network

# Levantar servicio
docker compose up -d --build
# Disponible en http://localhost:8004

# Ver logs
docker compose logs -f memory-orchestrator

# Detener
docker compose down
```

### Azure Container Apps

```bash
# Requiere: az CLI autenticado, Docker con acceso al ACR
chmod +x deployment_cli.sh
./deployment_cli.sh
```

El script:
1. Obtiene el FQDN del AGENTE_SUPERVISOR ya desplegado
2. Construye la imagen y la sube a ACR (`crprofuturo`)
3. Crea o actualiza el Container App (`agente-orquestador-memoria`)
4. Muestra la URL publica y un comando curl de prueba

### Script standalone (prueba local)

```bash
# Requiere: Redis accesible + AGENTE_SUPERVISOR corriendo
pip install -r requirements.txt
python main.py
```

Ejecuta una conversacion multi-turno de prueba (calculo, referencia contextual, RAG) y muestra el historial final.

## Patron async/sync en nodos

Los nodos del grafo usan un **patron mixto**:

- **`load_history`** y **`save_history`**: son `async def` porque interactuan con Redis (cliente async). Se ejecutan con `await` cuando el grafo se invoca con `ainvoke()`.
- **`enrich_context`**, **`dispatch`**, **`format_response`**: son `def` (sincronos). LangGraph los ejecuta en un thread pool automaticamente dentro de `ainvoke()`.

El endpoint FastAPI usa `await orchestrator_graph.ainvoke(initial_state)` para que todo corra dentro del mismo event loop de asyncio sin conflictos.

> **Nota importante**: el uso de `asyncio.get_event_loop().run_until_complete()` dentro de nodos sincronos causa `RuntimeError: this event loop is already running` cuando se ejecuta desde un contexto async como FastAPI. Por eso los nodos que interactuan con Redis deben ser `async def`.

## Redis: manejo de errores

La estrategia es **falla silenciosa** para no interrumpir la respuesta al usuario:

- Si Redis esta caido al cargar historial → se procesa la pregunta sin contexto
- Si Redis esta caido al guardar turno → se pierde ese turno pero el usuario recibe su respuesta
- Si Redis esta caido al iniciar la app → log de warning, la app arranca igual

Los logs de error siempre se registran en formato JSON estructurado para diagnostico.

## Modelo de datos: ConversationTurn

```python
class ConversationTurn(BaseModel):
    role: Literal["user", "assistant"]
    content: str
    timestamp: str  # ISO 8601 UTC

    # Solo para role="assistant"
    agent_used: str | None       # "calculos", "rag", "ninguno"
    fuentes: list[str]           # Fuentes citadas (RAG)
    herramienta_usada: str | None  # "calculator", etc.
    resultado_herramienta: str | None  # JSON del resultado
```

Los turnos del asistente incluyen metadatos del agente que respondio, permitiendo que el enriquecimiento de contexto incluya informacion como _"(Herramienta: calculator, Resultado: {\"operation\": \"multiply\", ...})"_ para que el LLM downstream entienda el contexto completo.

## RedisMemoryClient (singleton)

```python
from memory.redis_client import get_memory_client

client = get_memory_client()  # Siempre retorna la misma instancia

await client.get_history(session_id)   # SessionHistory
await client.save_turn(session_id, user_msg, assistant_msg, ...)
await client.clear_session(session_id) # bool
await client.ping()                    # bool
await client.get_ttl(session_id)       # int
await client.close()                   # Cleanup
```

## Despliegue en Azure

| Recurso | Nombre |
|---|---|
| Resource Group | `rg-profuturo` |
| Container Apps Environment | `aca-env-profuturo` |
| Container Registry | `crprofuturo` |
| Container App | `agente-orquestador-memoria` |
| Azure Cache for Redis | `redis-profuturo.redis.cache.windows.net` |
| Region | East US 2 |
| CPU / Memoria | 0.5 vCPU / 1 GiB |
| Replicas | 1-3 (auto-scaling) |
