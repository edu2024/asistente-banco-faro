"""
orchestrator.py — Orquestador de la Parte 3 (aprobación y cierre).

Flujo completo:
1. Recibe handoff de la Parte 2 (build de ProduceState.from_handoff).
2. Ejecuta arbitration_node (detecta conflictos → fixed arbiter).
3. Para cada departamento pendiente: approval_node (interrupt).
4. Espera resume externo (API/UI).
5. Tras cada resume, re-ejecuta arbitration_node.
6. Si todos aprobados → synthesizer_node (documento final).
7. Persiste resultado final en checkpointer y retorna.

Manejo de rejected: ticket → discarded, flujo termina.
Manejo de changes_requested: departamento vuelve a pending,
el orquestador re-ejecuta el generador-evaluador (Parte 2) para ese depto.
"""

from __future__ import annotations

import logging
from typing import Any

from data.pipelines.rfp_produce.approval import (
    approval_node,
    get_approver_for_department,
    interrupt_department,
    resume_department,
)
from data.pipelines.rfp_produce.arbitration import arbitration_node
from data.pipelines.rfp_produce.checkpointer import (
    ProduceCheckpointer,
    get_checkpointer,
)
from data.pipelines.rfp_produce.models import (
    MAX_PRODUCE_ITERATIONS,
    DepartmentApprovalStatus,
    ProduceState,
    ResumePayload,
    TicketProduceStatus,
)
from data.pipelines.rfp_produce.synthesizer import synthesizer_node
from data.pipelines.rfp_produce.trace import record_trace

logger = logging.getLogger(__name__)


def run_pipeline_part3(
    handoff: dict[str, Any],
    *,
    checkpointer: ProduceCheckpointer | None = None,
) -> ProduceState:
    """Ejecuta la Parte 3 completa para un ticket.

    Args:
        handoff: Handoff de la Parte 2 (dict con departments, evaluations, etc.).
        checkpointer: Checkpointer opcional para persistencia.

    Returns:
        ProduceState final (done con final_document, o discarded, o waiting).
    """
    cp = checkpointer or get_checkpointer()

    # ── 1. Construir estado desde handoff ─────
    state = ProduceState.from_handoff(handoff)
    logger.info("Part 3 started for ticket=%s", state.ticket_id)

    # Sincronizar phi_detected_any desde evaluaciones
    for eval_data in state.department_evaluations.values():
        if eval_data.get("compliance", {}).get("contains_phi", False):
            state.phi_detected_any = True

    # Sincronizar baa_clause_present
    compliance_eval = state.department_evaluations.get("compliance", {})
    violations = compliance_eval.get("compliance", {}).get("violations", [])
    has_baa_violation = any(
        "BAA" in v or "DPA" in v or "GDPR" in v for v in violations
    )
    state.baa_clause_present = not has_baa_violation

    record_trace(
        state, "orchestrator",
        "handoff:part2", "state:initialized",
        {"ticket_id": state.ticket_id},
    )

    # ── 2. Nodo de arbitraje inicial ──────────
    state = arbitration_node(state)
    cp.save(cp.global_thread_id(state.ticket_id), state)

    # Si PHI detected → hard stop
    if state.phi_detected_any:
        logger.error(
            "PHI detected in ticket=%s. Pipeline halted.",
            state.ticket_id,
        )
        return state

    # ── 3. Ciclo de aprobación ─────────────────
    # El orquestador pone los departamentos en waiting_for_approval.
    # El resume llega externamente vía API.
    # Este método configura el estado inicial y el primer interrupt.

    for dept in state.departments:
        if state.departments[dept] == DepartmentApprovalStatus.pending:
            state = interrupt_department(state, dept, checkpointer=cp)
            logger.info(
                "Interrupt set for department=%s ticket=%s. "
                "Waiting for external resume.",
                dept, state.ticket_id,
            )
            break  # Solo un interrupt a la vez

    return state


def resume_and_continue(
    state: ProduceState,
    resume: ResumePayload,
    *,
    checkpointer: ProduceCheckpointer | None = None,
) -> ProduceState:
    """Procesa un resume y continúa el flujo.

    Esta función se llama desde la API cuando un humano responde.

    Args:
        state: Estado actual (desde checkpointer).
        resume: Decisión humana.
        checkpointer: Checkpointer opcional.

    Returns:
        ProduceState actualizado.
    """
    cp = checkpointer or get_checkpointer()

    # ── 1. Aplicar decisión humana ────────────
    state = resume_department(state, resume, checkpointer=cp)

    # ── 2. Si fue discarded, terminar ─────────
    if state.status == TicketProduceStatus.discarded.value:
        logger.info(
            "Ticket=%s discarded after resume department=%s decision=%s",
            state.ticket_id, resume.department, resume.decision.value,
        )
        return state

    # ── 3. Si fue changes_requested, re-ejecutar arbitraje y re-interrumpir ──
    if state.status == TicketProduceStatus.needs_revision.value:
        state = arbitration_node(state)

        # Si aún hay departamentos pending, interrumpir el siguiente
        for dept, status in state.departments.items():
            if status == DepartmentApprovalStatus.pending and state.active_interrupt is None:
                state = interrupt_department(state, dept, checkpointer=cp)
                break

        cp.save(cp.global_thread_id(state.ticket_id), state)
        return state

    # ── 4. Si todos aprobados → synthesizer ───
    if state.status == TicketProduceStatus.producing.value:
        state = arbitration_node(state)  # verificación final
        state = synthesizer_node(state)
        cp.save(cp.global_thread_id(state.ticket_id), state)
        logger.info(
            "Ticket=%s complete. Final document generated (%d chars).",
            state.ticket_id, len(state.final_document),
        )
        return state

    # ── 5. Si hay más departamentos pendientes, interrumpir el siguiente ──
    for dept, status in state.departments.items():
        if status == DepartmentApprovalStatus.pending and state.active_interrupt is None:
            state = interrupt_department(state, dept, checkpointer=cp)
            break

    cp.save(cp.global_thread_id(state.ticket_id), state)
    return state


def run_full_approval_flow(
    handoff: dict[str, Any],
    simulated_approvals: list[ResumePayload] | None = None,
    *,
    checkpointer: ProduceCheckpointer | None = None,
) -> ProduceState:
    """Ejecuta el flujo completo de aprobación con resumes simulados.

    Útil para tests y script E2E.

    Args:
        handoff: Handoff de la Parte 2.
        simulated_approvals: Lista de ResumePayload en orden de aplicación.
                             Si es None, solo configura el estado inicial.
        checkpointer: Checkpointer opcional.

    Returns:
        ProduceState final.
    """
    state = run_pipeline_part3(handoff, checkpointer=checkpointer)

    if not simulated_approvals:
        return state

    resume_queue = list(simulated_approvals)
    max_attempts = len(resume_queue) * 2  # evitar loops infinitos
    attempts = 0
    while resume_queue and attempts < max_attempts:
        attempts += 1
        resume = resume_queue.pop(0)

        # Si no hay interrupt activo o el departamento coincide, procesar
        if state.active_interrupt is None or resume.department == state.active_interrupt:
            state = resume_and_continue(state, resume, checkpointer=checkpointer)
            if state.status in (TicketProduceStatus.discarded.value,
                                TicketProduceStatus.done.value):
                break
        else:
            # Re-colocar al final de la cola
            resume_queue.append(resume)

    return state