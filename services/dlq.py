"""
services/dlq.py — Dead-Letter Queue para tareas fallidas de Celery.

Cuando una tarea agota todos sus reintentos, se registra aquí.
La tabla ``dlq_tasks`` se crea mediante migración (db/002_dlq_tasks.sql).
El modelo SQLModel se usa solo para lectura/inserción vía SQLAlchemy.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Optional

from sqlmodel import Field, Session, SQLModel, create_engine

import os

DATABASE_URL = os.environ.get(
    "DATABASE_URL",
    "postgresql://postgres:postgres@localhost:5432/asistente_banco_faro",
)
engine = create_engine(DATABASE_URL, echo=False)


class DLQEntry(SQLModel, table=True):
    """Registro de tarea fallida enviada a la Dead-Letter Queue."""

    __tablename__ = "dlq_tasks"

    id: int = Field(default=None, primary_key=True)  # SERIAL, autogenerado por DB
    task_id: str = Field(sa_column_kwargs={"unique": True}, description="UUID de la tarea Celery")
    task_name: str = Field(description="Nombre de la tarea, ej. generate_report")
    attempt: int = Field(description="Número de intento final (4º intento)")
    error_message: str = Field(default="", description="Último mensaje de excepción")
    created_at: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc),
    )


def record_dlq_entry(
    task_id: str,
    task_name: str,
    attempt: int,
    error_message: str,
) -> DLQEntry:
    """
    Inserta un registro en la tabla DLQ — llamado desde el handler
    MaxRetriesExceededError de la tarea.

    Args:
        task_id: UUID de la tarea Celery.
        task_name: Nombre de la tarea.
        attempt: Número de intentos realizados.
        error_message: Mensaje de error completo.

    Returns:
        La instancia DLQEntry creada.
    """
    entry = DLQEntry(
        task_id=task_id,
        task_name=task_name,
        attempt=attempt,
        error_message=error_message,
    )
    with Session(engine) as session:
        session.add(entry)
        session.commit()
        session.refresh(entry)
    return entry


def list_dlq_entries(limit: int = 50) -> list[DLQEntry]:
    """Lista las últimas entradas de la DLQ."""
    from sqlmodel import select

    with Session(engine) as session:
        statement = (
            select(DLQEntry)
            .order_by(DLQEntry.created_at.desc())
            .limit(limit)
        )
        return list(session.exec(statement).all())