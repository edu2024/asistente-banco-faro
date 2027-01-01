"""
synthesizer.py — Synthesis y handoff a la Parte 3.

Toma los resultados de cada departamento (EvaluationResult con drafts embebidos),
los empaqueta en DepartmentAssignmentTickets y produce la estructura de handoff
que la Parte 3 consumirá para el flujo de aprobación.

Handoff structure (dict, para persistir en DB o archivo):
{
    "ticket_id": "uuid",
    "status": "under_evaluation | needs_human_review",
    "client_country": "US | UK",
    "currency": "USD | GBP",
    "departments": [
        {
            "department": "revenue",
            "assigned_content": "markdown draft ...",
            "evaluation": { ... EvaluationResult dict ... },
            "approval_status": "pending",
            "needs_human_review": false
        },
        ...
    ]
}
"""

from __future__ import annotations

import json
import logging
from typing import Any

from data.pipelines.rfp_response.models import (
    DepartmentAssignmentTicket,
    EvaluationResult,
)

logger = logging.getLogger(__name__)


def _extract_draft(evaluation: EvaluationResult) -> tuple[str, str]:
    """Extrae el draft y el feedback desde feedback_for_generator.

    El loop.py almacena:
        [DRAFT_STORED]\n\n{draft}\n\n[EVALUATION_FEEDBACK]\n{feedback}

    Returns:
        (draft, feedback) separados.
    """
    raw = evaluation.feedback_for_generator
    draft = raw
    feedback = ""

    if raw.startswith("[DRAFT_STORED]"):
        parts = raw.split("[EVALUATION_FEEDBACK]")
        if len(parts) == 2:
            draft = parts[0].replace("[DRAFT_STORED]\n\n", "").strip()
            feedback = parts[1].strip()
        else:
            draft = raw.replace("[DRAFT_STORED]\n\n", "").strip()

    return draft, feedback


def build_handoff(
    ticket_id: str,
    client_country: str,
    evaluations: dict[str, EvaluationResult],
) -> dict[str, Any]:
    """Construye el payload de handoff para la Parte 3.

    Args:
        ticket_id: UUID del ticket (de rfp_intake).
        client_country: "US" o "UK".
        evaluations: Dict {department_id: EvaluationResult}.

    Returns:
        Dict ready for persistence/Part 3 consumption.
    """
    departments: list[DepartmentAssignmentTicket] = []
    any_needs_review = False

    for dept_id, eval_result in evaluations.items():
        draft, feedback = _extract_draft(eval_result)

        needs_review = (
            not eval_result.overall_pass
            or eval_result.compliance.contains_phi
        )

        ticket = DepartmentAssignmentTicket(
            department=dept_id,
            assigned_content=draft,
            evaluation=eval_result,
            approval_status="pending",
            needs_human_review=needs_review,
        )
        departments.append(ticket)

        if needs_review:
            any_needs_review = True
            logger.warning(
                "Department=%s needs human review. violations=%s",
                dept_id,
                eval_result.compliance.violations,
            )

    status = "needs_human_review" if any_needs_review else "under_evaluation"

    handoff: dict[str, Any] = {
        "ticket_id": ticket_id,
        "status": status,
        "client_country": client_country,
        "departments": [d.to_dict() for d in departments],
    }

    logger.info(
        "Handoff built for ticket=%s status=%s depts=%d",
        ticket_id, status, len(departments),
    )

    return handoff


def handoff_to_json(handoff: dict[str, Any]) -> str:
    """Serializa el handoff a JSON para persistencia."""
    return json.dumps(handoff, indent=2, ensure_ascii=False)