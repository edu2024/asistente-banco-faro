"""
orchestrator.py — Orquestador del pipeline RFP Intake.

Coordina el flujo: clasificar → extraer metadatos → workers departamentales → sintetizar.
Maneja el estado global del pipeline.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any

from sqlmodel import Session, select

from data.pipelines.rfp_intake.agents.classifier import classify_document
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


def run_intake_pipeline(
    ticket: Ticket,
    db_session: Session,
    pdf_path: str,
) -> dict[str, Any]:
    """
    Ejecuta el pipeline completo de intake para un ticket.

    Steps:
        1. Convertir PDF → Markdown
        2. Clasificar documento (LLM)
        3. Extraer métricas de legibilidad
        4. Extraer metadatos
        5. Ejecutar workers departamentales
        6. Sintetizar resultados
        7. Persistir todo

    Args:
        ticket: Ticket a procesar (status debe ser 'analyzing').
        db_session: Sesión de base de datos SQLModel.
        pdf_path: Ruta absoluta al archivo PDF.

    Returns:
        Dict con resultado del pipeline.
    """
    # ── Step 0: Inicializar estado ──
    ticket.status = TicketStatus.analyzing
    ticket.raw_pdf_path = pdf_path
    db_session.add(ticket)
    db_session.commit()

    try:
        # ── Step 1: Convertir PDF → Markdown ──
        md_path = pdf_to_markdown(pdf_path)
        with open(md_path, "r", encoding="utf-8") as f:
            markdown_text = f.read()

        # ── Step 2: Clasificar ──
        classification = classify_document(markdown_text)
        ticket.classification_result = "accepted" if classification["is_rfp"] else "rejected"
        ticket.classification_reason = classification.get("reason", "")
        ticket.phi_detected = classification.get("phi_detected", False)

        if not classification["is_rfp"]:
            ticket.status = TicketStatus.discarded
            db_session.add(ticket)
            db_session.commit()
            return {
                "ticket_id": ticket.ticket_id,
                "status": "discarded",
                "reason": classification.get("reason", ""),
            }

        # ── Step 3: Extraer métricas ──
        readability = extract_readability(markdown_text)
        raw_metadata = extract_metadata_from_markdown(markdown_text)

        # ── Step 4: Extraer metadatos ──
        client_country_str = classification.get("client_country", "US")
        client_country = ClientCountry.us if client_country_str.upper() == "US" else ClientCountry.uk
        currency = "USD" if client_country == ClientCountry.us else "GBP"

        departments_str = classification.get("detected_departments", ["revenue", "clinical", "compliance"])
        departments_str = ",".join(departments_str)

        metadata = RFPMetadata(
            ticket_id=ticket.ticket_id,
            client_name=classification.get("rfp_summary", "")[:100],
            client_country=client_country,
            program_type="",
            covered_population=0,
            deadline="",
            budget_range="",
            departments_needed=departments_str,
            readability_score=readability.get("flesch_reading_ease", 0.0),
            currency=currency,
            raw_text_snippet=markdown_text[:500] if markdown_text else "",
            is_informal=classification.get("is_informal", False),
        )
        db_session.add(metadata)
        db_session.commit()

        # ── Step 5: Workers departamentales ──
        detected_depts = classification.get("detected_departments", ["revenue", "clinical", "compliance"])
        worker_results: dict[str, Any] = {}

        for dept_id_str in detected_depts:
            dept_id = DepartmentId(dept_id_str)

            if dept_id == DepartmentId.revenue:
                result = run_revenue_worker(markdown_text, currency)
            elif dept_id == DepartmentId.clinical:
                result = run_clinical_worker(markdown_text)
            elif dept_id == DepartmentId.compliance:
                result = run_compliance_worker(markdown_text, country=client_country)
            else:
                continue

            worker_results[dept_id_str] = result

            section = DepartmentSection(
                ticket_id=ticket.ticket_id,
                department_id=dept_id,
                key_aspects=json.dumps(result.get("key_aspects", [])),
                draft_content=result.get("draft_content", ""),
                evaluation_results=json.dumps(result.get("evaluation", {})),
                contains_phi=False,
            )
            db_session.add(section)

        db_session.commit()

        # ── Step 6: Sintetizar ──
        synthesis = synthesize_summary(markdown_text, worker_results, currency)

        # ── Step 7: Finalizar ──
        ticket.status = TicketStatus.intake_complete
        ticket.updated_at = datetime.now(timezone.utc)
        db_session.add(ticket)
        db_session.commit()

        return {
            "ticket_id": ticket.ticket_id,
            "status": "intake_complete",
            "classification": {
                "is_rfp": classification["is_rfp"],
                "confidence": classification["confidence"],
                "reason": classification["reason"],
            },
            "metadata": {
                "client_country": client_country.value,
                "currency": currency,
                "readability": readability.get("flesch_reading_ease"),
                "departments": detected_depts,
            },
            "worker_results": {
                dept: {
                    "key_aspects_count": len(res.get("key_aspects", [])),
                    "open_questions_count": len(res.get("open_questions", [])),
                }
                for dept, res in worker_results.items()
            },
            "synthesis": synthesis.get("executive_summary", ""),
        }

    except Exception as exc:
        ticket.status = TicketStatus.needs_human_review
        ticket.error_message = f"Pipeline error: {type(exc).__name__}: {exc}"
        ticket.updated_at = datetime.now(timezone.utc)
        db_session.add(ticket)
        db_session.commit()

        return {
            "ticket_id": ticket.ticket_id,
            "status": "error",
            "error": ticket.error_message,
        }