"""
tools/inventory.py — Herramienta MCP de inventario (solo lectura).

Contrato de descubrimiento:
  - Nombre: query_inventory
  - Descripción: Consulta de solo lectura de productos/existencias.
    Las operaciones de escritura no son compatibles y serán rechazadas.

Write rejection (obligatorio):
  Si un cliente pasa action: "update" o cualquier campo de escritura:
  {
    "error_code": "INVENTORY_WRITE_FORBIDDEN",
    "message": "Inventory tool is read-only. Write operations are not permitted on this MCP server.",
    "tool": "query_inventory"
  }

Integración HTTP:
  - GET /api/inventory           → listar productos
  - GET /api/inventory/{id}      → detalle de un producto
"""

from __future__ import annotations

import os
from typing import Any

import httpx

from mcps.company_tools.logging_config import MCPError

# ── Config ────────────────────────────────────
INVENTORY_BASE_URL = os.getenv(
    "INVENTORY_BASE_URL",
    "http://localhost:8002",
)
TIMEOUT_SECONDS = 15

# Campos que indican intención de escritura
_WRITE_INDICATORS = {"action", "update", "write", "create", "delete", "put", "patch"}


# ── Tool principal ────────────────────────────

async def query_inventory(
    product_id: str | None = None,
    categoria: str | None = None,
    min_stock: int | None = None,
    **kwargs: Any,
) -> dict[str, Any]:
    """
    Consulta de solo lectura del inventario de productos.

    Args:
        product_id: ID del producto específico (opcional). Si se proporciona,
                    devuelve solo ese producto.
        categoria: Filtrar por categoría (opcional). Ej: "Electrónica", "Periféricos".
        min_stock: Stock mínimo (opcional). Solo productos con stock >= este valor.

    Returns:
        Dict con los datos del producto o lista de productos.

    Nota:
        Esta herramienta es ESTRICTAMENTE de solo lectura.
        Cualquier intento de operación de escritura será rechazado con
        INVENTORY_WRITE_FORBIDDEN.
    """
    # ── Rechazo de escritura ──────────────────────
    for key in kwargs:
        if key.lower() in _WRITE_INDICATORS:
            return {
                "error_code": "INVENTORY_WRITE_FORBIDDEN",
                "message": "Inventory tool is read-only. Write operations are not permitted on this MCP server.",
                "tool": "query_inventory",
            }

    async with httpx.AsyncClient(timeout=TIMEOUT_SECONDS) as client:
        try:
            if product_id:
                r = await client.get(f"{INVENTORY_BASE_URL}/api/inventory/{product_id}")
                if r.status_code == 200:
                    return r.json()
                raise _http_error(r)
            else:
                params: dict[str, Any] = {}
                if categoria:
                    params["categoria"] = categoria
                if min_stock is not None:
                    params["min_stock"] = min_stock
                r = await client.get(f"{INVENTORY_BASE_URL}/api/inventory", params=params)
                if r.status_code == 200:
                    return r.json()
                raise _http_error(r)

        except httpx.TimeoutException:
            raise MCPError("UPSTREAM_ERROR", "El servicio de inventory no respondió a tiempo")
        except httpx.ConnectError:
            raise MCPError("UPSTREAM_ERROR", f"No se pudo conectar con el servicio de inventory en {INVENTORY_BASE_URL}")
        except MCPError:
            raise
        except Exception as e:
            raise MCPError("UPSTREAM_ERROR", f"Error inesperado: {e}")


# ── Helpers ───────────────────────────────────

def _http_error(response: httpx.Response) -> MCPError:
    """Convierte un error HTTP en un MCPError."""
    status = response.status_code
    try:
        detail = response.json().get("detail", response.text)
    except Exception:
        detail = response.text

    if status == 404:
        return MCPError("NOT_FOUND", detail)
    elif status >= 500:
        return MCPError("UPSTREAM_ERROR", detail)
    else:
        return MCPError("UPSTREAM_ERROR", f"HTTP {status}: {detail}")