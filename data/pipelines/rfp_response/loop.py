"""
loop.py — Bucle generador-evaluador para la Parte 2 del pipeline RFP.

Itera hasta MAX_ITERATIONS entre generadores y evaluadores para cada sección
departamental, refinando el borrador hasta que pase todas las evaluaciones
o se agoten los intentos.
"""

from __future__ import annotations

import logging
from typing import Any

from data.pipelines.rfp_response.evaluators.guidelines import evaluate_compliance
from data.pipelines.rfp_response.evaluators.readability import evaluate_readability
from data.pipelines.rfp_response.evaluators.relevance import evaluate_relevance
from data.pipelines.rfp_response.generators.revenue_generator import RevenueGenerator
from data.pipelines.rfp_response.generators.clinical_generator import ClinicalGenerator
from data.pipelines.rfp_response.generators.compliance_generator import ComplianceGenerator
from data.pipelines.rfp_response.models import (
    EvaluationResult,
    MAX_ITERATIONS,
)

logger = logging.getLogger(__name__)

# Mapa departamento → clase generadora
_GENERATORS: dict[str, type] = {
    "revenue": RevenueGenerator,
    "clinical": ClinicalGenerator,
    "compliance": ComplianceGenerator,
}


def run_department_loop(
    department_id: str,
    key_aspects: list[str],
    rfp_summary: str,
    client_country: str,
    currency: str,
    rfp_text_snippet: str | None = None,
) -> EvaluationResult:
    """Ejecuta el ciclo generador-evaluador para un departamento.

    Args:
        department_id: "revenue", "clinical", o "compliance".
        key_aspects: Aspectos clave extraídos por los workers (Parte 1).
        rfp_summary: Resumen ejecutivo de la RFP (Parte 1).
        client_country: "US" o "UK".
        currency: "USD" o "GBP".
        rfp_text_snippet: Fragmento opcional del texto original.

    Returns:
        EvaluationResult consolidado con el draft final almacenado
        en el atributo feedback_for_generator (ver nota).
    """
    gen_cls = _GENERATORS.get(department_id)
    if gen_cls is None:
        raise ValueError(f"Unknown department: {department_id}")

    generator = gen_cls()
    result = EvaluationResult(section_id=f"{department_id}_section")

    draft: str | None = None
    feedback: str | None = None

    for iteration in range(1, MAX_ITERATIONS + 1):
        logger.info(
            "Department=%s iteration=%d/%d",
            department_id, iteration, MAX_ITERATIONS,
        )

        # ── GENERATE ────────────────────────
        draft = generator.generate(
            key_aspects=key_aspects,
            rfp_summary=rfp_summary,
            client_country=client_country,
            currency=currency,
            feedback=feedback,
            previous_draft=draft,
            rfp_text_snippet=rfp_text_snippet,
        )
        result.iterations = iteration

        # ── EVALUATE (parallel by nature) ───
        readability = evaluate_readability(draft)
        relevance = evaluate_relevance(
            draft, key_aspects,
            department_name=generator.department_name,
        )
        compliance = evaluate_compliance(draft, client_country, currency)

        result.readability = readability
        result.relevance = relevance
        result.compliance = compliance

        # ── OVERALL ─────────────────────────
        result.overall_pass = (
            readability.passed
            and relevance.passed
            and compliance.passed
        )

        if result.overall_pass:
            logger.info("Department=%s PASSED on iteration %d", department_id, iteration)
            break

        # Build feedback for next iteration
        feedback_parts = []
        if not readability.passed:
            feedback_parts.append(
                f"Readability: score={readability.score:.1f} (target >= 30.0). "
                "Use simpler language and shorter sentences."
            )
        if not relevance.passed:
            feedback_parts.append(
                "Relevance: missing aspects: "
                f"{', '.join(relevance.missing_aspects)}. "
                "Please address each one explicitly."
            )
        if not compliance.passed:
            feedback_parts.append(
                f"Compliance violations: {', '.join(compliance.violations)}. "
                "Fix all regulatory violations immediately."
            )
        if compliance.contains_phi:
            feedback_parts.append(
                "CRITICAL: Draft contains PHI (patient health information). "
                "Remove ALL patient identifiers, names, diagnoses and records."
            )

        feedback = "\n".join(feedback_parts)
        result.feedback_for_generator = feedback

        logger.warning(
            "Department=%s iteration=%d FAILED. Feedback=%s",
            department_id, iteration, feedback[:200],
        )

    else:
        # Loop exhausted without passing
        logger.warning(
            "Department=%s MAX_ITERATIONS (%d) reached. "
            "Marking as needs_human_review.",
            department_id, MAX_ITERATIONS,
        )

    # Guardamos el draft final como feedback_for_generator
    # (reusamos el campo para transportarlo al synthesizer)
    if draft:
        result.feedback_for_generator = (
            f"[DRAFT_STORED]\n\n{draft}\n\n[EVALUATION_FEEDBACK]\n"
            f"{result.feedback_for_generator}"
        )

    return result