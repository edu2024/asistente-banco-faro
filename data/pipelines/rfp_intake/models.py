"""
Models — Entidades SQLModel para el pipeline RFP Intake (Parte 1).

Persistimos Ticket, RFPMetadata y DepartmentSection en PostgreSQL (Supabase)
via la capa SQLModel existente. Nunca almacenamos PHI en estas tablas.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from enum import Enum
from typing import Optional

from sqlmodel import Field, SQLModel


# ── Enums ─────────────────────────────────────

class TicketStatus(str, Enum):
    """Estados del ticket por parte (Parte 1 del Hito 9)."""
    analyzing = "analyzing"
    discarded = "discarded"
    intake_complete = "intake_complete"
    # Parte 2
    drafting = "drafting"
    under_evaluation = "under_evaluation"
    needs_human_review = "needs_human_review"
    # Parte 3
    waiting_for_approval = "waiting_for_approval"
    done = "done"


class ClientCountry(str, Enum):
    us = "US"
    uk = "UK"


class ProgramType(str, Enum):
    occupational_health = "occupational_health"
    corporate_wellness = "corporate_wellness"
    referral_network = "referral_network"


class DepartmentId(str, Enum):
    revenue = "revenue"
    clinical = "clinical"
    compliance = "compliance"


class ApprovalStatus(str, Enum):
    pending = "pending"
    approved = "approved"
    rejected = "rejected"


# ── Tablas ────────────────────────────────────

class Ticket(SQLModel, table=True):
    """Ticket de RFP — el objeto central del pipeline."""

    __tablename__ = "rfp_tickets"

    ticket_id: str = Field(
        default_factory=lambda: f"HC-{uuid.uuid4().hex[:8].upper()}",
        primary_key=True,
    )
    rfp_id: str = Field(default="", description="ID externo de la RFP")
    status: TicketStatus = Field(default=TicketStatus.analyzing)
    raw_pdf_path: str = Field(default="", description="Ruta al PDF subido")
    classification_result: str = Field(
        default="", description="Resultado del clasificador (accepted/rejected)"
    )
    classification_reason: str = Field(
        default="", description="Razón de la clasificación"
    )
    phi_detected: bool = Field(
        default=False, description="Indica si se detectó PHI en el documento"
    )
    error_message: str = Field(default="", description="Mensaje de error si algo falla")
    created_at: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc)
    )
    updated_at: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc),
        sa_column_kwargs={"onupdate": lambda: datetime.now(timezone.utc)},
    )


class RFPMetadata(SQLModel, table=True):
    """Metadatos extraídos de la RFP. Sin PHI."""

    __tablename__ = "rfp_metadata"

    id: int | None = Field(default=None, primary_key=True)
    ticket_id: str = Field(foreign_key="rfp_tickets.ticket_id", index=True)
    client_name: str = Field(default="")
    client_country: ClientCountry = Field(default=ClientCountry.us)
    program_type: str = Field(default="")
    covered_population: int = Field(default=0, description="Número de empleados/estudiantes")
    deadline: str = Field(default="", description="Fecha límite como string")
    budget_range: str = Field(default="", description="Rango presupuestario")
    departments_needed: str = Field(
        default="revenue,clinical,compliance",
        description="Departamentos a activar, separados por coma",
    )
    readability_score: float = Field(default=0.0, description="Puntuación de legibilidad")
    currency: str = Field(default="USD", description="USD o GBP")
    raw_text_snippet: str = Field(
        default="", description="Fragmento del texto original (sin PHI)"
    )
    is_informal: bool = Field(default=False, description="Indica si es RFP informal")


class DepartmentSection(SQLModel, table=True):
    """Análisis por departamento de la RFP."""

    __tablename__ = "rfp_department_sections"

    id: int | None = Field(default=None, primary_key=True)
    ticket_id: str = Field(foreign_key="rfp_tickets.ticket_id", index=True)
    department_id: DepartmentId
    key_aspects: str = Field(
        default="", description="Aspectos clave relevantes al departamento"
    )
    draft_content: str = Field(default="", description="Borrador (Parte 2)")
    evaluation_results: str = Field(
        default="", description="Resultados de evaluación (JSON)"
    )
    contains_phi: bool = Field(default=False, description="Bandera PHI que compliance puede marcar")
    approval_status: ApprovalStatus = Field(default=ApprovalStatus.pending)
    approver: str = Field(default="", description="Nombre del aprobador (Parte 3)")
    approved_at: datetime | None = Field(default=None)


class FinalDocument(SQLModel, table=True):
    """Documento final generado (Parte 3)."""

    __tablename__ = "rfp_final_documents"

    id: int | None = Field(default=None, primary_key=True)
    ticket_id: str = Field(foreign_key="rfp_tickets.ticket_id", index=True)
    sections: str = Field(default="", description="Secciones del documento (JSON)")
    currency: str = Field(default="USD")
    generated_at: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc)
    )