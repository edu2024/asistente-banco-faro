#!/usr/bin/env python3
"""
server.py — Servidor FastMCP company-tools para Banco Faro.

Transporte: Streamable HTTP (HTTP POST) — el estándar MCP moderno.
Permite que agentes LangGraph y clientes MCP descubran y ejecuten
herramientas de la empresa.

Uso:
    # Modo desarrollo (stdio) — sin autenticación completa
    python mcps/company-tools/server.py

    # Modo producción (Streamable HTTP con mcpauth)
    uvicorn mcps.company_tools.server:app --host 0.0.0.0 --port 8000

Transporte elegido: Streamable HTTP.
Justificación:
    - Clientes remotos y múltiples agentes necesitan acceder al servidor.
    - Streamable HTTP usa POST simple (no requiere conexión persistente SSE).
    - Compatible con langchain-mcp-adapters 0.3.2 (requiere mcp<2.0).
    - Permite autenticación OAuth MCP con mcpauth.
    - Un solo servidor atiende a varios clientes simultáneamente.
    - Streamable HTTP > SSE > stdio para despliegues multi-cliente remotos.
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
from mcps.company_tools.auth import setup_mcp_auth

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


# ── Configurar autenticación en el arranque ──
@app.on_event("startup")
async def startup_auth():
    """Configura mcpauth al arrancar el servidor."""
    await setup_mcp_auth(app)