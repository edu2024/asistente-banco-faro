#!/usr/bin/env python3
"""
rfp_intake_smoke.py — Smoke test CLI para el pipeline RFP Intake.

Uso:
    python scripts/rfp_intake_smoke.py [--pdf RUTA_AL_PDF] [--db URL_DB]

Ejemplos:
    python scripts/rfp_intake_smoke.py
    python scripts/rfp_intake_smoke.py --pdf data/raw/rfp/healthcore-request-1.pdf
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

# Asegurar que el proyecto está en el path
RAIZ = Path(__file__).resolve().parent.parent
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))

from dotenv import load_dotenv
from sqlmodel import Session, create_engine

from data.pipelines.rfp_intake.models import (
    DepartmentSection,
    RFPMetadata,
    Ticket,
    TicketStatus,
)
from data.pipelines.rfp_intake.graph import run_pipeline_graph


def main():
    parser = argparse.ArgumentParser(description="Smoke test del pipeline RFP Intake")
    parser.add_argument(
        "--pdf",
        type=str,
        default=None,
        help="Ruta al archivo PDF de prueba",
    )
    parser.add_argument(
        "--db",
        type=str,
        default=None,
        help="URL de la base de datos (opcional, default de DATABASE_URL o SQLite)",
    )
    parser.add_argument(
        "--no-persist",
        action="store_true",
        help="No persistir en DB (solo prueba el pipeline en memoria)",
    )
    args = parser.parse_args()

    load_dotenv()

    # Determinar PDF de prueba
    pdf_path = args.pdf
    if not pdf_path:
        # Buscar PDFs de ejemplo
        candidates = sorted(Path(RAIZ / "data" / "raw" / "rfp").glob("*.pdf"))
        if candidates:
            pdf_path = str(candidates[0])
        else:
            print("❌ No se encontró PDF. Usa --pdf para especificar uno.")
            sys.exit(1)

    pdf_path = str(Path(pdf_path).resolve())
    if not os.path.exists(pdf_path):
        print(f"❌ PDF no encontrado: {pdf_path}")
        sys.exit(1)

    print(f"📄 PDF: {pdf_path}")
    print(f"📏 Tamaño: {os.path.getsize(pdf_path):,} bytes")

    # Configurar DB
    db_url = args.db or os.getenv("DATABASE_URL", "sqlite:///rfp_smoke.db")
    engine = create_engine(db_url)

    if args.no_persist:
        print("🧪 Modo: sin persistencia (solo prueba de pipeline)")
        # Crear tablas temporales
        from data.pipelines.rfp_intake.models import SQLModel
        SQLModel.metadata.create_all(engine)

    # Crear ticket
    session = Session(engine)
    ticket = Ticket(rfp_id=Path(pdf_path).name, status=TicketStatus.analyzing, raw_pdf_path=pdf_path)
    session.add(ticket)
    session.commit()
    session.refresh(ticket)

    print(f"🎫 Ticket: {ticket.ticket_id}")
    print(f"⚙️  Ejecutando pipeline...\n")

    try:
        result = run_pipeline_graph(ticket.ticket_id, pdf_path, session)
    except Exception as exc:
        print(f"❌ Error en pipeline: {exc}")
        import traceback
        traceback.print_exc()
        sys.exit(1)

    # Mostrar resultados
    print("=" * 60)
    print("RESULTADOS DEL PIPELINE")
    print("=" * 60)

    status = result.get("status", "unknown")
    if status == "intake_complete":
        print(f"✅ Estado: intake_complete")
    elif status == "error":
        print(f"❌ Error: {result.get('error', 'unknown')}")
    else:
        print(f"⚠️  Estado: {status}")

    # Clasificación
    classification = result.get("classification", {})
    if classification:
        print(f"\n📋 Clasificación:")
        print(f"   RFP: {'✅' if classification.get('is_rfp') else '❌'} "
              f"(confianza: {classification.get('confidence', 0):.2f})")
        print(f"   Razón: {classification.get('reason', 'N/A')}")

    # Workers
    worker_results = result.get("worker_results", {})
    if worker_results:
        print(f"\n🏢 Workers:")
        for dept, data in worker_results.items():
            print(f"   {dept}: {data.get('key_aspects_count', 0)} aspectos clave")

    # Síntesis
    synthesis = result.get("synthesis", "")
    if synthesis:
        print(f"\n📝 Síntesis:")
        print(f"   {synthesis[:300]}..." if len(synthesis) > 300 else f"   {synthesis}")

    # Mostrar lo persistido
    if not args.no_persist:
        print(f"\n💾 Datos persistidos:")

        # Ticket actualizado
        session.refresh(ticket)
        print(f"   Ticket: {ticket.ticket_id} → {ticket.status.value}")

        # Metadata
        meta = session.exec(
            select(RFPMetadata).where(RFPMetadata.ticket_id == ticket.ticket_id)
        ).first()
        if meta:
            print(f"   Metadata: país={meta.client_country.value}, "
                  f"moneda={meta.currency}, "
                  f"legibilidad={meta.readability_score:.1f}")

        # Secciones
        sections = session.exec(
            select(DepartmentSection).where(DepartmentSection.ticket_id == ticket.ticket_id)
        ).all()
        if sections:
            print(f"   Departamentos: {', '.join(s.department_id.value for s in sections)}")

    session.close()
    print(f"\n✅ Smoke test completado.")


if __name__ == "__main__":
    main()