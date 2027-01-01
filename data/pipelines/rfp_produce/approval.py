"""
approval.py — Interrupt/Resume para la aprobación departamental de la Parte 3.

Cada departamento (revenue, clinical, compliance) requiere aprobación
humana explícita. El flujo se interrumpe (interrupt) emitiendo un
InterruptPayload, y se reanuda (resume) cuando el humano envía un
ResumePayload vía API.

Reglas de negocio:
  - Si un departamento se interrumpió, no se puede interrumpir de nuevo
    hasta que se resuelva (previene interrupt stacking).
  - El resume debe validar que el department coincida con el interrupt activo.
  - Si decision=changes_requested, el departamento vuelve a pending
    y se incrementa iteration_count.
  - Si se excede MAX_PRODUCE_ITERATIONS, se fuerza rejected.
"""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Any

from data.pipelines.rfp_produce.checkpointer import (
    ProduceCheckpointer,
    get_checkpointer,
)
from data.pipelines.rfp_produce.models import (
    MAX_PRODUCE_ITERATIONS,
    DepartmentApprovalStatus,
    InterruptPayload,
    ProduceState,
    ResumePayload,
    TicketProduceStatus,
    TraceEntry,
)

logger = logging.getLogger(__name__)


def interrupt_department(
    state: ProduceState,
    department: str,
    *,
    checkpointer: ProduceCheckpointer | None = None,
) -> ProduceState:
    """Interrumpe el flujo para un departamento, emitiendo un InterruptPayload.

    El interrupt se almacena en:
      1. state.active_interrupt (departamento actual)
      2. state.interrupted_depts (lista histórica)
      3. Checkpointer SQLite (persistencia durable)

    Args:
        state: Estado actual del grafo.
        department: ID del departamento a interrumpir.
        checkpointer: Checkpointer opcional (si se quiere persistir).

    Returns:
        ProduceState actualizado con el interrupt.
    """
    if department not in state.departments:
        raise ValueError(
            f"Department '{department}' not found in state. "
            f"Available: {list(state.departments.keys())}"
        )

    if state.active_interrupt is not None:
        raise RuntimeError(
            f"Cannot interrupt {department}: "
            f"department '{state.active_interrupt}' is already active. "
            "Resolve it first."
        )

    if state.departments[department] != DepartmentApprovalStatus.pending:
        logger.warning(
            "Department=%s already has status=%s, skipping interrupt",
            department, state.departments[department].value,
        )
        return state

    # Marcar interrupt
    state.active_interrupt = department
    state.interrupted_depts.append(department)
    state.status = TicketProduceStatus.waiting_for_approval.value

    # Registrar en trazabilidad
    trace = TraceEntry(
        agent="approval",
        input_ref=f"interrupt:{department}",
        output_ref=f"waiting_for_approval:{department}",
        timestamp=datetime.now(timezone.utc).isoformat(),
        metadata={
            "department": department,
            "draft_preview": state.department_drafts.get(department, "")[:200],
        },
    )
    state.trace.append(trace)

    # Persistir en checkpointer si se proporciona
    if checkpointer:
        thread_id = checkpointer.branch_thread_id(
            state.ticket_id, department
        )
        checkpointer.save(thread_id, state)

    logger.info(
        "Interrupt fired for department=%s ticket=%s",
        department, state.ticket_id,
    )

    return state


def resume_department(
    state: ProduceState,
    resume: ResumePayload,
    *,
    checkpointer: ProduceCheckpointer | None = None,
) -> ProduceState:
    """Reanuda el flujo tras una decisión humana.

    Reglas de negocio:
      - approved:       Marca el departamento como aprobado.
                        Si todos aprueban → producing (synthesizer listo).
      - rejected:       Marca como rejected → el ticket se descarta (discarded).
                        Un rechazo es permanente.
      - changes_requested:
                        Marca como changes_requested, incrementa iteration_count.
                        Si iteration < MAX → vuelve a pending para re-generar.
                        Si iteration >= MAX → force rejected → discarded.
                        El orquestador debe re-ejecutar el generador-evaluador
                        de la Parte 2 para este departamento.

    Args:
        state: Estado actual del grafo.
        resume: Decisión humana (ResumePayload).
        checkpointer: Checkpointer opcional para persistir.

    Returns:
        ProduceState actualizado tras la decisión.
    """
    # Validaciones
    if state.active_interrupt is None:
        raise RuntimeError(
            "No active interrupt to resume. "
            "Call interrupt_department first."
        )

    if resume.department != state.active_interrupt:
        raise ValueError(
            f"Resume department '{resume.department}' does not match "
            f"active interrupt '{state.active_interrupt}'"
        )

    if resume.department not in state.departments:
        raise ValueError(
            f"Department '{resume.department}' not found in state."
        )

    state.approval_comments[resume.department] = resume.comment

    # Normalizar decision a enum si es string
    decision: DepartmentApprovalStatus = (
        DepartmentApprovalStatus(resume.decision)
        if isinstance(resume.decision, str)
        else resume.decision
    )
    resume.decision = decision

    # ── Manejar según decisión ────────────────

    if decision == DepartmentApprovalStatus.rejected:
        # Rechazo permanente → ticket descartado
        state.departments[resume.department] = DepartmentApprovalStatus.rejected
        state.status = TicketProduceStatus.discarded.value
        logger.warning(
            "Ticket=%s rejected by department=%s actor=%s. Discarded.",
            state.ticket_id, resume.department, resume.actor,
        )

    elif decision == DepartmentApprovalStatus.changes_requested:
        state.requested_changes[resume.department] = resume.requested_changes
        state.iteration_count += 1

        if state.iteration_count >= MAX_PRODUCE_ITERATIONS:
            # Límite excedido → force rejected → discarded
            logger.warning(
                "Max iterations (%d) reached for department=%s ticket=%s. "
                "Forcing rejected → discarded.",
                MAX_PRODUCE_ITERATIONS, resume.department, state.ticket_id,
            )
            state.departments[resume.department] = DepartmentApprovalStatus.rejected
            state.status = TicketProduceStatus.discarded.value
        else:
            # Vuelve a pending: el orquestador debe re-ejecutar el generador
            state.departments[resume.department] = DepartmentApprovalStatus.pending
            state.status = TicketProduceStatus.needs_revision.value

    elif decision == DepartmentApprovalStatus.approved:
        state.departments[resume.department] = DepartmentApprovalStatus.approved

        # Verificar estado global
        all_approved = all(
            s == DepartmentApprovalStatus.approved
            for s in state.departments.values()
        )
        all_decided = all(
            s in (DepartmentApprovalStatus.approved, DepartmentApprovalStatus.rejected)
            for s in state.departments.values()
        )

        if all_approved:
            state.status = TicketProduceStatus.producing.value
        elif all_decided:
            state.status = TicketProduceStatus.partially_approved.value
        else:
            state.status = TicketProduceStatus.waiting_for_approval.value

    # ── Limpiar interrupt activo ──────────────
    state.active_interrupt = None

    # ── Trazabilidad ──────────────────────────
    trace = TraceEntry(
        agent="approval",
        input_ref=f"resume:{resume.department}",
        output_ref=f"decision:{decision.value}",
        timestamp=datetime.now(timezone.utc).isoformat(),
        metadata={
            "department": resume.department,
            "actor": resume.actor,
            "decision": decision.value,
            "comment": resume.comment,
            "iteration": state.iteration_count,
        },
    )
    state.trace.append(trace)

    # Persistir
    if checkpointer:
        thread_id = checkpointer.global_thread_id(state.ticket_id)
        checkpointer.save(thread_id, state)

    logger.info(
        "Resume processed for department=%s ticket=%s decision=%s "
        "status=%s iteration=%d",
        resume.department, state.ticket_id,
        resume.decision.value, state.status, state.iteration_count,
    )

    return state


# ── Nodo de approval para el grafo ────────────

DEPARTMENT_APPROVERS = {
    "revenue": "Tom Callahan",
    "clinical": "Dr. Marcus Reid",
    "compliance": "Claire Whitfield",
}


def get_approver_for_department(department: str) -> str:
    """Retorna el nombre del aprobador para un departamento."""
    return DEPARTMENT_APPROVERS.get(department, "Unknown")


def approval_node(state: ProduceState) -> dict[str, Any]:
    """Nodo de aprobación para el grafo.

    Este nodo itera sobre los departamentos pendientes y emite
    un interrupt para cada uno. El orquestador externo maneja
    la UI/API que recolecta la decisión humana.

    Returns:
        Dict con el estado actualizado (para integración con graph).
    """
    for dept, status in state.departments.items():
        if status == DepartmentApprovalStatus.pending and state.active_interrupt is None:
            state = interrupt_department(state, dept)
            break  # Solo un interrupt a la vez

    return state.to_dict()