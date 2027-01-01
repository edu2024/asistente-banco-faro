"""
trace.py — Trazabilidad por nodo para la Parte 3.

Cada ejecución de nodo (approval, arbitration, synthesizer) queda
registrada con:
  - agent: nombre del nodo/agente
  - input_ref: referencia al input (descripción o ID)
  - output_ref: referencia al output (descripción o ID)
  - timestamp: timestamp ISO de la ejecución
  - metadata: datos adicionales según el contexto

La traza se acumula en ProduceState.trace como lista de TraceEntry.
"""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Any, Callable

from data.pipelines.rfp_produce.models import (
    ProduceState,
    TraceEntry,
)

logger = logging.getLogger(__name__)


def record_trace(
    state: ProduceState,
    agent: str,
    input_ref: str,
    output_ref: str,
    metadata: dict[str, Any] | None = None,
) -> ProduceState:
    """Registra una entrada de trazabilidad en el estado.

    Args:
        state: Estado actual del grafo (se modifica in-place).
        agent: Nombre del agente/nodo.
        input_ref: Referencia al input.
        output_ref: Referencia al output.
        metadata: Datos adicionales.

    Returns:
        ProduceState actualizado (misma instancia, modificada in-place).
    """
    entry = TraceEntry(
        agent=agent,
        input_ref=input_ref,
        output_ref=output_ref,
        timestamp=datetime.now(timezone.utc).isoformat(),
        metadata=metadata or {},
    )
    state.trace.append(entry)

    logger.debug(
        "Trace: agent=%s input=%s output=%s",
        agent, input_ref, output_ref,
    )

    return state


def get_trace_by_agent(state: ProduceState, agent: str) -> list[TraceEntry]:
    """Filtra entradas de trazabilidad por agente."""
    return [t for t in state.trace if t.agent == agent]


def get_trace_by_department(state: ProduceState, department: str) -> list[TraceEntry]:
    """Filtra entradas de trazabilidad por departamento (en metadata)."""
    return [
        t for t in state.trace
        if t.metadata.get("department") == department
    ]


def trace_to_markdown(state: ProduceState) -> str:
    """Convierte la traza a formato Markdown legible."""
    lines = [
        f"# Traceability — Ticket {state.ticket_id}",
        "",
        f"**Status:** {state.status}",
        f"**Iterations:** {state.iteration_count}",
        f"**Total entries:** {len(state.trace)}",
        "",
        "## Execution Log",
        "",
        "| # | Agent | Input | Output | Timestamp | Metadata |",
        "|---|-------|-------|--------|-----------|----------|",
    ]

    for i, entry in enumerate(state.trace, 1):
        meta_str = "; ".join(
            f"{k}={v}" for k, v in entry.metadata.items()
        ) if entry.metadata else ""
        lines.append(
            f"| {i} | {entry.agent} | {entry.input_ref} "
            f"| {entry.output_ref} | {entry.timestamp} | {meta_str} |"
        )

    lines.append("")
    return "\n".join(lines)


def summarize_trace(state: ProduceState) -> dict[str, Any]:
    """Genera un resumen de la traza como dict."""
    agents = set(t.agent for t in state.trace)
    departments_involved = set(
        t.metadata.get("department") for t in state.trace
        if t.metadata.get("department")
    )

    return {
        "ticket_id": state.ticket_id,
        "total_entries": len(state.trace),
        "agents": sorted(agents),
        "departments_involved": sorted(departments_involved),
        "iteration_count": state.iteration_count,
        "final_status": state.status,
        "has_arbitration": any(
            t.agent == "arbitration" for t in state.trace
        ),
        "has_approvals": any(
            t.agent == "approval" for t in state.trace
        ),
    }


# ── Decorador para traza automática ───────────

def traced(agent_name: str):
    """Decorador que registra automáticamente la traza de una función.

    La función decorada debe recibir ProduceState como primer argumento
    y retornar ProduceState.

    Uso:
        @traced("my_agent")
        def my_node(state: ProduceState) -> ProduceState:
            ...
    """
    def decorator(func: Callable) -> Callable:
        def wrapper(state: ProduceState, *args, **kwargs) -> ProduceState:
            input_ref = f"{func.__name__}:call"
            result = func(state, *args, **kwargs)
            output_ref = f"{func.__name__}:done"
            record_trace(
                state=result,
                agent=agent_name,
                input_ref=input_ref,
                output_ref=output_ref,
            )
            return result
        return wrapper
    return decorator