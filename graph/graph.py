from langgraph.graph import END, StateGraph

from graph.consts import (
    DISPATCH,
    ENRICH_CONTEXT,
    FORMAT_RESPONSE,
    LOAD_HISTORY,
    SAVE_HISTORY,
)
from graph.nodes.dispatch import dispatch
from graph.nodes.enrich_context import enrich_context
from graph.nodes.format_response import format_response
from graph.nodes.load_history import load_history
from graph.nodes.save_history import save_history
from graph.state import OrchestratorState


def build_graph():
    """
    Construye y compila el grafo de orquestación de memoria.

    Flujo:
        LOAD_HISTORY → ENRICH_CONTEXT → DISPATCH → FORMAT_RESPONSE → SAVE_HISTORY → END

    Notas:
        - SAVE_HISTORY se ejecuta después de FORMAT_RESPONSE para guardar la respuesta
          ya normalizada, pero antes de END para no perder datos si el grafo se interrumpe.
        - El grafo es lineal (sin condicionales) — el manejo de errores se realiza
          dentro de cada nodo de forma silenciosa para preservar el flujo.
    """
    workflow = StateGraph(OrchestratorState)

    workflow.add_node(LOAD_HISTORY, load_history)
    workflow.add_node(ENRICH_CONTEXT, enrich_context)
    workflow.add_node(DISPATCH, dispatch)
    workflow.add_node(FORMAT_RESPONSE, format_response)
    workflow.add_node(SAVE_HISTORY, save_history)

    workflow.set_entry_point(LOAD_HISTORY)

    workflow.add_edge(LOAD_HISTORY, ENRICH_CONTEXT)
    workflow.add_edge(ENRICH_CONTEXT, DISPATCH)
    workflow.add_edge(DISPATCH, FORMAT_RESPONSE)
    workflow.add_edge(FORMAT_RESPONSE, SAVE_HISTORY)
    workflow.add_edge(SAVE_HISTORY, END)

    return workflow.compile()


# Instancia compilada reutilizable
orchestrator_graph = build_graph()
