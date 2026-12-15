#!/usr/bin/env python3
"""
server.py — Servidor FastMCP company-tools para Banco Faro.

Transporte: HTTP streaming (SSE) con autenticación MCP (mcpauth).
Permite que agentes LangGraph y clientes MCP descubran y ejecuten
herramientas de la empresa.

Uso:
    # Modo desarrollo (stdio) — sin autenticación completa
    python mcps/company-tools/server.py

    # Modo producción (HTTP streaming con mcpauth)
    uvicorn mcps.company_tools.server:app --host 0.0.0.0 --port 8000

Transporte elegido: HTTP streaming (SSE).
Justificación:
    - Clientes remotos y múltiples agentes necesitan acceder al servidor.
    - HTTP streaming permite autenticación OAuth MCP con mcpauth.
    - Un solo servidor atiende a varios clientes simultáneamente.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

# Asegurar que podemos importar desde raíz
RAIZ = Path(__file__).resolve().parent.parent.parent
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))

from typing import Any

from fastmcp import FastMCP
from pydantic import BaseModel, Field

from mcps.company_tools.logging_config import logger
from mcps.company_tools.tools.incidents import manage_incident_ticket
from mcps.company_tools.tools.inventory import query_inventory

# ── Crear servidor FastMCP ───────────────────
mcp = FastMCP(
    "company-tools",
)


# ── Registrar herramientas ────────────────────

@mcp.tool()
async def manage_incident_ticket_tool(
    action: str,
    ticket_id: str | None = None,
    title: str | None = None,
    description: str | None = None,
    severity: str | None = None,
    status: str | None = None,
) -> dict:
    """
    Gestiona tickets de incidentes: crear, actualizar estado o consultar.

    Args:
        action: Acción a realizar — "create", "update" o "get_status".
        ticket_id: ID del ticket (obligatorio para update y get_status).
        title: Título del incidente (obligatorio para create).
        description: Descripción del incidente.
        severity: Severidad: "baja", "media", "alta", "critica".
        status: Nuevo estado (solo para update): "abierto", "en_progreso", "resuelto", "cerrado".

    Returns:
        Datos del ticket o error estructurado.
    """
    return await manage_incident_ticket(
        action=action,
        ticket_id=ticket_id,
        title=title,
        description=description,
        severity=severity,
        status=status,
    )


@mcp.tool()
async def query_inventory_tool(
    product_id: str | None = None,
    categoria: str | None = None,
    min_stock: int | None = None,
) -> dict:
    """
    Consulta de solo lectura del inventario de productos.

    Args:
        product_id: ID del producto (opcional). Si se proporciona, devuelve solo ese producto.
        categoria: Filtrar por categoría (opcional). Ej: "Electrónica", "Periféricos".
        min_stock: Stock mínimo (opcional).

    Returns:
        Datos del producto o lista de productos.

    Nota:
        Esta herramienta es ESTRICTAMENTE de solo lectura.
        Cualquier intento de escritura será rechazado.
    """
    return await query_inventory(
        product_id=product_id,
        categoria=categoria,
        min_stock=min_stock,
    )


# ── Punto de entrada ──────────────────────────

def main():
    """Punto de entrada para desarrollo con stdio."""
    print("🏭 Servidor MCP company-tools iniciando...", file=sys.stderr)
    print(f"📡 Incidents API: {os.getenv('INCIDENTS_BASE_URL', 'http://localhost:8001')}", file=sys.stderr)
    print(f"📡 Inventory API: {os.getenv('INVENTORY_BASE_URL', 'http://localhost:8002')}", file=sys.stderr)
    print("🚀 Servidor listo (transporte stdio)", file=sys.stderr)
    mcp.run(transport="stdio")


if __name__ == "__main__":
    main()


# ── Para uvicorn (HTTP streaming) ─────────────
app = mcp.http_app(transport="streamable-http")