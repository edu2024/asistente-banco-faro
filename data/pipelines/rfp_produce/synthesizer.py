"""
synthesizer.py — Sintetizador final de documento (Parte 3).

Genera el documento final consolidado a partir de las secciones
aprobadas por cada departamento.

REGLAS:
  - Solo se ejecuta cuando TODOS los departamentos tienen status 'approved'.
  - NUNCA se ejecuta si hay PHI detectada (phi-detected).
  - Concatena las secciones aprobadas con metadatos de aprobación.
  - El formato del documento final es Markdown.
"""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Any

from data.pipelines.rfp_produce.models import (
    CONFLICT_ARBITERS,
    CONFLICT_RULES,
    DepartmentApprovalStatus,
    ProduceState,
    TicketProduceStatus,
    TraceEntry,
)

logger = logging.getLogger(__name__)

# ── Template del documento final ──────────────

FINAL_DOCUMENT_TEMPLATE = """# HealthCore RFP Response — {ticket_id}

**Client Country:** {client_country}
**Currency:** {currency}
**Generated:** {generated_at}
**Status:** {status}

---

## 1. Revenue — Financial Terms
*Approved by: {revenue_approver}*
*Approved at: {revenue_approved_at}*

{revenue_content}

---

## 2. Clinical Operations — Clinical Feasibility
*Approved by: {clinical_approver}*
*Approved at: {clinical_approved_at}*

{clinical_content}

---

## 3. Compliance — Regulatory Review
*Approved by: {compliance_approver}*
*Approved at: {compliance_approved_at}*

{compliance_content}

---

## 4. Arbitration Summary

{arbitration_summary}

---

## 5. Traceability

{arbitration_trace}

---

*Document generated automatically by HealthCore Digital RFP Pipeline.*
"""


def _format_arbitration_summary(state: ProduceState) -> str:
    """Formatea el resumen de arbitraje como Markdown."""
    if not state.arbitration_results:
        return "No conflicts detected."

    lines = ["| Conflict | Arbiter | Resolution |", "|----------|---------|------------|"]
    for ar in state.arbitration_results:
        lines.append(f"| {ar.conflict_id} | {ar.arbiter} | {ar.resolution} |")

    return "\n".join(lines)


def _format_trace_summary(state: ProduceState) -> str:
    """Formatea la traza como Markdown."""
    lines = [
        "| # | Agent | Input | Output | Timestamp |",
        "|---|-------|-------|--------|-----------|",
    ]
    for i, t in enumerate(state.trace, 1):
        lines.append(f"| {i} | {t.agent} | {t.input_ref} | {t.output_ref} | {t.timestamp} |")
    return "\n".join(lines)


def can_synthesize(state: ProduceState) -> tuple[bool, str]:
    """Verifica si se puede generar el documento final.

    Returns:
        (can_proceed, reason) donde reason explica por qué no.
    """
    # Verificar PHI (flag booleano estructurado)
    if state.phi_detected_any:
        return False, (
            "HARD STOP: PHI detected (phi_detected_any=True). "
            "Synthesizer must not run. Content must be redacted."
        )

    # Verificar PHI en evaluaciones
    for dept, eval_data in state.department_evaluations.items():
        if eval_data.get("compliance", {}).get("contains_phi", False):
            return False, (
                f"HARD STOP: PHI detected in department '{dept}'. "
                "Synthesizer must not run. Content must be redacted."
            )

    # Verificar hard stop por error previo
    if "HARD STOP: PHI detected" in state.error_message:
        return False, state.error_message

    # Verificar que todos los departamentos estén aprobados
    if not state.departments:
        return False, "No departments in state."

    all_approved = all(
        s == DepartmentApprovalStatus.approved
        for s in state.departments.values()
    )

    if not all_approved:
        pending = [
            d for d, s in state.departments.items()
            if s != DepartmentApprovalStatus.approved
        ]
        return False, (
            f"Cannot synthesize: departments not approved: {pending}. "
            "All departments must be approved before generating final document."
        )

    return True, "Ready to synthesize."


def synthesize_final_document(state: ProduceState) -> ProduceState:
    """Genera el documento final consolidado.

    Args:
        state: Estado del grafo con todos los departamentos aprobados.

    Returns:
        ProduceState actualizado con el documento final en state.final_document.
    """
    can_proceed, reason = can_synthesize(state)
    if not can_proceed:
        logger.warning(
            "Synthesizer blocked for ticket=%s: %s",
            state.ticket_id, reason,
        )
        state.error_message = reason
        state.status = TicketProduceStatus.needs_revision.value

        trace = TraceEntry(
            agent="synthesizer",
            input_ref="can_synthesize:false",
            output_ref=f"blocked:{reason[:100]}",
            timestamp=datetime.now(timezone.utc).isoformat(),
            metadata={"blocked": True, "reason": reason},
        )
        state.trace.append(trace)
        return state

    # Recolectar contenidos
    revenue_content = state.department_drafts.get("revenue", "*No content provided*")
    clinical_content = state.department_drafts.get("clinical", "*No content provided*")
    compliance_content = state.department_drafts.get("compliance", "*No content provided*")

    # Timestamps de aprobación (usar timestamps de traza)
    now = datetime.now(timezone.utc)

    # Construir documento
    document = FINAL_DOCUMENT_TEMPLATE.format(
        ticket_id=state.ticket_id,
        client_country=state.client_country,
        currency=state.currency,
        generated_at=now.isoformat(),
        status="APPROVED",
        revenue_approver=CONFLICT_ARBITERS.get("revenue", "Tom Callahan"),
        revenue_approved_at=now.isoformat(),
        revenue_content=revenue_content,
        clinical_approver=CONFLICT_ARBITERS.get("clinical", "Dr. Marcus Reid"),
        clinical_approved_at=now.isoformat(),
        clinical_content=clinical_content,
        compliance_approver=CONFLICT_ARBITERS.get("compliance", "Claire Whitfield"),
        compliance_approved_at=now.isoformat(),
        compliance_content=compliance_content,
        arbitration_summary=_format_arbitration_summary(state),
        arbitration_trace=_format_trace_summary(state),
    )

    state.final_document = document
    state.status = TicketProduceStatus.done.value

    # Registrar en trazabilidad
    trace = TraceEntry(
        agent="synthesizer",
        input_ref="synthesize:all_approved",
        output_ref="final_document:generated",
        timestamp=now.isoformat(),
        metadata={
            "char_count": len(document),
            "sections": ["revenue", "clinical", "compliance"],
        },
    )
    state.trace.append(trace)

    logger.info(
        "Final document generated for ticket=%s chars=%d",
        state.ticket_id, len(document),
    )

    return state


def synthesizer_node(state: ProduceState) -> ProduceState:
    """Nodo del sintetizador para el grafo.

    Args:
        state: Estado actual del grafo.

    Returns:
        ProduceState actualizado con el documento final (o bloqueado).
    """
    state.status = TicketProduceStatus.producing.value
    return synthesize_final_document(state)