"""
rfp.py — Router FastAPI para el pipeline RFP Intake.

Endpoints:
  POST /api/rfp/upload   — Subir PDF, crear ticket y encolar tarea Celery (202 Accepted)
  GET  /api/rfp/{ticket_id}   — Consultar estado del ticket
  GET  /api/rfp/{ticket_id}/results  — Resultados completos del intake
  GET  /tasks/{task_id}   — Consultar estado de una tarea Celery
"""

from __future__ import annotations

import json
import os
import shutil
import uuid

from pydantic import BaseModel
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile, status
from sqlmodel import Session, select

# Intentar importar dependencias de la app existente
try:
    from services.agent.agent_mcp import RAIZ
    from src.utils import get_db_session  # Ajustar según la app existente
except ImportError:
    RAIZ = Path(__file__).resolve().parent.parent.parent.parent

from data.pipelines.rfp_intake.models import (
    DepartmentSection,
    FinalDocument,
    RFPMetadata,
    Ticket,
    TicketStatus,
)

from services.celery_app import celery_app
from services.tasks.rfp_tasks import generate_report_task

router = APIRouter(prefix="/api/rfp", tags=["rfp"])

# Directorio donde se almacenan los PDFs subidos
RFP_STORAGE = Path(os.getenv("RFP_STORAGE_DIR", str(RAIZ / "data" / "raw" / "rfp")))


def get_session() -> Session:
    """Obtiene la sesión de base de datos. Ajustar según la app existente."""
    # TODO: Reemplazar con la dependencia real de la app
    from sqlmodel import create_engine

    db_url = os.getenv(
        "DATABASE_URL",
        "postgresql://postgres:postgres@localhost:5432/healthcore",
    )
    engine = create_engine(db_url)
    return Session(engine)


# ── Mapeo de estados de Celery → estados públicos ──
# Contrato de API: pending, started, success, failure

STATUS_MAP = {
    "PENDING": "pending",
    "RECEIVED": "pending",
    "STARTED": "started",
    "SUCCESS": "success",
    "FAILURE": "failure",
    "REVOKED": "failure",
    "REJECTED": "failure",
    "RETRY": "pending",
    "IGNORED": "failure",
}


# ── Endpoints ──────────────────────────────────

@router.post("/upload", status_code=status.HTTP_202_ACCEPTED)
async def upload_rfp(
    file: UploadFile = File(...),
    session: Session = Depends(get_session),
) -> dict[str, Any]:
    """
    Sube un archivo PDF de RFP y encola su procesamiento asíncrono.

    - Valida que sea PDF
    - Guarda el archivo en data/raw/rfp/
    - Crea un Ticket con status='analyzing'
    - Encola la tarea ``generate_report`` en Celery
    - Retorna 202 con ``task_id`` y ``ticket_id`` para hacer polling

    Uso típico:
        ```
        curl -X POST -F "file=@rfp.pdf" http://localhost:8000/api/rfp/upload
        # → 202 {"ticket_id": "HC-…", "task_id": "…", "status": "processing"}

        curl http://localhost:8000/api/rfp/upload/tasks/<task_id>
        # → {"task_id": "…", "status": "started", ...}
        ```
    """
    # Validar tipo de archivo
    if not file.filename or not file.filename.lower().endswith(".pdf"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Solo se aceptan archivos PDF",
        )

    # Asegurar directorio de almacenamiento
    RFP_STORAGE.mkdir(parents=True, exist_ok=True)

    # Guardar archivo
    safe_filename = f"{uuid.uuid4().hex}_{file.filename}"
    pdf_path = RFP_STORAGE / safe_filename

    with open(pdf_path, "wb") as f:
        shutil.copyfileobj(file.file, f)

    # Crear ticket
    ticket = Ticket(
        rfp_id=file.filename,
        status=TicketStatus.analyzing,
        raw_pdf_path=str(pdf_path),
    )
    session.add(ticket)
    session.commit()
    session.refresh(ticket)

    # Encolar tarea asíncrona en Celery (pasa solo identificadores ligeros)
    task = generate_report_task.delay(ticket_id=ticket.ticket_id, pdf_path=str(pdf_path))

    return {
        "ticket_id": ticket.ticket_id,
        "task_id": task.id,
        "status": "processing",
        "detail": "Pipeline encolado para ejecución asíncrona",
    }


@router.get("/{ticket_id}")
async def get_ticket_status(
    ticket_id: str,
    session: Session = Depends(get_session),
) -> dict[str, Any]:
    """
    Obtiene el estado actual de un ticket.
    Útil para polling desde el frontend.
    """
    ticket = session.get(Ticket, ticket_id)
    if not ticket:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Ticket {ticket_id} no encontrado",
        )

    response: dict[str, Any] = {
        "ticket_id": ticket.ticket_id,
        "rfp_id": ticket.rfp_id,
        "status": ticket.status.value,
        "classification_result": ticket.classification_result,
        "classification_reason": ticket.classification_reason,
        "phi_detected": ticket.phi_detected,
        "error_message": ticket.error_message,
        "created_at": ticket.created_at.isoformat(),
        "updated_at": ticket.updated_at.isoformat(),
    }

    # Incluir metadatos si ya están disponibles
    if ticket.status in (TicketStatus.intake_complete, TicketStatus.needs_human_review, TicketStatus.discarded):
        metadata = session.exec(
            select(RFPMetadata).where(RFPMetadata.ticket_id == ticket_id)
        ).first()
        if metadata:
            response["metadata"] = {
                "client_country": metadata.client_country.value,
                "program_type": metadata.program_type,
                "covered_population": metadata.covered_population,
                "currency": metadata.currency,
                "readability_score": metadata.readability_score,
                "is_informal": metadata.is_informal,
            }

    return response


@router.get("/{ticket_id}/results")
async def get_ticket_results(
    ticket_id: str,
    session: Session = Depends(get_session),
) -> dict[str, Any]:
    """
    Obtiene los resultados completos del intake.
    """
    ticket = session.get(Ticket, ticket_id)
    if not ticket:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Ticket {ticket_id} no encontrado",
        )

    # Metadatos
    metadata = session.exec(
        select(RFPMetadata).where(RFPMetadata.ticket_id == ticket_id)
    ).first()

    # Secciones departamentales
    sections = session.exec(
        select(DepartmentSection).where(DepartmentSection.ticket_id == ticket_id)
    ).all()

    # Documento final
    final_doc = session.exec(
        select(FinalDocument).where(FinalDocument.ticket_id == ticket_id)
    ).first()

    result: dict[str, Any] = {
        "ticket_id": ticket.ticket_id,
        "status": ticket.status.value,
        "classification": {
            "result": ticket.classification_result,
            "reason": ticket.classification_reason,
            "phi_detected": ticket.phi_detected,
        },
        "metadata": None,
        "departments": [],
        "final_document": None,
    }

    if metadata:
        result["metadata"] = {
            "client_name": metadata.client_name,
            "client_country": metadata.client_country.value,
            "program_type": metadata.program_type,
            "covered_population": metadata.covered_population,
            "deadline": metadata.deadline,
            "budget_range": metadata.budget_range,
            "currency": metadata.currency,
            "readability_score": metadata.readability_score,
            "is_informal": metadata.is_informal,
        }

    if sections:
        result["departments"] = [
            {
                "department_id": section.department_id.value,
                "key_aspects": json.loads(section.key_aspects) if section.key_aspects else [],
                "evaluation": json.loads(section.evaluation_results) if section.evaluation_results else {},
                "contains_phi": section.contains_phi,
                "approval_status": section.approval_status.value,
                "approver": section.approver,
            }
            for section in sections
        ]

    if final_doc:
        result["final_document"] = {
            "sections": json.loads(final_doc.sections) if final_doc.sections else {},
            "currency": final_doc.currency,
            "generated_at": final_doc.generated_at.isoformat(),
        }

    return result


# ── Endpoint de estado de tarea ────────────────

@router.get("/tasks/{task_id}")
async def get_task_status(
    task_id: str,
) -> dict[str, Any]:
    """
    Consulta el estado de una tarea Celery encolada.

    Mapea el estado interno de Celery a valores públicos legibles:
      PENDING → pending
      RECEIVED → received
      STARTED → started
      SUCCESS → success
      FAILURE → failure
      REVOKED → revoked
      REJECTED → rejected
      RETRY → retry

    Args:
        task_id: ID de la tarea Celery (UUID).

    Returns:
        Dict con task_id, status, result (si success) o error (si failure).
    """
    try:
        async_result = celery_app.AsyncResult(task_id)
    except Exception:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Task {task_id} no encontrada",
        )

    celery_state = async_result.state
    public_status = STATUS_MAP.get(celery_state, "unknown")

    response: dict[str, Any] = {
        "task_id": task_id,
        "status": public_status,
        "result": None,
    }

    if async_result.successful():
        response["result"] = async_result.result
    elif async_result.failed():
        # Extraer mensaje de error legible
        try:
            exc = async_result.result
            response["result"] = str(exc)
        except Exception:
            response["result"] = "Unknown failure"

    if async_result.date_done:
        response["date_done"] = async_result.date_done.isoformat()

    return response


# ── Endpoints de la Parte 2 (generación de respuestas) ─────────────────

@router.post("/{ticket_id}/generate")
async def generate_responses(
    ticket_id: str,
    session: Session = Depends(get_session),
) -> dict[str, Any]:
    """
    Inicia la Parte 2 del pipeline: generación de respuestas por departamento.

    Requiere que el ticket esté en estado ``intake_complete``.
    Ejecuta el ciclo generador-evaluador para cada departamento involucrado
    y produce el handoff para la Parte 3 (aprobación).

    Returns:
        Dict con ticket_id, new_status, departments, handoff resumido.
    """
    ticket = session.get(Ticket, ticket_id)
    if not ticket:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Ticket {ticket_id} no encontrado",
        )

    if ticket.status != TicketStatus.intake_complete:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"Ticket {ticket_id} está en estado '{ticket.status.value}', "
                "se requiere 'intake_complete' para generar respuestas."
            ),
        )

    # ── Obtener metadatos ───────────────────────
    metadata = session.exec(
        select(RFPMetadata).where(RFPMetadata.ticket_id == ticket_id)
    ).first()
    client_country = metadata.client_country.value if metadata else "US"
    currency = metadata.currency if metadata else "USD"

    # ── Obtener secciones departamentales ───────
    sections = session.exec(
        select(DepartmentSection).where(DepartmentSection.ticket_id == ticket_id)
    ).all()

    dept_key_aspects: dict[str, list[str]] = {}
    for sec in sections:
        aspects = json.loads(sec.key_aspects) if sec.key_aspects else []
        dept_key_aspects[sec.department_id] = aspects

    # ── Ejecutar pipeline ───────────────────────
    from data.pipelines.rfp_response.orchestrator import run_pipeline_part2

    # Asignamos los datos necesarios al ticket
    rfp_summary = ""
    if metadata:
        # El resumen vendría del synthesizer de Parte 1
        pass

    # Para este endpoint síncrono, ejecutamos inline:
    # En producción, esto debería ir a Celery (ver tarea abajo)
    try:
        handoff = run_pipeline_part2(ticket)
    except ValueError as e:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(e),
        )

    # ── Persistir resultados ────────────────────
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

    session.add(ticket)
    session.commit()

    return {
        "ticket_id": ticket.ticket_id,
        "new_status": ticket.status.value,
        "departments": [
            {
                "department": d["department"],
                "overall_pass": d["evaluation"]["overall_pass"],
                "needs_human_review": d["needs_human_review"],
            }
            for d in handoff["departments"]
        ],
    }


@router.post("/{ticket_id}/generate/async")
async def generate_responses_async(
    ticket_id: str,
    session: Session = Depends(get_session),
) -> dict[str, Any]:
    """
    Encola la Parte 2 como tarea Celery asíncrona.

    Similar a ``POST /upload``, retorna 202 con ``task_id`` para polling.
    """
    ticket = session.get(Ticket, ticket_id)
    if not ticket:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Ticket {ticket_id} no encontrado",
        )

    if ticket.status != TicketStatus.intake_complete:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"Ticket {ticket_id} está en estado '{ticket.status.value}', "
                "se requiere 'intake_complete'."
            ),
        )

    # Encolar tarea (crear función en services/tasks/rfp_tasks.py)
    from services.tasks.rfp_tasks import generate_response_task
    task = generate_response_task.delay(ticket_id=ticket.ticket_id)

    return {
        "ticket_id": ticket.ticket_id,
        "task_id": task.id,
        "status": "processing",
        "detail": "Pipeline Parte 2 encolado para ejecución asíncrona",
    }


# ── Endpoints de la Parte 3 (aprobación y cierre) ──────────────────

from data.pipelines.rfp_produce.checkpointer import get_checkpointer
from data.pipelines.rfp_produce.models import (
    DepartmentApprovalStatus,
    ProduceState,
    ResumePayload,
    TicketProduceStatus,
)
from data.pipelines.rfp_produce.orchestrator import (
    run_pipeline_part3,
    resume_and_continue,
)


def _require_produce_state(ticket_id: str) -> ProduceState:
    """Carga el ProduceState desde el checkpointer o lanza 404."""
    cp = get_checkpointer()
    thread_id = cp.global_thread_id(ticket_id)
    state = cp.load(thread_id)
    if state is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Ticket {ticket_id} no tiene estado de producción. "
                   "Ejecute POST /api/rfp/{ticket_id}/produce primero.",
        )
    return state


class ApproveRequest(BaseModel):
    """Cuerpo para approve/reject/request-changes."""
    department: str
    actor: str
    comment: str = ""
    requested_changes: str = ""


@router.post("/{ticket_id}/produce")
async def start_produce(
    ticket_id: str,
) -> dict[str, Any]:
    """
    Inicia la Parte 3 del pipeline para un ticket (aprobación y cierre).

    Construye el ``ProduceState`` a partir de los datos del ticket
    (departments, evaluations, etc.) y lo persiste en el checkpointer.
    Retorna el estado inicial con el primer departamento interrumpido.

    Requires: ticket en estado ``responses_generated`` (Parte 2 completada).

    Returns:
        Dict con ticket_id, status, active_interrupt, departments.
    """
    cp = get_checkpointer()
    thread_id = cp.global_thread_id(ticket_id)

    # Verificar si ya existe un estado
    existing = cp.load(thread_id)
    if existing is not None:
        return {
            "ticket_id": ticket_id,
            "status": existing.status,
            "active_interrupt": existing.active_interrupt,
            "departments": {
                dept: status.value if isinstance(status, DepartmentApprovalStatus) else status
                for dept, status in existing.departments.items()
            },
            "phi_detected": existing.phi_detected_any,
            "detail": "Pipeline ya iniciado. Use GET /produce-status para más detalles.",
        }

    # Construir handoff desde datos del ticket
    session = get_session()
    try:
        ticket = session.get(Ticket, ticket_id)
        if not ticket:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Ticket {ticket_id} no encontrado",
            )

        metadata = session.exec(
            select(RFPMetadata).where(RFPMetadata.ticket_id == ticket_id)
        ).first()

        sections = session.exec(
            select(DepartmentSection).where(DepartmentSection.ticket_id == ticket_id)
        ).all()

        # Construir handoff dict
        departments: list[str] = []
        department_drafts: dict[str, str] = {}
        department_evaluations: dict[str, dict] = {}
        department_summaries: dict[str, str] = {}

        for sec in sections:
            dept = sec.department_id
            departments.append(dept)
            department_drafts[dept] = sec.draft_content or ""
            eval_data = json.loads(sec.evaluation_results) if sec.evaluation_results else {}
            department_evaluations[dept] = eval_data
            department_summaries[dept] = f"Executive summary for {dept}."

        handoff = {
            "ticket_id": ticket.ticket_id,
            "client_country": metadata.client_country.value if metadata else "US",
            "currency": metadata.currency if metadata else "USD",
            "departments": departments,
            "department_drafts": department_drafts,
            "department_evaluations": department_evaluations,
            "department_summaries": department_summaries,
            "clinical_capacity": getattr(metadata, "clinical_capacity", 50000),
            "covered_population": getattr(metadata, "covered_population", 45000),
            "baa_clause_present": not ticket.phi_detected,
            "phi_detected_any": ticket.phi_detected or False,
        }

        state = run_pipeline_part3(handoff, checkpointer=cp)
    finally:
        session.close()

    return {
        "ticket_id": ticket_id,
        "status": state.status,
        "active_interrupt": state.active_interrupt,
        "phi_detected": state.phi_detected_any,
        "departments": {
            dept: status.value if isinstance(status, DepartmentApprovalStatus) else status
            for dept, status in state.departments.items()
        },
        "detail": "Pipeline Parte 3 iniciado. Use POST /approve, /reject o /request-changes.",
    }


@router.post("/{ticket_id}/approve")
async def approve_department(
    ticket_id: str,
    body: ApproveRequest,
) -> dict[str, Any]:
    """
    Aprueba un departamento.

    Body: {"department": "revenue", "actor": "Tom Callahan", "comment": "OK"}
    """
    return _apply_resume(ticket_id, body, DepartmentApprovalStatus.approved)


@router.post("/{ticket_id}/reject")
async def reject_department(
    ticket_id: str,
    body: ApproveRequest,
) -> dict[str, Any]:
    """
    Rechaza un departamento → el ticket se descarta.

    Body: {"department": "revenue", "actor": "Tom Callahan", "comment": "No viable"}
    """
    return _apply_resume(ticket_id, body, DepartmentApprovalStatus.rejected)


@router.post("/{ticket_id}/request-changes")
async def request_changes(
    ticket_id: str,
    body: ApproveRequest,
) -> dict[str, Any]:
    """
    Solicita cambios en un departamento.

    Body: {"department": "clinical", "actor": "Dr. Marcus Reid",
           "comment": "Need detail", "requested_changes": "Add section 2.4"}
    """
    return _apply_resume(ticket_id, body, DepartmentApprovalStatus.changes_requested)


def _apply_resume(
    ticket_id: str,
    body: ApproveRequest,
    decision: DepartmentApprovalStatus,
) -> dict[str, Any]:
    """Aplica un resume al estado de producción."""
    cp = get_checkpointer()
    state = _require_produce_state(ticket_id)

    resume = ResumePayload(
        department=body.department,
        decision=decision,
        actor=body.actor,
        comment=body.comment,
        requested_changes=body.requested_changes,
    )

    try:
        state = resume_and_continue(state, resume, checkpointer=cp)
    except (ValueError, RuntimeError) as e:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(e),
        )

    return _produce_status_response(state)


@router.get("/{ticket_id}/produce-status")
async def get_produce_status(
    ticket_id: str,
) -> dict[str, Any]:
    """
    Obtiene el estado actual del pipeline de producción (Parte 3).

    Returns:
        Dict con ticket_id, status, departments, arbitration_results,
        trace resumido, final_document (si existe).
    """
    state = _require_produce_state(ticket_id)
    return _produce_status_response(state)


def _produce_status_response(state: ProduceState) -> dict[str, Any]:
    """Construye la respuesta estandarizada para el estado de producción."""
    response: dict[str, Any] = {
        "ticket_id": state.ticket_id,
        "status": state.status,
        "active_interrupt": state.active_interrupt,
        "phi_detected": state.phi_detected_any,
        "error_message": state.error_message,
        "iteration_count": state.iteration_count,
        "departments": {
            dept: status.value if isinstance(status, DepartmentApprovalStatus) else status
            for dept, status in state.departments.items()
        },
        "approval_comments": state.approval_comments,
        "trace_summary": {
            "total_entries": len(state.trace),
            "agents": list({t.agent for t in state.trace}),
        },
    }

    if state.final_document:
        response["final_document"] = state.final_document

    if state.arbitration_results:
        response["arbitration_results"] = [
            {
                "conflict_id": r.conflict_id,
                "departments": r.departments,
                "arbiter": r.arbiter,
                "resolution": r.resolution,
                "next_action": r.next_action,
            }
            for r in state.arbitration_results
        ]

    return response