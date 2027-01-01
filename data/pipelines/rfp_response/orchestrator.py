"""
orchestrator.py — Orquestador de la Parte 2 (generación de respuestas).

Consume el handoff de la Parte 1 (nunca re-parsea PDFs), mapea los
workstreams departamentales y ejecuta el ciclo generador-evaluador para
cada departamento involucrado.

Actualiza el ticket en DB con el status correspondiente
(drafting → under_evaluation → needs_human_review).

Flujo:
1. Cargar ticket y verificar que esté en intake_complete.
2. Cambiar status a drafting.
3. Obtener key_aspects de workers y rfp_summary del synthesizer (Parte 1).
4. Determinar departamentos involucrados.
5. Para cada departamento: ejecutar loop generador-evaluador (loop.py).
6. Empaquetar resultados en handoff (synthesizer.build_handoff).
7. Persistir handoff en DepartmentSection.
8. Actualizar status a under_evaluation o needs_human_review.
"""

from __future__ import annotations

import logging
from typing import Any

from dotenv import load_dotenv

from data.pipelines.rfp_intake.models import Ticket, TicketStatus
from data.pipelines.rfp_response.loop import run_department_loop
from data.pipelines.rfp_response.models import (
    HEALTHCORE_DEPARTMENTS,
    EvaluationResult,
)
from data.pipelines.rfp_response.synthesizer import build_handoff

load_dotenv()

logger = logging.getLogger(__name__)

# ── Currency mapping ──────────────────────────
_COUNTRY_CURRENCY = {
    "US": "USD",
    "UK": "GBP",
}


def _determine_currency(client_country: str) -> str:
    return _COUNTRY_CURRENCY.get(client_country, "USD")


def _determine_departments(ticket: Ticket, extracted_departments: list[str]) -> list[str]:
    """Determina qué departamentos deben generar contenido.

    Si el clasificador detectó ciertos departamentos, se usan esos.
    De lo contrario, se asume que todos participan excepto
    si es un RFP mínimo (solo compliance).
    """
    if extracted_departments:
        return [d for d in extracted_departments if d in HEALTHCORE_DEPARTMENTS]
    # Default: all three
    return list(HEALTHCORE_DEPARTMENTS.keys())


def run_pipeline_part2(ticket: Ticket) -> dict[str, Any]:
    """Ejecuta la Parte 2 completa para un ticket.

    Args:
        ticket: Instancia de Ticket cuyo status debe ser intake_complete.

    Returns:
        Handoff dict listo para la Parte 3.

    Raises:
        ValueError: Si el ticket no está en intake_complete.
    """
    if ticket.status != TicketStatus.intake_complete:
        raise ValueError(
            f"Ticket {ticket.id} status is '{ticket.value}', "
            f"expected 'intake_complete'"
        )

    logger.info("Starting Part 2 for ticket=%s", ticket.id)

    # ── 1. Cambiar status a drafting ─────────
    ticket.status = TicketStatus.drafting
    # TODO: persist ticket update via session

    # ── 2. Obtener handoff de Parte 1 ────────
    # En un entorno real, se leería desde la DB:
    #   - ticket.rfp_summary (del synthesizer de Parte 1)
    #   - department_sections[].key_aspects (de los workers de Parte 1)
    #
    # Para esta implementación, el caller debe pasar estos datos.
    # El orquestador asume que están disponibles en el ticket.
    #
    # Extraemos de las DepartmentSection existentes:
    sections = getattr(ticket, "departments", []) or []
    metadata = getattr(ticket, "metadata", None)

    client_country = (metadata.client_country.value if metadata
                      else "US")
    currency = _determine_currency(client_country)
    rfp_summary = getattr(ticket, "executive_summary", "")

    # Agrupar key_aspects por departamento
    dept_key_aspects: dict[str, list[str]] = {}
    for sec in sections:
        dept_id = sec.department_id  # asumimos que existe
        aspects = getattr(sec, "key_aspects", [])
        if aspects:
            dept_key_aspects[dept_id] = aspects

    departamentos = _determine_departments(ticket, list(dept_key_aspects.keys()))

    logger.info(
        "Ticket=%s departments=%s country=%s currency=%s",
        ticket.id, departamentos, client_country, currency,
    )

    # ── 3. Ejecutar loop para cada departamento ──
    evaluations: dict[str, EvaluationResult] = {}

    for dept_id in departamentos:
        logger.info("Running generator-evaluator loop for %s", dept_id)
        eval_result = run_department_loop(
            department_id=dept_id,
            key_aspects=dept_key_aspects.get(dept_id, []),
            rfp_summary=rfp_summary,
            client_country=client_country,
            currency=currency,
        )
        evaluations[dept_id] = eval_result

    # ── 4. Empaquetar handoff ───────────────────
    handoff = build_handoff(
        ticket_id=str(ticket.id),
        client_country=client_country,
        evaluations=evaluations,
    )

    # ── 5. Actualizar status ────────────────────
    ticket.status = TicketStatus(handoff["status"])
    # TODO: persist ticket + department_sections.draft_content + evaluation_results

    logger.info(
        "Part 2 complete for ticket=%s final_status=%s",
        ticket.id, ticket.status,
    )

    return handoff