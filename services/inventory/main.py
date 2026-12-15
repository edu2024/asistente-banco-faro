"""
Mock del servicio de Inventory.

Endpoints reales que serán llamados por las herramientas MCP:
  - GET  /api/inventory           → listar productos (con filtros)
  - GET  /api/inventory/{id}     → detalle de un producto

Solo lectura. Cualquier intento de escritura debe ser rechazado.
"""

from __future__ import annotations

import os
from typing import Any

from fastapi import FastAPI, HTTPException, Query

app = FastAPI(title="Inventory Service")

# ── Datos mock ────────────────────────────────
_PRODUCTOS: dict[str, dict[str, Any]] = {
    "PROD-001": {
        "id": "PROD-001",
        "nombre": "Laptop ThinkPad X1",
        "categoria": "Electrónica",
        "stock": 12,
        "precio": 1299.99,
    },
    "PROD-002": {
        "id": "PROD-002",
        "nombre": "Monitor Dell 27\"",
        "categoria": "Electrónica",
        "stock": 5,
        "precio": 349.99,
    },
    "PROD-003": {
        "id": "PROD-003",
        "nombre": "Teclado Mecánico Logitech",
        "categoria": "Periféricos",
        "stock": 0,
        "precio": 89.95,
    },
    "PROD-004": {
        "id": "PROD-004",
        "nombre": "Silla Ergonómica Herman Miller",
        "categoria": "Mobiliario",
        "stock": 3,
        "precio": 1499.00,
    },
    "PROD-005": {
        "id": "PROD-005",
        "nombre": "Webcam 4K",
        "categoria": "Periféricos",
        "stock": 20,
        "precio": 199.99,
    },
}


# ── Endpoints (solo lectura) ──────────────────

@app.get("/api/inventory")
def listar_inventario(
    categoria: str | None = Query(None, description="Filtrar por categoría"),
    min_stock: int = Query(0, ge=0, description="Stock mínimo"),
):
    resultados = list(_PRODUCTOS.values())
    if categoria:
        resultados = [p for p in resultados if p["categoria"].lower() == categoria.lower()]
    if min_stock > 0:
        resultados = [p for p in resultados if p["stock"] >= min_stock]
    return {"productos": resultados, "total": len(resultados)}


@app.get("/api/inventory/{product_id}")
def obtener_producto(product_id: str):
    producto = _PRODUCTOS.get(product_id)
    if not producto:
        raise HTTPException(status_code=404, detail="Producto no encontrado")
    return producto


# ── Health ────────────────────────────────────

@app.get("/health")
def health():
    return {"status": "ok", "product_count": len(_PRODUCTOS)}


# ── Main ──────────────────────────────────────

if __name__ == "__main__":
    import uvicorn
    port = int(os.getenv("INVENTORY_PORT", "8002"))
    uvicorn.run(app, host="0.0.0.0", port=port)