"""
tools/incidents.py — Herramienta MCP para gestión de tickets de incidentes.

Contrato de descubrimiento:
  - Nombre: manage_incident_ticket
  - Descripción: Crea, actualiza o consulta el estado de un ticket de incidente
    en el Gestor de Incidentes de la empresa.
  - Acciones: create, update (PATCH /status), get_status

Integración HTTP:
  - POST   /api/incidents              → crear
  - PATCH  /api/incidents/{id}/status  → actualizar estado
  - GET    /api/incidents/{id}         → consultar estado

Códigos de error específicos:
  - NOT_FOUND: el incidente no existe
  - VALIDATION_ERROR: transición de estado no válida
  - UPSTREAM_ERROR: error del servicio de incidents
"""

from __future__ import annotations

import os
from typing import Any

import httpx

from mcps.company_tools.logging_config import MCPError

# ── Config ────────────────────────────────────
INCIDENTS_BASE_URL = os.getenv(
    "INCIDENTS_BASE_URL",
    "http://localhost:8001",
)
TIMEOUT_SECONDS = 15


# ── Tool principal ────────────────────────────

async def manage_incident_ticket(
    action: str,
    ticket_id: str | None = None,
    title: str | None = None,
    description: str | None = None,
    severity: str | None = None,
    status: str | None = None,
) -> dict[str, Any]:
    """
    Gestiona tickets de incidentes en el sistema de la empresa.

    Args:
        action: Acción a realizar — "create", "update" o "get_status".
        ticket_id: ID del ticket (obligatorio para update y get_status).
        title: Título del incidente (obligatorio para create).
        description: Descripción del incidente (opcional para create).
        severity: Severidad — "baja", "media", "alta" o "critica" (opcional para create, por defecto "media").
        status: Nuevo estado (solo para update) — "abierto", "en_progreso", "resuelto", "cerrado".

    Returns:
        Dict con los datos del ticket o error.

    Códigos de error:
        AUTH_MISSING_TOKEN, AUTH_INVALID_TOKEN, NOT_FOUND, VALIDATION_ERROR, UPSTREAM_ERROR
    """
    async with httpx.AsyncClient(timeout=TIMEOUT_SECONDS,
                                  headers={"Content-Type": "application/json"}) as client:
        try:
            if action == "create":
                if not title:
                    raise MCPError("VALIDATION_ERROR", "El campo 'title' es obligatorio para crear un incidente")
                body: dict[str, Any] = {"title": title}
                if description:
                    body["description"] = description
                if severity:
                    body["severity"] = severity
                r = await client.post(f"{INCIDENTS_BASE_URL}/api/incidents", json=body)
                if r.status_code == 201:
                    return r.json()
                raise _http_error(r)

            elif action == "update":
                if not ticket_id:
                    raise MCPError("VALIDATION_ERROR", "El campo 'ticket_id' es obligatorio para actualizar")
                if not status:
                    raise MCPError("VALIDATION_ERROR", "El campo 'status' es obligatorio para actualizar")
                r = await client.patch(
                    f"{INCIDENTS_BASE_URL}/api/incidents/{ticket_id}/status",
                    json={"status": status},
                )
                if r.status_code == 200:
                    return r.json()
                raise _http_error(r)

            elif action == "get_status":
                if not ticket_id:
                    raise MCPError("VALIDATION_ERROR", "El campo 'ticket_id' es obligatorio para consultar")
                r = await client.get(f"{INCIDENTS_BASE_URL}/api/incidents/{ticket_id}")
                if r.status_code == 200:
                    return r.json()
                raise _http_error(r)

            else:
                raise MCPError(
                    "VALIDATION_ERROR",
                    f"Acción no válida: '{action}'. Use 'create', 'update' o 'get_status'.",
                )

        except httpx.TimeoutException:
            raise MCPError("UPSTREAM_ERROR", "El servicio de incidents no respondió a tiempo")
        except httpx.ConnectError:
            raise MCPError("UPSTREAM_ERROR", f"No se pudo conectar con el servicio de incidents en {INCIDENTS_BASE_URL}")
        except MCPError:
            raise
        except Exception as e:
            raise MCPError("UPSTREAM_ERROR", f"Error inesperado: {e}")


# ── Helpers ───────────────────────────────────

def _http_error(response: httpx.Response) -> MCPError:
    """Convierte un error HTTP en un MCPError con el código apropiado."""
    status = response.status_code
    try:
        detail = response.json().get("detail", response.text)
    except Exception:
        detail = response.text

    if status == 404:
        return MCPError("NOT_FOUND", detail)
    elif status == 400:
        return MCPError("VALIDATION_ERROR", detail)
    elif status >= 500:
        return MCPError("UPSTREAM_ERROR", detail)
    else:
        return MCPError("UPSTREAM_ERROR", f"HTTP {status}: {detail}")