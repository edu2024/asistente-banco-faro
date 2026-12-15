"""
Mock del servicio de Incidents (Gestor de Incidentes).

Endpoints reales que serán llamados por las herramientas MCP:
  - POST   /api/incidents          → crear un incidente
  - PATCH  /api/incidents/{id}/status → actualizar estado
  - GET    /api/incidents/{id}     → consultar estado

Transiciones de ciclo de vida válidas:
  abierto → en_progreso → resuelto → cerrado
  abierto → cerrado (cancelación)
"""

from __future__ import annotations

import os
import uuid
from datetime import datetime, timezone
from typing import Any

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

app = FastAPI(title="Incident Manager")

# ── Base de datos en memoria ──────────────────
_INCIDENTS: dict[str, dict[str, Any]] = {}

TRANSICIONES_VALIDAS = {
    "abierto": {"en_progreso", "cerrado"},
    "en_progreso": {"resuelto"},
    "resuelto": {"cerrado"},
    "cerrado": set(),
}


# ── Modelos ───────────────────────────────────

class CreateIncidentRequest(BaseModel):
    title: str = Field(..., min_length=1, max_length=200)
    description: str = Field(default="", max_length=2000)
    severity: str = Field(default="media", pattern=r"^(baja|media|alta|critica)$")


class UpdateStatusRequest(BaseModel):
    status: str = Field(..., pattern=r"^(abierto|en_progreso|resuelto|cerrado)$")


class IncidentResponse(BaseModel):
    id: str
    title: str
    description: str
    severity: str
    status: str
    created_at: str
    updated_at: str


# ── Endpoints ─────────────────────────────────

@app.post("/api/incidents", response_model=IncidentResponse, status_code=201)
def crear_incidente(req: CreateIncidentRequest):
    now = datetime.now(timezone.utc).isoformat()
    record = {
        "id": str(uuid.uuid4())[:8],
        "title": req.title,
        "description": req.description,
        "severity": req.severity,
        "status": "abierto",
        "created_at": now,
        "updated_at": now,
    }
    _INCIDENTS[record["id"]] = record
    return record


@app.get("/api/incidents/{incident_id}", response_model=IncidentResponse)
def obtener_incidente(incident_id: str):
    record = _INCIDENTS.get(incident_id)
    if not record:
        raise HTTPException(status_code=404, detail="Incidente no encontrado")
    return record


@app.patch("/api/incidents/{incident_id}/status", response_model=IncidentResponse)
def actualizar_estado(incident_id: str, req: UpdateStatusRequest):
    record = _INCIDENTS.get(incident_id)
    if not record:
        raise HTTPException(status_code=404, detail="Incidente no encontrado")

    old = record["status"]
    nuevo = req.status
    permitidos = TRANSICIONES_VALIDAS.get(old, set())

    if nuevo not in permitidos:
        raise HTTPException(
            status_code=400,
            detail=f"Transición no válida: {old} → {nuevo}. Permitidas: {permitidos or 'ninguna'}",
        )

    record["status"] = nuevo
    record["updated_at"] = datetime.now(timezone.utc).isoformat()
    return record


# ── Health ────────────────────────────────────

@app.get("/health")
def health():
    return {"status": "ok", "incidents_count": len(_INCIDENTS)}


# ── Main ──────────────────────────────────────

if __name__ == "__main__":
    import uvicorn
    port = int(os.getenv("INCIDENTS_PORT", "8001"))
    uvicorn.run(app, host="0.0.0.0", port=port)