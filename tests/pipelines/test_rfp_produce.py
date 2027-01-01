"""
Tests para el flujo de aprobación y cierre de RFPs (Parte 3).

Coverage:
  - test_interrupt_resume_approved
  - test_interrupt_resume_rejected
  - test_interrupt_resume_changes_requested
  - test_iteration_limit_exceeded
  - test_arbitration_phi_detected
  - test_arbitration_baa_dpa_mismatch
  - test_arbitration_capacity_vs_population
  - test_arbitration_currency_mismatch
  - test_parallel_interrupt_rejected
  - test_e2e_full_approval
"""

from __future__ import annotations

import os
import tempfile
import pytest

from data.pipelines.rfp_produce.approval import (
    DEPARTMENT_APPROVERS,
    approval_node,
    get_approver_for_department,
    interrupt_department,
    resume_department,
)
from data.pipelines.rfp_produce.arbitration import (
    arbitration_node,
    detect_conflicts,
)
from data.pipelines.rfp_produce.checkpointer import ProduceCheckpointer
from data.pipelines.rfp_produce.models import (
    MAX_PRODUCE_ITERATIONS,
    ConflictTrigger,
    DepartmentApprovalStatus,
    ProduceState,
    ResumePayload,
    TicketProduceStatus,
)
from data.pipelines.rfp_produce.orchestrator import (
    resume_and_continue,
    run_full_approval_flow,
    run_pipeline_part3,
)
from data.pipelines.rfp_produce.synthesizer import (
    can_synthesize,
    synthesize_final_document,
    synthesizer_node,
)
from data.pipelines.rfp_produce.trace import (
    get_trace_by_agent,
    get_trace_by_department,
    trace_to_markdown,
    record_trace,
)


# ── Helpers ──────────────────────────────────────────────


def _make_handoff(
    ticket_id: str = "TICKET-001",
    client_country: str = "US",
    currency: str = "USD",
    departments: list[str] | None = None,
    phi_detected_any: bool = False,
    baa_clause_present: bool = True,
) -> dict:
    """Crea un handoff estándar para tests."""
    depts = departments or ["revenue", "clinical", "compliance"]
    return {
        "ticket_id": ticket_id,
        "client_country": client_country,
        "currency": currency,
        "departments": depts,
        "department_drafts": {
            d: f"# Draft for {d}\n\nContent for {d}." for d in depts
        },
        "department_evaluations": {
            d: {
                "compliance": {
                    "contains_phi": phi_detected_any,
                    "violations": [],
                },
                "score": 0.85,
            }
            for d in depts
        },
        "department_summaries": {
            d: f"Executive summary for {d}." for d in depts
        },
        "clinical_capacity": 50000,
        "covered_population": 45000,
        "baa_clause_present": baa_clause_present,
        "phi_detected_any": phi_detected_any,
    }


def _make_checkpointer() -> ProduceCheckpointer:
    """Crea un checkpointer temporal."""
    tmp = tempfile.mktemp(suffix=".sqlite")
    return ProduceCheckpointer(db_path=tmp)


# ── Fixtures ─────────────────────────────────────────────


@pytest.fixture
def state() -> ProduceState:
    handoff = _make_handoff()
    return ProduceState.from_handoff(handoff)


@pytest.fixture
def checkpointer() -> ProduceCheckpointer:
    return _make_checkpointer()


# ── Tests: Interrupt / Resume ────────────────────────────


class TestInterruptResume:
    """Pruebas de interrupt/resume para cada decisión."""

    def test_interrupt_resume_approved(self, state, checkpointer):
        """Interrumpir un departamento y aprobarlo → status waiting_for_approval."""
        state = interrupt_department(state, "revenue", checkpointer=checkpointer)
        assert state.active_interrupt == "revenue"
        assert "revenue" in state.interrupted_depts

        resume = ResumePayload(
            department="revenue",
            actor="Tom Callahan",
            decision=DepartmentApprovalStatus.approved,
            comment="Looks good.",
        )
        state = resume_department(state, resume, checkpointer=checkpointer)
        assert state.active_interrupt is None
        assert state.departments["revenue"] == DepartmentApprovalStatus.approved
        assert state.status == TicketProduceStatus.waiting_for_approval.value
        assert state.approval_comments.get("revenue") == "Looks good."
        # Verificar que el trace contiene al actor
        actor_in_trace = any(
            t.metadata.get("actor") == "Tom Callahan" for t in state.trace
        )
        assert actor_in_trace, "Tom Callahan should appear in trace metadata"

    def test_interrupt_resume_rejected(self, state, checkpointer):
        """Rechazar → ticket descartado (discarded)."""
        state = interrupt_department(state, "revenue", checkpointer=checkpointer)
        resume = ResumePayload(
            department="revenue",
            actor="Tom Callahan",
            decision=DepartmentApprovalStatus.rejected,
            comment="Revenue projections are unrealistic.",
        )
        state = resume_department(state, resume, checkpointer=checkpointer)
        assert state.status == TicketProduceStatus.discarded.value
        assert state.departments["revenue"] == DepartmentApprovalStatus.rejected

    def test_interrupt_resume_changes_requested(self, state, checkpointer):
        """Changes requested → vuelve a pending + needs_revision."""
        state = interrupt_department(state, "clinical", checkpointer=checkpointer)
        resume = ResumePayload(
            department="clinical",
            actor="Dr. Marcus Reid",
            decision=DepartmentApprovalStatus.changes_requested,
            comment="Need more trial data.",
            requested_changes="Add section 4.2 with recent trial outcomes.",
        )
        state = resume_department(state, resume, checkpointer=checkpointer)
        assert state.status == TicketProduceStatus.needs_revision.value
        assert state.departments["clinical"] == DepartmentApprovalStatus.pending
        assert state.iteration_count == 1
        assert "trial" in state.requested_changes.get("clinical", "")

    def test_resume_without_interrupt_raises(self, state):
        """Llamar resume sin interrupt activo → error."""
        resume = ResumePayload(
            department="revenue",
            actor="Tom",
            decision=DepartmentApprovalStatus.approved,
            comment="ok",
        )
        with pytest.raises(RuntimeError, match="No active interrupt"):
            resume_department(state, resume)

    def test_resume_wrong_department_raises(self, state, checkpointer):
        """Resumir con departamento que no coincide con interrupt → error."""
        state = interrupt_department(state, "revenue", checkpointer=checkpointer)
        resume = ResumePayload(
            department="clinical",
            actor="Dr. Marcus Reid",
            decision=DepartmentApprovalStatus.approved,
            comment="ok",
        )
        with pytest.raises(ValueError, match="does not match"):
            resume_department(state, resume)

    def test_iteration_limit_exceeded(self, state, checkpointer):
        """Exceder MAX_PRODUCE_ITERATIONS en changes_requested → force rejected."""
        state = interrupt_department(state, "revenue", checkpointer=checkpointer)

        for i in range(MAX_PRODUCE_ITERATIONS):
            resume = ResumePayload(
                department="revenue",
                actor="Tom",
                decision=DepartmentApprovalStatus.changes_requested,
                comment=f"Revision {i+1}",
                requested_changes=f"Fix iteration {i+1}",
            )
            state = resume_department(state, resume, checkpointer=checkpointer)

            if i < MAX_PRODUCE_ITERATIONS - 1:
                # Sigue vivo, vuelve a pending
                assert state.status == TicketProduceStatus.needs_revision.value
                assert state.departments["revenue"] == DepartmentApprovalStatus.pending
                # Re-interrumpir para la siguiente iteración
                state = interrupt_department(state, "revenue", checkpointer=checkpointer)
            else:
                # Última iteración → discarded
                assert state.status == TicketProduceStatus.discarded.value
                assert state.departments["revenue"] == DepartmentApprovalStatus.rejected

        assert state.iteration_count == MAX_PRODUCE_ITERATIONS

    def test_approved_all_departments(self, state, checkpointer):
        """Aprobar todos los departamentos → producing."""
        for dept in ["revenue", "clinical", "compliance"]:
            state = interrupt_department(state, dept, checkpointer=checkpointer)
            resume = ResumePayload(
                department=dept,
                actor=DEPARTMENT_APPROVERS[dept],
                decision=DepartmentApprovalStatus.approved,
                comment=f"Approved by {dept}",
            )
            state = resume_department(state, resume, checkpointer=checkpointer)

        assert state.status == TicketProduceStatus.producing.value
        assert all(
            s == DepartmentApprovalStatus.approved
            for s in state.departments.values()
        )

    def test_mixed_approval_rejection(self, state, checkpointer):
        """Mix de approved + rejected sin pending → partially_approved."""
        # Aprobar revenue
        state = interrupt_department(state, "revenue", checkpointer=checkpointer)
        state = resume_department(state, ResumePayload(
            department="revenue", actor="Tom",
            decision=DepartmentApprovalStatus.approved, comment="ok",
        ), checkpointer=checkpointer)

        # Rechazar clinical
        state = interrupt_department(state, "clinical", checkpointer=checkpointer)
        state = resume_department(state, ResumePayload(
            department="clinical", actor="Dr. Marcus Reid",
            decision=DepartmentApprovalStatus.rejected, comment="no",
        ), checkpointer=checkpointer)

        # Aprobar compliance
        state = interrupt_department(state, "compliance", checkpointer=checkpointer)
        state = resume_department(state, ResumePayload(
            department="compliance", actor="Claire Whitfield",
            decision=DepartmentApprovalStatus.approved, comment="ok",
        ), checkpointer=checkpointer)

        assert state.status == TicketProduceStatus.partially_approved.value


# ── Tests: Arbitration ──────────────────────────────────


class TestArbitration:
    """Pruebas de detección y resolución de conflictos."""

    def test_arbitration_phi_detected(self):
        """PHI detectado → hard stop, synthesizer bloqueado."""
        handoff = _make_handoff(phi_detected_any=True)
        state = ProduceState.from_handoff(handoff)

        state = arbitration_node(state)
        assert state.phi_detected_any
        assert state.error_message and "PHI" in state.error_message
        ok, reason = can_synthesize(state)
        assert not ok, f"Expected False, got ({ok}, {reason})"

    def test_arbitration_baa_dpa_mismatch(self):
        """Cliente US sin BAA → conflicto detectado."""
        handoff = _make_handoff(client_country="US")
        state = ProduceState.from_handoff(handoff)
        state.baa_clause_present = False  # Sin BAA

        conflicts = detect_conflicts(state)
        trigger_ids = [c.conflict_id for c in conflicts]
        assert ConflictTrigger.baa_dpa_mismatch.value in trigger_ids

    def test_arbitration_baa_dpa_ok(self):
        """Cliente US con BAA → sin conflicto."""
        handoff = _make_handoff(client_country="US")
        state = ProduceState.from_handoff(handoff)
        state.baa_clause_present = True

        conflicts = detect_conflicts(state)
        trigger_ids = [c.conflict_id for c in conflicts]
        assert ConflictTrigger.baa_dpa_mismatch.value not in trigger_ids

    def test_arbitration_capacity_vs_population(self):
        """Capacidad clínica insuficiente → conflicto detectado."""
        handoff = _make_handoff()
        state = ProduceState.from_handoff(handoff)
        state.clinical_capacity = 1000
        state.covered_population = 50000

        conflicts = detect_conflicts(state)
        trigger_ids = [c.conflict_id for c in conflicts]
        assert ConflictTrigger.capacity_vs_population.value in trigger_ids

    def test_arbitration_capacity_ok(self):
        """Capacidad suficiente → sin conflicto."""
        handoff = _make_handoff()
        state = ProduceState.from_handoff(handoff)
        state.clinical_capacity = 50000
        state.covered_population = 45000

        conflicts = detect_conflicts(state)
        trigger_ids = [c.conflict_id for c in conflicts]
        assert ConflictTrigger.capacity_vs_population.value not in trigger_ids

    def test_arbitration_currency_mismatch(self):
        """Moneda incorrecta → conflicto + auto-fix."""
        handoff = _make_handoff(client_country="UK", currency="USD")
        state = ProduceState.from_handoff(handoff)

        conflicts = detect_conflicts(state)
        trigger_ids = [c.conflict_id for c in conflicts]
        assert ConflictTrigger.currency_mismatch.value in trigger_ids
        # Auto-corregido
        assert state.currency == "GBP"

    def test_arbitration_currency_ok(self):
        """Moneda correcta → sin conflicto."""
        handoff = _make_handoff(client_country="UK", currency="GBP")
        state = ProduceState.from_handoff(handoff)

        conflicts = detect_conflicts(state)
        trigger_ids = [c.conflict_id for c in conflicts]
        assert ConflictTrigger.currency_mismatch.value not in trigger_ids

    def test_arbitration_no_conflicts(self):
        """Sin condiciones de conflicto → lista vacía."""
        handoff = _make_handoff()
        state = ProduceState.from_handoff(handoff)

        conflicts = detect_conflicts(state)
        assert len(conflicts) == 0

    def test_arbitration_phi_blocks_other_checks(self):
        """PHI detectado → no se evalúan otros triggers."""
        handoff = _make_handoff(client_country="UK", currency="USD")
        state = ProduceState.from_handoff(handoff)
        state.phi_detected_any = True
        state.baa_clause_present = False

        conflicts = detect_conflicts(state)
        trigger_ids = [c.conflict_id for c in conflicts]
        assert ConflictTrigger.phi_detected.value in trigger_ids
        # Otros triggers NO deben aparecer
        assert ConflictTrigger.currency_mismatch.value not in trigger_ids
        assert ConflictTrigger.baa_dpa_mismatch.value not in trigger_ids


# ── Tests: Synthesizer ──────────────────────────────────


class TestSynthesizer:
    """Pruebas del generador de documento final."""

    def test_can_synthesize_true(self, state):
        """Todos aprobados y sin PHI → synthesizer permitido."""
        for dept in state.departments:
            state.departments[dept] = DepartmentApprovalStatus.approved
        state.status = TicketProduceStatus.producing.value
        ok, reason = can_synthesize(state)
        assert ok, f"Expected True, got ({ok}, {reason})"

    def test_can_synthesize_phi_blocked(self, state):
        """PHI detectado → synthesizer bloqueado."""
        state.phi_detected_any = True
        ok, reason = can_synthesize(state)
        assert not ok, f"Expected False, got ({ok}, {reason})"

    def test_can_synthesize_not_all_approved(self, state):
        """No todos aprobados → synthesizer bloqueado."""
        state.departments["revenue"] = DepartmentApprovalStatus.pending
        ok, reason = can_synthesize(state)
        assert not ok, f"Expected False, got ({ok}, {reason})"

    def test_synthesize_creates_document(self, state):
        """synthesize_final_document genera el markdown."""
        for dept in state.departments:
            state.departments[dept] = DepartmentApprovalStatus.approved
        state.status = TicketProduceStatus.producing.value

        state = synthesize_final_document(state)
        assert state.status == TicketProduceStatus.done.value
        assert state.final_document
        assert len(state.final_document) > 100
        assert "# HealthCore RFP Response" in state.final_document
        assert state.ticket_id in state.final_document

    def test_synthesizer_node_wrapper(self, state):
        """synthesizer_node produce el documento final."""
        for dept in state.departments:
            state.departments[dept] = DepartmentApprovalStatus.approved

        state = synthesizer_node(state)
        assert state.status == TicketProduceStatus.done.value
        assert state.final_document


# ── Tests: Orchestrator ─────────────────────────────────


class TestOrchestrator:
    """Pruebas del flujo completo orquestado."""

    def test_run_pipeline_part3_initial_state(self, checkpointer):
        """run_pipeline_part3 configura el estado inicial e interrumpe el primer depto."""
        handoff = _make_handoff()
        state = run_pipeline_part3(handoff, checkpointer=checkpointer)

        assert state.ticket_id == "TICKET-001"
        assert len(state.departments) == 3
        # Debe haber interrumpido el primer departamento pendiente
        assert state.active_interrupt is not None
        # El checkpointer debe tener el estado guardado
        loaded = checkpointer.load(checkpointer.global_thread_id("TICKET-001"))
        assert loaded is not None
        assert loaded.ticket_id == "TICKET-001"

    def test_orchestrator_full_approval(self, checkpointer):
        """Flujo completo: todos aprueban → documento final."""
        handoff = _make_handoff()
        approvals = [
            ResumePayload("revenue", DepartmentApprovalStatus.approved,
                          "Tom Callahan", "OK"),
            ResumePayload("clinical", DepartmentApprovalStatus.approved,
                          "Dr. Marcus Reid", "OK"),
            ResumePayload("compliance", DepartmentApprovalStatus.approved,
                          "Claire Whitfield", "OK"),
        ]
        state = run_full_approval_flow(handoff, approvals, checkpointer=checkpointer)
        assert state.status == TicketProduceStatus.done.value
        assert state.final_document
        assert "Tom Callahan" in state.final_document
        assert "Dr. Marcus Reid" in state.final_document
        assert "Claire Whitfield" in state.final_document

    def test_orchestrator_rejected_discards(self, checkpointer):
        """Un rechazo → discarded."""
        handoff = _make_handoff()
        approvals = [
            ResumePayload("revenue", DepartmentApprovalStatus.rejected,
                          "Tom Callahan", "No way."),
        ]
        state = run_full_approval_flow(handoff, approvals, checkpointer=checkpointer)
        assert state.status == TicketProduceStatus.discarded.value
        # No hay documento final
        assert not state.final_document

    def test_orchestrator_changes_requested_then_approved(self, checkpointer):
        """Changes requested → re-run → finalmente aprobado."""
        handoff = _make_handoff()
        approvals = [
            ResumePayload("revenue", DepartmentApprovalStatus.changes_requested,
                          "Tom Callahan",
                          "Revise projections.",
                          requested_changes="Update revenue table."),
            ResumePayload("revenue", DepartmentApprovalStatus.approved,
                          "Tom Callahan", "OK now."),
            ResumePayload("clinical", DepartmentApprovalStatus.approved,
                          "Dr. Marcus Reid", "OK"),
            ResumePayload("compliance", DepartmentApprovalStatus.approved,
                          "Claire Whitfield", "OK"),
        ]
        state = run_full_approval_flow(handoff, approvals, checkpointer=checkpointer)
        assert state.status == TicketProduceStatus.done.value
        assert state.final_document
        assert state.iteration_count == 1

    def test_parallel_interrupt_rejected(self, checkpointer):
        """Verifica que no se puede tener dos interrupts activos."""
        state = run_pipeline_part3(_make_handoff(), checkpointer=checkpointer)
        first_dept = state.active_interrupt

        # Intentar interrumpir otro departamento mientras hay interrupt activo
        other_dept = [d for d in state.departments if d != first_dept][0]
        with pytest.raises(RuntimeError, match="already active"):
            interrupt_department(state, other_dept, checkpointer=checkpointer)

    def test_e2e_full_approval(self, checkpointer):
        """E2E: handoff → approve all → documento final generado."""
        handoff = _make_handoff(
            ticket_id="E2E-TEST",
            client_country="UK",
            currency="GBP",
        )
        approvals = [
            ResumePayload("revenue", DepartmentApprovalStatus.approved,
                          "Tom Callahan",
                          "Revenue looks solid."),
            ResumePayload("clinical", DepartmentApprovalStatus.approved,
                          "Dr. Marcus Reid",
                          "Clinical scope is appropriate."),
            ResumePayload("compliance", DepartmentApprovalStatus.approved,
                          "Claire Whitfield",
                          "All compliance requirements met."),
        ]
        state = run_full_approval_flow(handoff, approvals, checkpointer=checkpointer)

        # Verificar estado final
        assert state.status == TicketProduceStatus.done.value
        assert state.final_document

        # Verificar trazabilidad
        assert len(state.trace) >= 3  # Al menos approval traces

        # Verificar metadatos en el documento
        assert "Tom Callahan" in state.final_document
        assert state.ticket_id in state.final_document

        # Verificar checkpointer persistencia
        loaded = checkpointer.load(checkpointer.global_thread_id("E2E-TEST"))
        assert loaded is not None
        assert loaded.status == TicketProduceStatus.done.value
        assert loaded.final_document


# ── Tests: Trace ────────────────────────────────────────


class TestTrace:
    """Pruebas del sistema de trazabilidad."""

    def test_record_trace_appends(self, state):
        """record_trace agrega entradas a la lista."""
        initial_len = len(state.trace)
        record_trace(state, "test_agent", "input", "output",
                     {"key": "value"})
        assert len(state.trace) == initial_len + 1
        assert state.trace[-1].agent == "test_agent"

    def test_get_trace_by_agent(self, state):
        """get_trace_by_agent filtra por agente."""
        record_trace(state, "alpha", "in1", "out1")
        record_trace(state, "beta", "in2", "out2")
        record_trace(state, "alpha", "in3", "out3")

        alpha_traces = get_trace_by_agent(state, "alpha")
        assert len(alpha_traces) == 2

    def test_get_trace_by_department(self, state):
        """get_trace_by_department filtra por departamento en metadata."""
        record_trace(state, "test", "in", "out",
                     {"department": "revenue"})
        record_trace(state, "test", "in2", "out2",
                     {"department": "clinical"})

        rev_traces = get_trace_by_department(state, "revenue")
        assert len(rev_traces) == 1

    def test_trace_to_markdown(self, state):
        """trace_to_markdown produce salida markdown."""
        record_trace(state, "test", "in", "out")
        md = trace_to_markdown(state)
        assert "test" in md
        assert "## Execution Log" in md


# ── Tests: Approver mappings ────────────────────────────


class TestApprovers:
    """Pruebas del mapeo departamento → approver."""

    def test_get_approver_for_department(self):
        """DEPARTMENT_APPROVERS mapea correctamente."""
        assert get_approver_for_department("revenue") == "Tom Callahan"
        assert get_approver_for_department("clinical") == "Dr. Marcus Reid"
        assert get_approver_for_department("compliance") == "Claire Whitfield"

    def test_get_approver_unknown(self):
        """Departamento desconocido → 'Unknown'."""
        assert get_approver_for_department("unknown") == "Unknown"


# ── Tests: ProduceState.from_handoff ────────────────────


class TestProduceStateFromHandoff:
    """Pruebas de construcción de ProduceState desde handoff."""

    def test_from_handoff_basic(self):
        """Construcción básica desde handoff."""
        handoff = _make_handoff()
        state = ProduceState.from_handoff(handoff)
        assert state.ticket_id == "TICKET-001"
        assert state.client_country == "US"
        assert state.currency == "USD"
        assert set(state.departments.keys()) == {"revenue", "clinical", "compliance"}
        assert all(
            s == DepartmentApprovalStatus.pending
            for s in state.departments.values()
        )
        assert state.phi_detected_any is False
        assert state.baa_clause_present is True
        assert state.clinical_capacity == 50000
        assert state.covered_population == 45000

    def test_from_handoff_without_optional(self):
        """Handoff sin campos opcionales → defaults."""
        handoff = {"ticket_id": "T-1", "departments": ["rev"]}
        state = ProduceState.from_handoff(handoff)
        assert state.client_country == ""
        assert state.currency == ""
        assert state.clinical_capacity == 0
        assert state.covered_population == 0
        assert state.baa_clause_present is False


# ── Tests: ProduceCheckpointer ──────────────────────────


class TestProduceCheckpointer:
    """Pruebas del checkpointer de estados."""

    def test_save_and_load(self):
        """Guardar y cargar estado."""
        cp = _make_checkpointer()
        state = ProduceState.from_handoff(_make_handoff())
        thread_id = cp.global_thread_id(state.ticket_id)
        cp.save(thread_id, state)

        loaded = cp.load(thread_id)
        assert loaded is not None
        assert loaded.ticket_id == state.ticket_id
        assert loaded.status == state.status

    def test_delete(self):
        """Eliminar estado del checkpointer."""
        cp = _make_checkpointer()
        state = ProduceState.from_handoff(_make_handoff())
        thread_id = cp.global_thread_id(state.ticket_id)
        cp.save(thread_id, state)
        cp.delete(thread_id)
        assert cp.load(thread_id) is None

    def test_list_tickets(self):
        """list_tickets retorna los tickets guardados."""
        cp = _make_checkpointer()
        for tid in ["T1", "T2", "T3"]:
            h = _make_handoff(ticket_id=tid)
            s = ProduceState.from_handoff(h)
            cp.save(cp.global_thread_id(tid), s)
        tickets = cp.list_tickets()
        # Verificar que los 3 están presentes (puede haber más de ejecuciones anteriores)
        found = set()
        for t in tickets:
            for tid in ["T1", "T2", "T3"]:
                if tid in t:
                    found.add(tid)
        assert found == {"T1", "T2", "T3"}, f"Missing some tickets in {tickets}"

    def test_list_branches_empty(self):
        """Sin branches → lista vacía."""
        cp = _make_checkpointer()
        assert cp.list_branches("T1") == []

    def test_branch_operations(self):
        """Guardar y listar branches."""
        cp = _make_checkpointer()
        state = ProduceState.from_handoff(_make_handoff(ticket_id="T1"))

        # Branch: revenue
        rev_id = cp.branch_thread_id("T1", "revenue")
        cp.save(rev_id, state)

        branches = cp.list_branches("T1")
        assert len(branches) == 1
        assert "revenue" in branches[0]

    def test_close(self):
        """close() no lanza error."""
        cp = _make_checkpointer()
        cp.close()  # No-op sin conn abierta externamente


# ── Tests: Synthesizer PHI hard stop ────────────────────


class TestSynthesizerPHI:
    """Verifica que PHI bloquea siempre al synthesizer."""

    def test_phi_hard_stop_in_synthesizer(self, state):
        """can_synthesize retorna False cuando phi_detected_any es True."""
        state.phi_detected_any = True
        for dept in state.departments:
            state.departments[dept] = DepartmentApprovalStatus.approved
        ok, reason = can_synthesize(state)
        assert not ok, f"Expected False, got ({ok}, {reason})"

    def test_phi_hard_stop_mixed_with_arbitration(self):
        """Arbitración + PHI → conflictos PHI, synthesizer bloqueado."""
        handoff = _make_handoff()
        state = ProduceState.from_handoff(handoff)
        state.phi_detected_any = True

        state = arbitration_node(state)
        ok, reason = can_synthesize(state)
        assert not ok, f"Expected False, got ({ok}, {reason})"
        assert state.error_message and "PHI" in state.error_message