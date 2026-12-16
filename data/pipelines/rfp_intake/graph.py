"""
graph.py — LangGraph pipeline para RFP Intake.

Define el grafo de estados que orquesta el flujo completo:
  upload → convert → classify → extract_metadata → workers → synthesize → complete

Incluye nodos de decisión (conditional edges) para:
  - Rechazar si no es RFP válida
  - Omitir workers no requeridos
  - Flag PHI → needs_human_review
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Annotated, Any, Optional

from sqlmodel import Session, create_engine

from data.pipelines.rfp_intake.agents.classifier import classify_document
from data.pipelines.rfp_intake.agents.orchestrator import (
    run_intake_pipeline as run_pipeline,
)
from data.pipelines.rfp_intake.agents.synthesizer import synthesize_summary
from data.pipelines.rfp_intake.agents.workers import (
    run_clinical_worker,
    run_compliance_worker,
    run_revenue_worker,
)
from data.pipelines.rfp_intake.convert import pdf_to_markdown
from data.pipelines.rfp_intake.metrics import extract_metadata_from_markdown, extract_readability
from data.pipelines.rfp_intake.models import (
    ClientCountry,
    DepartmentId,
    DepartmentSection,
    RFPMetadata,
    Ticket,
    TicketStatus,
)

# Intentar importar LangGraph; fallback a dict si no está disponible
try:
    from langgraph.graph import END, StateGraph
    from langgraph.graph.state import CompiledStateGraph
    HAS_LANGGRAPH = True
except ImportError:
    HAS_LANGGRAPH = False


# ── Estado del Grafo ──────────────────────────

class PipelineState(dict):
    """
    Estado mutable del pipeline. Implementado como dict para
    compatibilidad con LangGraph.
    """
    ticket_id: str = ""
    pdf_path: str = ""
    markdown_text: str = ""
    classification: dict[str, Any] = {}
    readability: dict[str, Any] = {}
    metadata: dict[str, Any] = {}
    worker_results: dict[str, Any] = {}
    synthesis: dict[str, Any] = {}
    error: str = ""
    db_session: Any = None


# ── Nodos ─────────────────────────────────────

def node_convert(state: PipelineState) -> dict:
    """Convierte PDF a Markdown."""
    md_path = pdf_to_markdown(state["pdf_path"])
    with open(md_path, "r", encoding="utf-8") as f:
        state["markdown_text"] = f.read()
    return {"markdown_text": state["markdown_text"]}


def node_classify(state: PipelineState) -> dict:
    """Clasifica el documento."""
    classification = classify_document(state["markdown_text"])
    return {"classification": classification}


def node_extract_metrics(state: PipelineState) -> dict:
    """Extrae métricas de legibilidad."""
    readability = extract_readability(state["markdown_text"])
    raw_meta = extract_metadata_from_markdown(state["markdown_text"])
    return {
        "readability": readability,
        "metadata": raw_meta,
    }


def node_worker_revenue(state: PipelineState) -> dict:
    """Worker de Revenue."""
    currency = "GBP" if state["classification"].get("client_country", "US") == "UK" else "USD"
    result = run_revenue_worker(state["markdown_text"], currency)
    return {"worker_results": {"revenue": result}}


def node_worker_clinical(state: PipelineState) -> dict:
    """Worker de Clinical."""
    result = run_clinical_worker(state["markdown_text"])
    return {"worker_results": {"clinical": result}}


def node_worker_compliance(state: PipelineState) -> dict:
    """Worker de Compliance."""
    country = (
        ClientCountry.uk
        if state["classification"].get("client_country", "US") == "UK"
        else ClientCountry.us
    )
    result = run_compliance_worker(state["markdown_text"], country)
    return {"worker_results": {"compliance": result}}


def node_synthesize(state: PipelineState) -> dict:
    """Sintetiza resultados."""
    currency = "GBP" if state["classification"].get("client_country", "US") == "UK" else "USD"
    synthesis = synthesize_summary(
        state["markdown_text"],
        state.get("worker_results", {}),
        currency,
    )
    return {"synthesis": synthesis}


def node_persist(state: PipelineState) -> dict:
    """Persiste resultados en base de datos."""
    session: Session = state["db_session"]

    # Buscar o crear ticket
    statement = select(Ticket).where(Ticket.ticket_id == state["ticket_id"])
    ticket = session.exec(statement).first()

    if not ticket:
        return {"error": f"Ticket {state['ticket_id']} not found"}

    ticket.status = TicketStatus.intake_complete
    ticket.classification_result = (
        "accepted" if state["classification"].get("is_rfp") else "rejected"
    )
    ticket.classification_reason = state["classification"].get("reason", "")
    ticket.phi_detected = state["classification"].get("phi_detected", False)
    ticket.updated_at = datetime.now(timezone.utc)

    session.add(ticket)
    session.commit()

    return {"ticket_id": ticket.ticket_id}


# ── Aristas condicionales ─────────────────────

def should_proceed(state: PipelineState) -> str:
    """Decide si continuar o descartar basado en clasificación."""
    if not state["classification"].get("is_rfp", False):
        return "discard"
    return "process"


def which_workers(state: PipelineState) -> list[str]:
    """Determina qué workers ejecutar según los departamentos detectados."""
    depts = state["classification"].get("detected_departments", ["compliance"])
    nodes = []
    for dept in depts:
        if dept == "revenue":
            nodes.append("worker_revenue")
        elif dept == "clinical":
            nodes.append("worker_clinical")
        elif dept == "compliance":
            nodes.append("worker_compliance")
    return nodes


def check_phi(state: PipelineState) -> str:
    """Si se detecta PHI, el pipeline necesita revisión humana."""
    if state["classification"].get("phi_detected", False):
        return "needs_review"
    return "ok"


# ── Construcción del Grafo ────────────────────

def build_pipeline_graph() -> Any:
    """
    Construye el grafo LangGraph del pipeline.

    Returns:
        CompiledStateGraph o None si LangGraph no está disponible.
    """
    if not HAS_LANGGRAPH:
        return None

    graph = StateGraph(PipelineState)

    # Nodos
    graph.add_node("convert", node_convert)
    graph.add_node("classify", node_classify)
    graph.add_node("extract_metrics", node_extract_metrics)
    graph.add_node("worker_revenue", node_worker_revenue)
    graph.add_node("worker_clinical", node_worker_clinical)
    graph.add_node("worker_compliance", node_worker_compliance)
    graph.add_node("synthesize", node_synthesize)
    graph.add_node("persist", node_persist)
    graph.add_node("discard", lambda s: {
        "error": f"Discarded: {s['classification'].get('reason', 'Not an RFP')}"
    })
    graph.add_node("needs_human_review", lambda s: {
        "error": f"PHI detected in document. Needs human review."
    })

    # Aristas
    graph.set_entry_point("convert")
    graph.add_edge("convert", "classify")

    # Clasificación: aceptar o descartar
    graph.add_conditional_edges(
        "classify",
        should_proceed,
        {"discard": "discard", "process": "extract_metrics"},
    )

    # Métricas → Workers
    graph.add_edge("extract_metrics", "worker_revenue")
    graph.add_edge("extract_metrics", "worker_clinical")
    graph.add_edge("extract_metrics", "worker_compliance")

    # Workers → Síntesis
    graph.add_edge(["worker_revenue", "worker_clinical", "worker_compliance"], "synthesize")

    # Síntesis → verificar PHI
    graph.add_conditional_edges(
        "synthesize",
        check_phi,
        {"needs_review": "needs_human_review", "ok": "persist"},
    )

    # Terminales
    graph.add_edge("discard", END)
    graph.add_edge("needs_human_review", END)
    graph.add_edge("persist", END)

    return graph.compile()


def run_pipeline_graph(
    ticket_id: str,
    pdf_path: str,
    db_session: Session,
) -> dict[str, Any]:
    """
    Ejecuta el pipeline usando LangGraph (si disponible) o
    el orquestador directo como fallback.

    Args:
        ticket_id: ID del ticket a procesar.
        pdf_path: Ruta absoluta al PDF.
        db_session: Sesión SQLModel.

    Returns:
        Dict con resultado del pipeline.
    """
    graph = build_pipeline_graph()

    if graph is not None:
        # Usar LangGraph
        initial_state = PipelineState(
            ticket_id=ticket_id,
            pdf_path=pdf_path,
            markdown_text="",
            classification={},
            readability={},
            metadata={},
            worker_results={},
            synthesis={},
            error="",
            db_session=db_session,
        )

        result = graph.invoke(initial_state)
        return {
            "ticket_id": result.get("ticket_id", ticket_id),
            "status": "intake_complete" if not result.get("error") else "error",
            "classification": result.get("classification", {}),
            "worker_results": {
                dept: {"key_aspects_count": len(res.get("key_aspects", []))}
                for dept, res in result.get("worker_results", {}).items()
            },
            "synthesis": result.get("synthesis", {}).get("executive_summary", ""),
            "error": result.get("error", ""),
        }
    else:
        # Fallback al orquestador directo
        ticket = db_session.get(Ticket, ticket_id)
        if not ticket:
            return {"error": f"Ticket {ticket_id} not found"}

        return run_pipeline(ticket, db_session, pdf_path)