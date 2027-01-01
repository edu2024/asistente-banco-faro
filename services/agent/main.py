"""
main.py — FastAPI app principal para el servicio Agent / RFP Intake.

Incluye el router de RFP y puede ser extendido con otros routers.
Ejecución:
    uvicorn services.agent.main:app --host 0.0.0.0 --port 8001 --reload
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

# Asegurar path del proyecto
RAIZ = Path(__file__).resolve().parent.parent.parent
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from services.agent.routers.rfp import router as rfp_router

app = FastAPI(
    title="HealthCore Agent Service — RFP Intake",
    description="Pipeline de recepción y enrutamiento de RFPs (Hito 9)",
    version="0.1.0",
)

# CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Routers
app.include_router(rfp_router)


@app.get("/health")
async def health():
    return {"status": "ok", "service": "agent-rfp-intake"}


if __name__ == "__main__":
    import uvicorn
    port = int(os.getenv("PORT", "8001"))
    uvicorn.run("services.agent.main:app", host="0.0.0.0", port=port, reload=True)