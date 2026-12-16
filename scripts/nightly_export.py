#!/usr/bin/env python3
"""
scripts/nightly_export.py — Script nocturno de telemetría (Ticket #DEV-53).

Ejecución independiente (no en hilo FastAPI):
    python scripts/nightly_export.py

Anulación de fecha (para pruebas):
    TARGET_DATE=2025-01-15 python scripts/nightly_export.py

Flujo:
  1. Resolver target_date (TARGET_DATE env o ayer UTC)
  2. Verificar distributed lock (processing)
  3. Verificar idempotencia (completed para la fecha)
  4. Crear job_runs → mark_processing
  5. Exportar telemetry_events a CSV (si no existe)
  6. Lanzar subprocess del pipeline
  7. mark_completed
  8. En caso de error → mark_failed
"""

from __future__ import annotations

import csv
import logging
import os
import subprocess
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

# Asegurar que el proyecto está en el path
RAIZ = Path(__file__).resolve().parent.parent
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))

from dotenv import load_dotenv
from services.job_runner import (
    create_run,
    has_completed_for_date,
    has_processing_lock,
    mark_completed,
    mark_failed,
    mark_processing,
)

# Cargar variables de entorno
load_dotenv()

# ── Configuración ─────────────────────────────

JOB_NAME = "nightly_export"
CSV_DIR = RAIZ / "data" / "raw"

# Comando del pipeline del Hito 6. Ajustar si el entry point difiere.
PIPELINE_CMD = [sys.executable, "-m", "data.pipelines.telemetry_kpi_daily.run", "--no-prefect"]

# ── Logging ───────────────────────────────────

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s UTC %(levelname)s %(message)s",
    datefmt="%Y-%m-%dT%H:%M:%SZ",
)
logging.Formatter.converter = lambda *args: datetime.now(timezone.utc).timetuple()
logger = logging.getLogger(JOB_NAME)


# ── Helpers ────────────────────────────────────

def _resolve_target_date() -> date:
    """
    Retorna la fecha objetivo.
    - Si TARGET_DATE está definido, lo usa.
    - Si no, retorna ayer en UTC.
    """
    override = os.getenv("TARGET_DATE")
    if override:
        try:
            return date.fromisoformat(override)
        except ValueError:
            logger.error("TARGET_DATE inválido: %s. Usar formato YYYY-MM-DD.", override)
            sys.exit(1)
    return datetime.now(timezone.utc).date() - timedelta(days=1)


def _export_csv(target_date: date) -> Path:
    """
    Exporta telemetry_events de la base de datos a CSV.

    Usa SQLAlchemy para leer la BD y escribir el archivo.
    Solo escribe si el archivo no existe (idempotencia de archivo).
    """
    csv_path = CSV_DIR / f"telemetry_{target_date.isoformat()}.csv"

    if csv_path.exists():
        logger.info("CSV ya existe: %s. Omitiendo exportación.", csv_path.name)
        return csv_path

    logger.info("Exportando telemetry_events para %s a %s", target_date, csv_path.name)

    from sqlalchemy import create_engine, text

    db_url = os.getenv("DATABASE_URL")
    if not db_url:
        raise ValueError("DATABASE_URL no está configurada")

    engine = create_engine(db_url)
    query = text("""
        SELECT event_id, timestamp, session_id, user_id,
               event_type, schema_version, properties
        FROM telemetry_events
        WHERE timestamp::date = :target_date
        ORDER BY timestamp
    """)

    csv_path.parent.mkdir(parents=True, exist_ok=True)

    with engine.connect() as conn:
        result = conn.execute(query, {"target_date": target_date})
        rows = result.fetchall()
        columns = result.keys()

    with open(csv_path, "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(columns)
        writer.writerows(rows)

    logger.info("Exportadas %d filas a %s", len(rows), csv_path.name)
    return csv_path


def _run_pipeline() -> None:
    """Ejecuta el subprocess del pipeline de datos.

    Lanza el pipeline del Hito 6 como subproceso independiente.
    """
    logger.info("Lanzando pipeline: %s", " ".join(PIPELINE_CMD))
    result = subprocess.run(
        PIPELINE_CMD,
        cwd=RAIZ,
        capture_output=True,
        text=True,
        timeout=1800,  # 30 minutos máx
    )
    if result.returncode != 0:
        logger.error("Pipeline falló (exit=%d): %s", result.returncode, result.stderr.strip())
        raise RuntimeError(f"Pipeline exit code {result.returncode}: {result.stderr.strip()}")
    logger.info("Pipeline completado exitosamente")


# ── Main ──────────────────────────────────────

def main() -> None:
    target_date = _resolve_target_date()
    logger.info("status=started target_date=%s", target_date)

    # ── 1. Verificar distributed lock ──────────
    if has_processing_lock(JOB_NAME):
        logger.info("status=cancelled reason=processing_lock")
        return

    # ── 2. Verificar idempotencia ──────────────
    if has_completed_for_date(JOB_NAME, target_date):
        logger.info("status=skipped reason=duplicate target_date=%s", target_date)
        return

    # ── 3. Crear registro y marcar processing ────
    run_id = create_run(JOB_NAME, target_date)
    mark_processing(run_id)

    try:
        # ── 4. Exportar CSV ──────────────────────
        _export_csv(target_date)

        # ── 5. Lanzar pipeline ────────────────────
        _run_pipeline()

        # ── 6. Marcar completed ───────────────────
        mark_completed(run_id)
        logger.info("status=completed target_date=%s", target_date)

    except Exception as exc:
        logger.error("status=failed error=%s", exc)
        mark_failed(run_id, str(exc))
        sys.exit(1)
    # finally implícito: si mark_processing se ejecutó y luego fallamos
    # antes de mark_completed/mark_failed, la excepción capturada arriba
    # llama a mark_failed, así que nunca quedamos en processing zombi.


if __name__ == "__main__":
    main()