"""
services/tasks/rfp_tasks.py — Tareas asíncronas del pipeline RFP Intake.

generate_report:
    Ejecuta run_pipeline_graph de forma asíncrona con Celery.
    Retry con backoff exponencial (10 s, 20 s, 40 s).
    Tras 3 fallos escribe en la Dead-Letter Queue (DLQ).
"""

from __future__ import annotations

import logging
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
import os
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
def generate_report(self, ticket_id: str, pdf_path: str) -> dict:
    """
    Ejecuta el pipeline completo de RFP Intake de forma asíncrona.

    Args:
        ticket_id: ID del ticket a procesar (ej. HC-ABC12345).
        pdf_path: Ruta absoluta al archivo PDF subido.

    Returns:
        Dict con el resultado del pipeline.

    Raises:
        self.retry: si falla (backoff exponencial: 10, 20, 40 s).
    """
    attempt = self.request.retries + 1
    logger.info(
        "generate_report | task_id=%s ticket_id=%s attempt=%d",
        self.request.id,
        ticket_id,
        attempt,
    )

    try:
        with Session(engine) as session:
            result = run_pipeline_graph(
                ticket_id=ticket_id,
                pdf_path=pdf_path,
                db_session=session,
            )

        logger.info(
            "generate_report | task_id=%s ticket_id=%s status=%s",
            self.request.id,
            ticket_id,
            result.get("status", "unknown"),
        )
        return result

    except Exception as exc:
        logger.error(
            "generate_report | task_id=%s ticket_id=%s attempt=%d error=%s",
            self.request.id,
            ticket_id,
            attempt,
            str(exc),
        )

        if attempt < self.max_retries:
            backoff = self.default_retry_delay * (2 ** (attempt - 1))
            logger.warning(
                "generate_report | retrying in %ds (attempt %d/%d)",
                backoff,
                attempt,
                self.max_retries,
            )
            raise self.retry(exc=exc, countdown=backoff)

        # ── Dead-Letter Queue — último fallo ──
        logger.error(
            "generate_report | DLQ task_id=%s ticket_id=%s attempts=%d",
            self.request.id,
            ticket_id,
            attempt,
        )

        try:
            record_dlq_entry(
                task_id=self.request.id,
                task_name="generate_report",
                attempt=attempt,
                error_message=f"{type(exc).__name__}: {exc}\n{traceback.format_exc()}",
            )
        except Exception as dlq_err:
            logger.error(
                "generate_report | DLQ write failed: %s", dlq_err,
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
                "generate_report | DB update failed: %s", db_err,
            )

        raise