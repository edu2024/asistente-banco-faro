"""
services/job_runner.py — Gestión del ciclo de vida de job_runs.

Proporciona funciones para crear, actualizar y consultar registros
de ejecución de trabajos nocturnos. Actúa como capa de persistencia
para scripts/nightly_export.py.

Máquina de estados:
  pending → processing → completed
                      ↘ failed

El estado 'processing' funciona como distributed lock: si una fila
con status='processing' existe para un job_name, otra instancia
debe abortar.
"""

from __future__ import annotations

import os
from datetime import date, datetime, timezone
from typing import Optional

from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine
from sqlalchemy.exc import SQLAlchemyError


# ── Conexión ──────────────────────────────────

def _get_engine() -> Engine:
    """Retorna el engine de base de datos desde DATABASE_URL."""
    url = os.getenv("DATABASE_URL")
    if not url:
        raise ValueError(
            "DATABASE_URL no está configurada. "
            "Defínela en .env o en variables de entorno."
        )
    return create_engine(url, pool_pre_ping=True)


# ── Funciones del ciclo de vida ──────────────

def create_run(job_name: str, target_date: date) -> int:
    """
    Crea un registro job_runs con status='pending' y retorna su id.

    Args:
        job_name: Identificador del trabajo (ej. 'nightly_export').
        target_date: Día calendario objetivo.

    Returns:
        id del registro creado.
    """
    engine = _get_engine()
    with engine.begin() as conn:
        result = conn.execute(
            text("""
                INSERT INTO job_runs (job_name, target_date, status)
                VALUES (:job_name, :target_date, 'pending')
                RETURNING id
            """),
            {"job_name": job_name, "target_date": target_date},
        )
        row = result.fetchone()
        if row is None:
            raise RuntimeError("No se pudo crear el registro job_runs")
        return row[0]


def mark_processing(run_id: int) -> None:
    """
    Transiciona un registro a 'processing' y fija started_at.

    Args:
        run_id: id del registro job_runs.
    """
    engine = _get_engine()
    with engine.begin() as conn:
        conn.execute(
            text("""
                UPDATE job_runs
                SET status = 'processing',
                    started_at = :now
                WHERE id = :run_id
            """),
            {"run_id": run_id, "now": datetime.now(timezone.utc)},
        )


def mark_completed(run_id: int) -> None:
    """
    Transiciona un registro a 'completed' y fija finished_at.

    Args:
        run_id: id del registro job_runs.
    """
    engine = _get_engine()
    with engine.begin() as conn:
        conn.execute(
            text("""
                UPDATE job_runs
                SET status = 'completed',
                    finished_at = :now
                WHERE id = :run_id
            """),
            {"run_id": run_id, "now": datetime.now(timezone.utc)},
        )


def mark_failed(run_id: int, error_message: str) -> None:
    """
    Transiciona un registro a 'failed' con mensaje de error.

    Args:
        run_id: id del registro job_runs.
        error_message: Descripción del error.
    """
    engine = _get_engine()
    with engine.begin() as conn:
        conn.execute(
            text("""
                UPDATE job_runs
                SET status = 'failed',
                    finished_at = :now,
                    error_message = :error_message
                WHERE id = :run_id
            """),
            {"run_id": run_id, "now": datetime.now(timezone.utc), "error_message": error_message},
        )


# ── Consultas ─────────────────────────────────

def has_processing_lock(job_name: str) -> bool:
    """
    Verifica si existe una ejecución en 'processing' para un job.

    Esto actúa como distributed lock: si retorna True, la nueva
    instancia debe abortar silenciosamente.

    Args:
        job_name: Identificador del trabajo.

    Returns:
        True si hay una fila con status='processing'.
    """
    engine = _get_engine()
    with engine.begin() as conn:
        result = conn.execute(
            text("""
                SELECT COUNT(1)
                FROM job_runs
                WHERE job_name = :job_name AND status = 'processing'
            """),
            {"job_name": job_name},
        )
        row = result.fetchone()
        return row[0] > 0 if row else False


def has_completed_for_date(job_name: str, target_date: date) -> bool:
    """
    Verifica si ya existe una ejecución completada para la fecha.

    Args:
        job_name: Identificador del trabajo.
        target_date: Día calendario a verificar.

    Returns:
        True si ya hay un registro 'completed' para (job_name, target_date).
    """
    engine = _get_engine()
    with engine.begin() as conn:
        result = conn.execute(
            text("""
                SELECT COUNT(1)
                FROM job_runs
                WHERE job_name = :job_name
                  AND target_date = :target_date
                  AND status = 'completed'
            """),
            {"job_name": job_name, "target_date": target_date},
        )
        row = result.fetchone()
        return row[0] > 0 if row else False


def get_run_status(run_id: int) -> Optional[dict]:
    """
    Obtiene el estado completo de una ejecución.

    Args:
        run_id: id del registro.

    Returns:
        Dict con los datos de la fila o None si no existe.
    """
    engine = _get_engine()
    with engine.begin() as conn:
        result = conn.execute(
            text("""
                SELECT id, job_name, target_date, status,
                       started_at, finished_at, error_message, created_at
                FROM job_runs
                WHERE id = :run_id
            """),
            {"run_id": run_id},
        )
        row = result.fetchone()
        if row is None:
            return None
        return dict(row._mapping)  # type: ignore