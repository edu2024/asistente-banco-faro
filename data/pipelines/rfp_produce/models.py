"""
Models — Modelos de datos específicos de la Parte 3 (aprobación y cierre).

Extiende los modelos de rfp_response con estados de aprobación
departamental, payloads de interrupt/resume, resultados de arbitraje
y entradas de trazabilidad.

Ticket states (Parte 3):
  waiting_for_approval  — ≥1 departamento con interrupt pendiente
  partially_approved    — Algunos deptos aprobados, otros abiertos
  needs_revision        — Rechazo / request_changes en una sección
  arbitrating           — Nodo de arbitraje ejecutándose
  producing             — Sintetizador final ejecutándose
  done                  — Documento final almacenado y vinculado al ticket

Department-level approval states:
  pending               — Aún no se ha tomado decisión
  approved              — Aprobado por el responsable
  rejected              — Rechazado permanentemente
  changes_requested     — Se solicitaron cambios
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any


# ── Enums ─────────────────────────────────────

class TicketProduceStatus(str, Enum):
    """Estados del ticket en la Parte 3 (sobreescribe los valores legibles)."""
    waiting_for_approval = "waiting_for_approval"
    partially_approved = "partially_approved"
    needs_revision = "needs_revision"
    arbitrating = "arbitrating"
    producing = "producing"
    done = "done"
    discarded = "discarded"


class ProduceDecision(str, Enum):
    """Decisiones que un humano puede tomar al reanudar."""
    approved = "approved"
    rejected = "rejected"
    changes_requested = "changes_requested"


class DepartmentApprovalStatus(str, Enum):
    """Estados de aprobación por departamento."""
    pending = "pending"
    approved = "approved"
    rejected = "rejected"
    changes_requested = "changes_requested"


class ConflictTrigger(str, Enum):
    """Triggers de conflicto del BRIEFING HealthCore §7."""
    phi_detected = "phi-detected"
    baa_dpa_mismatch = "baa-dpa-mismatch"
    capacity_vs_population = "capacity-vs-population"
    currency_mismatch = "currency-mismatch"


# ── Payloads de Interrupt / Resume ────────────

@dataclass
class InterruptPayload:
    """Payload que se emite cuando un departamento requiere aprobación humana.

    Se almacena en el checkpointer para que el resume pueda cargar el
    contexto exacto en el que se produjo la interrupción.
    """
    department: str
    ticket_id: str
    section_draft: str
    evaluation_snapshot: dict[str, Any] = field(default_factory=dict)
    summary: str = ""
    timestamp: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "department": self.department,
            "ticket_id": self.ticket_id,
            "section_draft": self.section_draft,
            "evaluation_snapshot": self.evaluation_snapshot,
            "summary": self.summary,
            "timestamp": self.timestamp,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> InterruptPayload:
        return cls(
            department=data.get("department", ""),
            ticket_id=data.get("ticket_id", ""),
            section_draft=data.get("section_draft", ""),
            evaluation_snapshot=data.get("evaluation_snapshot", {}),
            summary=data.get("summary", ""),
            timestamp=data.get("timestamp", ""),
        )


@dataclass
class ResumePayload:
    """Payload que el humano (UI/API) envía para reanudar el flujo.

    Campos:
        department:   Departamento al que se responde.
        decision:     approved | rejected | changes_requested.
        actor:        Nombre del humano que aprueba/rechaza.
        comment:      Texto libre del revisor.
        requested_changes: Lista de cambios solicitados (si decision=changes_requested).
    """
    department: str
    decision: DepartmentApprovalStatus
    actor: str
    comment: str = ""
    requested_changes: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "department": self.department,
            "decision": self.decision.value,
            "actor": self.actor,
            "comment": self.comment,
            "requested_changes": self.requested_changes,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> ResumePayload:
        return cls(
            department=data.get("department", ""),
            decision=DepartmentApprovalStatus(data.get("decision", "pending")),
            actor=data.get("actor", ""),
            comment=data.get("comment", ""),
            requested_changes=data.get("requested_changes", []),
        )


# ── Arbitration ───────────────────────────────

@dataclass
class ArbitrationResult:
    """Resultado del nodo de arbitraje.

    conflict_id:      ID del trigger que disparó.
    departments:      Departamentos involucrados en el conflicto.
    arbiter:          Nombre del árbitro fijo.
    rule:             Identificador de la regla aplicada.
    resolution:       Descripción textual de la resolución.
    next_action:      Qué hacer a continuación:
                      "request_changes:<dept>" | "block_synthesizer" | "proceed"
    """
    conflict_id: str = ""
    departments: list[str] = field(default_factory=list)
    arbiter: str = ""
    rule: str = ""
    resolution: str = ""
    next_action: str = "proceed"

    def to_dict(self) -> dict[str, Any]:
        return {
            "conflict_id": self.conflict_id,
            "departments": self.departments,
            "arbiter": self.arbiter,
            "rule": self.rule,
            "resolution": self.resolution,
            "next_action": self.next_action,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> ArbitrationResult:
        return cls(
            conflict_id=data.get("conflict_id", ""),
            departments=data.get("departments", []),
            arbiter=data.get("arbiter", ""),
            rule=data.get("rule", ""),
            resolution=data.get("resolution", ""),
            next_action=data.get("next_action", "proceed"),
        )


# ── Trace ─────────────────────────────────────

@dataclass
class TraceEntry:
    """Entrada de trazabilidad para una ejecución de nodo.

    agent:      Nombre del agente/nodo que ejecutó.
    input_ref:  Referencia al input (descripción o ID).
    output_ref: Referencia al output (descripción o ID).
    timestamp:  Timestamp ISO de la ejecución.
    metadata:   Datos adicionales (ej. department_id).
    """
    agent: str = ""
    input_ref: str = ""
    output_ref: str = ""
    timestamp: str = ""
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "agent": self.agent,
            "input_ref": self.input_ref,
            "output_ref": self.output_ref,
            "timestamp": self.timestamp,
            "metadata": self.metadata,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> TraceEntry:
        return cls(
            agent=data.get("agent", ""),
            input_ref=data.get("input_ref", ""),
            output_ref=data.get("output_ref", ""),
            timestamp=data.get("timestamp", ""),
            metadata=data.get("metadata", {}),
        )


# ── Estado completo del grafo de Parte 3 ──────

@dataclass
class ProduceState:
    """Estado completo del grafo de la Parte 3.

    Se persiste en el checkpointer SQLite.
    """
    ticket_id: str = ""
    client_country: str = "US"
    currency: str = "USD"
    status: str = TicketProduceStatus.waiting_for_approval.value
    departments: dict[str, DepartmentApprovalStatus] = field(default_factory=dict)
    department_drafts: dict[str, str] = field(default_factory=dict)
    department_evaluations: dict[str, dict[str, Any]] = field(default_factory=dict)
    approval_comments: dict[str, str] = field(default_factory=dict)
    requested_changes: dict[str, list[str]] = field(default_factory=dict)
    active_interrupt: str | None = None  # department_id del interrupt activo
    interrupted_depts: list[str] = field(default_factory=list)
    arbitration_results: list[ArbitrationResult] = field(default_factory=list)
    trace: list[TraceEntry] = field(default_factory=list)
    final_document: str = ""
    error_message: str = ""
    iteration_count: int = 0
    # ── Campos estructurados para arbitraje real ──
    clinical_capacity: int = 0
    """Número de pacientes que clinical puede atender (estructurado, no texto)."""
    covered_population: int = 0
    """Población cubierta estimada del contrato (estructurado, no texto)."""
    department_summaries: dict[str, str] = field(default_factory=dict)
    """Resumen ejecutivo por departamento para el humano aprobador."""
    baa_clause_present: bool = False
    """Indica si la sección de compliance incluye cláusula BAA/DPA correcta."""
    phi_detected_any: bool = False
    """Indica si PHI fue detectada en alguna sección (cortocircuito)."""

    def to_dict(self) -> dict[str, Any]:
        return {
            "ticket_id": self.ticket_id,
            "client_country": self.client_country,
            "currency": self.currency,
            "status": self.status,
            "departments": {k: v.value for k, v in self.departments.items()},
            "department_drafts": self.department_drafts,
            "department_evaluations": self.department_evaluations,
            "approval_comments": self.approval_comments,
            "requested_changes": self.requested_changes,
            "active_interrupt": self.active_interrupt,
            "interrupted_depts": self.interrupted_depts,
            "arbitration_results": [a.to_dict() for a in self.arbitration_results],
            "trace": [t.to_dict() for t in self.trace],
            "final_document": self.final_document,
            "error_message": self.error_message,
            "iteration_count": self.iteration_count,
            "clinical_capacity": self.clinical_capacity,
            "covered_population": self.covered_population,
            "department_summaries": self.department_summaries,
            "baa_clause_present": self.baa_clause_present,
            "phi_detected_any": self.phi_detected_any,
        }

    @classmethod
    def from_handoff(cls, handoff: dict[str, Any]) -> ProduceState:
        """Construye un ProduceState desde el handoff de la Parte 2.

        El handoff puede tener:
          - departments: lista de strings (nombres de departamento)
          - department_drafts: dict[str, str] con drafts
          - department_evaluations: dict[str, dict] con evaluaciones
          - department_summaries: dict[str, str] con resúmenes ejecutivos
        """
        dept_list: list[str] = handoff.get("departments", [])
        dept_drafts: dict[str, str] = handoff.get("department_drafts", {})
        dept_evals: dict[str, dict] = handoff.get("department_evaluations", {})
        dept_summaries: dict[str, str] = handoff.get("department_summaries", {})

        dept_statuses: dict[str, DepartmentApprovalStatus] = {
            d: DepartmentApprovalStatus.pending for d in dept_list
        }

        return cls(
            ticket_id=handoff.get("ticket_id", ""),
            client_country=handoff.get("client_country", ""),
            currency=handoff.get("currency", ""),
            status=(
                TicketProduceStatus.waiting_for_approval.value
                if dept_statuses
                else TicketProduceStatus.done.value
            ),
            departments=dept_statuses,
            department_drafts=dept_drafts,
            department_evaluations=dept_evals,
            department_summaries=dept_summaries,
            clinical_capacity=handoff.get("clinical_capacity", 0),
            covered_population=handoff.get("covered_population", 0),
            baa_clause_present=handoff.get("baa_clause_present", False),
            phi_detected_any=handoff.get("phi_detected_any", False),
        )


# ── Constantes ────────────────────────────────

MAX_PRODUCE_ITERATIONS = 3
"""Número máximo de iteraciones del ciclo de aprobación."""

CONFLICT_ARBITERS: dict[str, str] = {
    "phi-detected": "Claire Whitfield",
    "baa-dpa-mismatch": "Claire Whitfield",
    "capacity-vs-population": "Tom Callahan",
    "currency-mismatch": "Claire Whitfield",
}
"""Árbitros fijos del BRIEFING HealthCore §7."""

CONFLICT_RULES: dict[str, str] = {
    "CONTEXT_ARBITRATION_PHI_HARD_STOP": (
        "Hard stop on PHI: redact/block content, request_changes or discard path; "
        "synthesizer must not run"
    ),
    "CONTEXT_ARBITRATION_BAA_DPA_RESOLVE": (
        "Client without BAA (US) or DPA/UK GDPR (UK): "
        "force request_changes on compliance and any section embedding wrong clause"
    ),
    "CONTEXT_ARBITRATION_CAPACITY_VS_POPULATION": (
        "Clinical capacity cannot cover revenue's covered population: "
        "reduce covered population or add sites; force revision on revenue and/or clinical"
    ),
    "CONTEXT_ARBITRATION_CURRENCY_MISMATCH": (
        "Sections disagree on currency or currency does not match client country: "
        "rewrite to headquarters currency"
    ),
}
"""Reglas de resolución de arbitraje del BRIEFING HealthCore §7."""


def _determine_currency(client_country: str) -> str:
    return "GBP" if client_country == "UK" else "USD"