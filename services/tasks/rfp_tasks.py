"""
services/tasks/rfp_tasks.py — Tareas asíncronas del pipeline RFP Intake.

generate_report_task:
    Ejecuta run_pipeline_graph de forma asíncrona con Celery.
    Retry con backoff exponencial (10 s, 20 s, 40 s).
    Tras 3 fallos escribe en la Dead-Letter Queue (DLQ).
"""

from __future__ import annotations

import logging
import os
import time
import traceback
from datetime import datetime, timezone

from sqlmodel import Session, create_engine

from data.pipelines.rfp_intake.graph import run_pipeline_graph
from data.pipelines.rfp_intake.models import Ticket, TicketStatus
from services.celery_app import celery_app
from services.dlq import record_dlq_entry

logger = logging.getLogger(__name__)

# ── Database engine (compartido con el worker) ──
# La URL se lee de DATABASE_URL (configurada en el entorno del worker)
DATABASE_URL = os.environ.get(
    "DATABASE_URL",
    "postgresql://postgres:postgres@localhost:5432/asistente_banco_faro",
)
engine = create_engine(DATABASE_URL, echo=False)


@celery_app.task(
    bind=True,
    max_retries=3,
    default_retry_delay=10,
    acks_late=True,
    reject_on_worker_lost=True,
    serializer="json",
)
def generate_report_task(self, ticket_id: str, pdf_path: str) -> dict:
    """
    Ejecuta el pipeline completo de RFP Intake de forma asíncrona.

    La carga útil del mensaje contiene solo identificadores ligeros
    (ticket_id, pdf_path), no el contenido completo del archivo.

    Args:
        ticket_id: ID del ticket a procesar (ej. HC-ABC12345).
        pdf_path: Ruta absoluta al archivo PDF subido.

    Returns:
        Dict con el resultado del pipeline.

    Raises:
        self.retry: si falla (backoff exponencial: 10, 20, 40 s).
    """
    started = time.monotonic()
    attempt = self.request.retries + 1

    try:
        with Session(engine) as session:
            result = run_pipeline_graph(
                ticket_id=ticket_id,
                pdf_path=pdf_path,
                db_session=session,
            )

        duration_ms = int((time.monotonic() - started) * 1000)
        logger.info(
            "task_id=%s attempt=%s status=success duration_ms=%s",
            self.request.id, attempt, duration_ms,
        )
        return result

    except Exception as exc:
        duration_ms = int((time.monotonic() - started) * 1000)
        logger.error(
            "task_id=%s attempt=%s status=failure duration_ms=%s error=%s",
            self.request.id, attempt, duration_ms, exc,
        )

        if attempt < self.max_retries:
            countdown = 10 * (2 ** self.request.retries)  # 10, 20, 40 seconds
            logger.warning(
                "task_id=%s attempt=%s status=retry countdown=%ds",
                self.request.id, attempt, countdown,
            )
            raise self.retry(exc=exc, countdown=countdown)

        # ── Dead-Letter Queue — último fallo (MaxRetriesExceededError) ──
        logger.error(
            "task_id=%s attempt=%s status=dlq",
            self.request.id, attempt,
        )

        try:
            record_dlq_entry(
                task_id=self.request.id,
                task_name="generate_report_task",
                attempt=attempt,
                error_message=f"{type(exc).__name__}: {exc}\n{traceback.format_exc()}",
            )
        except Exception as dlq_err:
            logger.error(
                "task_id=%s dlq_write_error=%s", self.request.id, dlq_err,
            )

        # Actualizar estado del ticket a error
        try:
            with Session(engine) as session:
                ticket = session.get(Ticket, ticket_id)
                if ticket:
                    ticket.status = TicketStatus.under_evaluation
                    ticket.error_message = f"{type(exc).__name__}: {exc}"
                    session.add(ticket)
                    session.commit()
        except Exception as db_err:
            logger.error(
                "task_id=%s db_update_error=%s", self.request.id, db_err,
            )

        raise


# ── Tarea de la Parte 2: Generación de respuestas ────────────────────

@celery_app.task(
    bind=True,
    max_retries=3,
    default_retry_delay=10,
    acks_late=True,
    reject_on_worker_lost=True,
    serializer="json",
)
def generate_response_task(self, ticket_id: str) -> dict:
    """
    Ejecuta la Parte 2 del pipeline RFP (generación de respuestas).

    Lee los resultados de la Parte 1 desde la DB, ejecuta el ciclo
    generador-evaluador para cada departamento y persiste los resultados.

    Args:
        ticket_id: ID del ticket en estado intake_complete.

    Returns:
        Dict con el handoff hacia la Parte 3.
    """
    started = time.monotonic()
    attempt = self.request.retries + 1

    try:
        with Session(engine) as session:
            ticket = session.get(Ticket, ticket_id)
            if not ticket:
                raise ValueError(f"Ticket {ticket_id} not found")

            from data.pipelines.rfp_response.orchestrator import run_pipeline_part2
            handoff = run_pipeline_part2(ticket)

            # Persistir drafts y evaluaciones
            for dept_data in handoff["departments"]:
                section = session.exec(
                    select(DepartmentSection).where(
                        DepartmentSection.ticket_id == ticket_id,
                        DepartmentSection.department_id == dept_data["department"],
                    )
                ).first()
                if section:
                    section.draft_content = dept_data["assigned_content"]
                    section.evaluation_results = json.dumps(dept_data["evaluation"])
                    section.contains_phi = dept_data["evaluation"]["compliance"]["contains_phi"]
                    section.needs_human_review = dept_data["needs_human_review"]
                    session.add(section)

            # Actualizar status del ticket
            ticket.status = TicketStatus(handoff["status"])
            session.add(ticket)
            session.commit()

        duration_ms = int((time.monotonic() - started) * 1000)
        logger.info(
            "task_id=%s name=generate_response attempt=%s status=success duration_ms=%s",
            self.request.id, attempt, duration_ms,
        )
        return handoff

    except Exception as exc:
        duration_ms = int((time.monotonic() - started) * 1000)
        logger.error(
            "task_id=%s name=generate_response attempt=%s status=failure "
            "duration_ms=%s error=%s",
            self.request.id, attempt, duration_ms, exc,
        )

        if attempt < self.max_retries:
            countdown = 10 * (2 ** self.request.retries)
            raise self.retry(exc=exc, countdown=countdown)

        # DLQ
        try:
            record_dlq_entry(
                task_id=self.request.id,
                task_name="generate_response_task",
                attempt=attempt,
                error_message=f"{type(exc).__name__}: {exc}\n{traceback.format_exc()}",
            )
        except Exception as dlq_err:
            logger.error("task_id=%s dlq_write_error=%s", self.request.id, dlq_err)

        # Marcar ticket como error
        try:
            with Session(engine) as session:
                ticket = session.get(Ticket, ticket_id)
                if ticket:
                    ticket.status = TicketStatus.under_evaluation
                    ticket.error_message = f"{type(exc).__name__}: {exc}"
                    session.add(ticket)
                    session.commit()
        except Exception as db_err:
            logger.error("task_id=%s db_update_error=%s", self.request.id, db_err)

        raise