"""
Models — Modelos de datos específicos de la Parte 2 (generación y evaluación de RFP).

Extiende las entidades de rfp_intake.models con EvaluationResult,
DepartmentAssignmentTicket y los estados adicionales de la Parte 2.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


# ── EvaluationResult ──────────────────────────

@dataclass
class ReadabilityResult:
    """Resultado del evaluador de legibilidad."""
    passed: bool = False
    score: float = 0.0
    details: dict[str, Any] = field(default_factory=dict)


@dataclass
class RelevanceResult:
    """Resultado del evaluador de pertinencia."""
    passed: bool = False
    missing_aspects: list[str] = field(default_factory=list)


@dataclass
class ComplianceResult:
    """Resultado del evaluador de cumplimiento (guidelines BRIEFING)."""
    passed: bool = False
    rule_ids: list[str] = field(default_factory=list)
    violations: list[str] = field(default_factory=list)
    contains_phi: bool = False


@dataclass
class EvaluationResult:
    """Resultado consolidado de evaluación de una sección departamental.

    Se agrupan los tres evaluadores (readability, relevance, compliance)
    más el veredicto overall y el feedback para el generador.
    """
    section_id: str = ""
    readability: ReadabilityResult = field(default_factory=ReadabilityResult)
    relevance: RelevanceResult = field(default_factory=RelevanceResult)
    compliance: ComplianceResult = field(default_factory=ComplianceResult)
    overall_pass: bool = False
    feedback_for_generator: str = ""
    iterations: int = 0

    def to_dict(self) -> dict[str, Any]:
        """Serializa a dict para persistencia JSON."""
        return {
            "section_id": self.section_id,
            "readability": {
                "pass": self.readability.passed,
                "score": self.readability.score,
                "details": self.readability.details,
            },
            "relevance": {
                "pass": self.relevance.passed,
                "missing_aspects": self.relevance.missing_aspects,
            },
            "compliance": {
                "pass": self.compliance.passed,
                "rule_ids": self.compliance.rule_ids,
                "violations": self.compliance.violations,
                "contains_phi": self.compliance.contains_phi,
            },
            "overall_pass": self.overall_pass,
            "feedback_for_generator": self.feedback_for_generator,
            "iterations": self.iterations,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> EvaluationResult:
        """Reconstruye desde dict."""
        r = data.get("readability", {})
        rel = data.get("relevance", {})
        c = data.get("compliance", {})
        return cls(
            section_id=data.get("section_id", ""),
            readability=ReadabilityResult(
                passed=r.get("pass", False),
                score=r.get("score", 0.0),
                details=r.get("details", {}),
            ),
            relevance=RelevanceResult(
                passed=rel.get("pass", False),
                missing_aspects=rel.get("missing_aspects", []),
            ),
            compliance=ComplianceResult(
                passed=c.get("pass", False),
                rule_ids=c.get("rule_ids", []),
                violations=c.get("violations", []),
                contains_phi=c.get("contains_phi", False),
            ),
            overall_pass=data.get("overall_pass", False),
            feedback_for_generator=data.get("feedback_for_generator", ""),
            iterations=data.get("iterations", 0),
        )


# ── DepartmentAssignmentTicket ────────────────

@dataclass
class DepartmentAssignmentTicket:
    """Ticket de asignación departamental para handoff a Parte 3.

    Cada departamento produce uno de estos al finalizar la Parte 2.
    """
    department: str
    assigned_content: str
    evaluation: EvaluationResult
    approval_status: str = "pending"
    needs_human_review: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "department": self.department,
            "assigned_content": self.assigned_content,
            "evaluation": self.evaluation.to_dict(),
            "approval_status": self.approval_status,
            "needs_human_review": self.needs_human_review,
        }


# ── Constantes ────────────────────────────────

MAX_ITERATIONS = 3
"""Número máximo de iteraciones del ciclo generador-evaluador por sección."""

HEALTHCORE_GUIDELINE_RULES: dict[str, str] = {
    "GUIDELINE_NO_PHI": (
        "No generated section may contain patient names, diagnoses, "
        "or any patient identifier, real or illustrative."
    ),
    "GUIDELINE_BAA_US": (
        "Every proposal for a US client must include a "
        "Business Associate Agreement (BAA) clause."
    ),
    "GUIDELINE_DPA_UK": (
        "Every proposal for a UK client must include a "
        "Data Processing Agreement (DPA) clause referencing UK GDPR."
    ),
    "GUIDELINE_PRICING_CURRENCY": (
        "Pricing is quoted in USD for US clients and in GBP for UK clients."
    ),
    "GUIDELINE_COMPLIANCE_MANDATORY": (
        "Compliance approval is always mandatory in Part 3, "
        "regardless of how many other departments are involved."
    ),
}
"""Reglas de negocio del BRIEFING de HealthCore para el evaluador de cumplimiento."""

HEALTHCORE_DEPARTMENTS = {
    "revenue": {
        "name": "Revenue Cycle",
        "owner": "Tom Callahan",
        "description": "Financial terms, currency, payment structure.",
    },
    "clinical": {
        "name": "Clinical Operations",
        "owner": "Dr. Marcus Reid",
        "description": "Clinical feasibility: clinics and staff capacity.",
    },
    "compliance": {
        "name": "Compliance and Data Governance",
        "owner": "Claire Whitfield",
        "description": "Regulatory review (HIPAA/UK GDPR), BAA/DPA clauses.",
    },
}
"""Departamentos de HealthCore según el BRIEFING."""