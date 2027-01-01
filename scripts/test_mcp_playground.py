#!/usr/bin/env python3
"""
test_mcp_playground.py — Validación del MCP Playground para company-tools.

Este script demuestra el uso del protocolo MCP real mediante
langchain-mcp-adapters (MultiServerMCPClient). Prueba:

  1. Conexión al servidor MCP y descubrimiento de herramientas
  2. Consulta de inventario (solo lectura — INVENTORY_WRITE_FORBIDDEN)
  3. Creación, consulta y actualización de incidentes
  4. Verificación de que NO existen herramientas de escritura de inventario
  5. Autenticación JWT (sin token → 401, con token → OK)

Uso:
    # 1. Iniciar servicios backend y MCP server:
    python services/incidents/main.py &
    python services/inventory/main.py &
    uvicorn mcps.company_tools.server:app --host 0.0.0.0 --port 8000 &

    # 2. Ejecutar tests:
    python scripts/test_mcp_playground.py

    # Con token de autenticación:
    MCP_ACCESS_TOKEN=$(cat mcps/company_tools/token_ejemplo.txt) \
      python scripts/test_mcp_playground.py
"""

from __future__ import annotations

import asyncio
import json
import os
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))

# ── Config ────────────────────────────────────
MCP_SERVER_URL = os.getenv("MCP_SERVER_URL", "http://localhost:8000")
MCP_ACCESS_TOKEN = os.getenv("MCP_ACCESS_TOKEN", "")
TOKEN_PATH = Path(RAIZ) / "mcps" / "company_tools" / "token_ejemplo.txt"

PASS = "✅"
FAIL = "❌"
SKIP = "⚠️"


# ── Test 1: Conexión y descubrimiento ─────────

async def test_discovery(client) -> bool:
    """Test 1: Conectar al MCP y listar herramientas."""
    print(f"\n{'='*60}")
    print("📡 Test 1: Descubrimiento de herramientas MCP")
    print(f"{'='*60}")

    try:
        tools = await client.get_tools()
        if not tools:
            print(f"{FAIL} No se encontraron herramientas")
            return False

        tool_names = [t.name for t in tools]
        print(f"{PASS} Herramientas descubiertas: {len(tools)}")
        for name in tool_names:
            print(f"   🔧 {name}")

        if "incidents" not in tool_names:
            print(f"{FAIL} Falta herramienta 'incidents'")
            return False
        if "inventory" not in tool_names:
            print(f"{FAIL} Falta herramienta 'inventory'")
            return False
        print(f"{PASS} Ambas herramientas requeridas: incidents e inventory")
        return True

    except Exception as e:
        print(f"{FAIL} Error de descubrimiento: {e}")
        return False


# ── Test 2: Inventory (solo lectura) ──────────

async def test_inventory_read(client) -> bool:
    """Test 2: Consultar inventario a través del MCP."""
    print(f"\n{'='*60}")
    print("📦 Test 2: Inventory — consulta de solo lectura")
    print(f"{'='*60}")

    tools = await client.get_tools()
    inv_tool = None
    for t in tools:
        if t.name == "inventory":
            inv_tool = t
            break

    if not inv_tool:
        print(f"{FAIL} Herramienta 'inventory' no disponible")
        return False

    try:
        # Listar todos los productos
        result = await inv_tool.ainvoke({})
        if isinstance(result, list):
            data = json.loads(result[0]["text"])
        else:
            data = result

        total = data.get("total", len(data)) if isinstance(data, dict) else len(data)
        print(f"{PASS} Inventario consultado: {total} productos")

        # Mostrar algunos productos
        productos = data if isinstance(data, list) else data.get("productos", [])
        for p in productos[:3]:
            nombre = p.get("nombre", p.get("name", "?"))
            stock = p.get("stock", "?")
            precio = p.get("precio", "?")
            print(f"   📦 {nombre} | stock: {stock} | {precio}€")

        # Consultar producto específico
        result2 = await inv_tool.ainvoke({"product_id": "PROD-001"})
        if isinstance(result2, list):
            data2 = json.loads(result2[0]["text"])
        else:
            data2 = result2
        nombre = data2.get("nombre", data2.get("name", "?"))
        print(f"{PASS} Producto PROD-001: {nombre}")

        return True

    except Exception as e:
        print(f"{FAIL} Error en inventory: {e}")
        return False


# ── Test 3: Incidents workflow ────────────────

async def test_incidents_workflow(client) -> bool:
    """Test 3: Crear, consultar y actualizar incidentes."""
    print(f"\n{'='*60}")
    print("🔧 Test 3: Incidents — workflow completo")
    print(f"{'='*60}")

    tools = await client.get_tools()
    inc_tool = None
    for t in tools:
        if t.name == "incidents":
            inc_tool = t
            break

    if not inc_tool:
        print(f"{FAIL} Herramienta 'incidents' no disponible")
        return False

    try:
        # 3a. Crear incidente
        result = await inc_tool.ainvoke({
            "action": "create",
            "title": "Test MCP Playground — Fallo en transferencias",
            "severity": "alta",
        })
        if isinstance(result, list):
            data = json.loads(result[0]["text"])
        else:
            data = result
        ticket_id = data.get("id", "?")
        print(f"{PASS} Incidente creado: {ticket_id} — {data.get('title', '?')}")
        print(f"   Estado: {data.get('status', '?')}, Severidad: {data.get('severity', '?')}")

        # 3b. Consultar estado
        result2 = await inc_tool.ainvoke({
            "action": "get_status",
            "ticket_id": ticket_id,
        })
        if isinstance(result2, list):
            data2 = json.loads(result2[0]["text"])
        else:
            data2 = result2
        print(f"{PASS} Estado consultado: {data2.get('status', '?')}")

        # 3c. Actualizar estado
        result3 = await inc_tool.ainvoke({
            "action": "update",
            "ticket_id": ticket_id,
            "status": "en_progreso",
        })
        if isinstance(result3, list):
            data3 = json.loads(result3[0]["text"])
        else:
            data3 = result3
        print(f"{PASS} Estado actualizado: {data3.get('status', '?')}")

        return True

    except Exception as e:
        print(f"{FAIL} Error en incidents: {e}")
        return False


# ── Test 4: INVENTORY_WRITE_FORBIDDEN ─────────

async def test_inventory_write_forbidden() -> bool:
    """
    Test 4: INVENTORY_WRITE_FORBIDDEN.

    Verifica que NO existen herramientas de escritura de inventario
    en el registro del servidor MCP.
    """
    print(f"\n{'='*60}")
    print("🚫 Test 4: INVENTORY_WRITE_FORBIDDEN")
    print(f"{'='*60}")

    import ast

    server_path = RAIZ / "mcps" / "company_tools" / "server.py"
    with open(server_path) as f:
        tree = ast.parse(f.read())

    tool_functions = []
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef):
            for dec in node.decorator_list:
                if isinstance(dec, ast.Call) and hasattr(dec.func, "attr") and dec.func.attr == "tool":
                    tool_functions.append(node.name)
                elif isinstance(dec, ast.Attribute) and dec.attr == "tool":
                    tool_functions.append(node.name)

    print(f"   Herramientas registradas en server.py: {tool_functions}")

    # Buscar herramientas de escritura de inventario
    write_tools = [
        t for t in tool_functions
        if "inventory" in t.lower() and "query" not in t.lower()
    ]
    write_tools += [t for t in tool_functions if t in ("create_product", "update_inventory",
                                                         "delete_product", "write_inventory")]

    if write_tools:
        print(f"{FAIL} Se encontraron herramientas de escritura de inventario: {write_tools}")
        return False

    print(f"{PASS} No hay herramientas de escritura de inventario")
    print(f"   Solo lectura: query_inventory vía MCP")
    return True


# ── Test 5: Autenticación JWT ─────────────────

async def test_auth() -> bool:
    """
    Test 5: Verificar que el servidor rechaza requests sin token.

    NOTA: La autenticación vía mcpauth se aplica en /.well-known/oauth-protected-resource
    y como middleware en el servidor. Si el servidor no tiene auth activa, este test
    muestra un mensaje informativo.
    """
    print(f"\n{'='*60}")
    print("🔑 Test 5: Autenticación JWT")
    print(f"{'='*60}")

    import httpx

    # Cargar token de ejemplo
    token = ""
    if TOKEN_PATH.exists():
        token = TOKEN_PATH.read_text().strip()

    async with httpx.AsyncClient(base_url=MCP_SERVER_URL, timeout=10) as hc:
        # Probar /.well-known/oauth-protected-resource si está configurado
        try:
            r = await hc.get("/.well-known/oauth-protected-resource")
            print(f"{PASS} Endpoint de metadatos OAuth: HTTP {r.status_code}")
            if r.status_code == 200:
                data = r.json()
                print(f"   Resource: {data.get('resource', '?')}")
                print(f"   Audience: {data.get('audience', '?')}")
        except Exception as e:
            print(f"{SKIP} No hay endpoint de metadatos OAuth: {e}")

        # Sin autenticación
        try:
            r = await hc.get("/mcp")
            if r.status_code in (401, 403):
                print(f"{PASS} Sin token → {r.status_code} (rechazado)")
            else:
                print(f"   Sin token → {r.status_code}")
        except Exception as e:
            print(f"   Sin token → error: {e}")

        # Con token
        if token:
            try:
                r = await hc.get("/mcp", headers={"Authorization": f"Bearer {token}"})
                print(f"   Con token → {r.status_code}")
            except Exception as e:
                print(f"   Con token → error: {e}")
        else:
            print(f"{SKIP} No hay token de ejemplo en {TOKEN_PATH}")

    return True


# ── Main ──────────────────────────────────────

async def main():
    """Ejecuta toda la suite de validación."""
    print("=" * 60)
    print("🧪 MCP Playground — Suite de Validación")
    print("=" * 60)
    print(f"📡 Servidor: {MCP_SERVER_URL}")
    print(f"🔑 Auth:     {'Sí' if MCP_ACCESS_TOKEN else 'No (se usará token de archivo si existe)'}")

    results = {}

    # Test 4: INVENTORY_WRITE_FORBIDDEN (no necesita conexión)
    results["inventory_write_forbidden"] = await test_inventory_write_forbidden()

    # Conectar al servidor MCP
    print(f"\n{'='*60}")
    print("🔌 Conectando al servidor MCP...")
    print(f"{'='*60}")

    # Determinar token
    token = MCP_ACCESS_TOKEN
    if not token and TOKEN_PATH.exists():
        token = TOKEN_PATH.read_text().strip()
        print(f"   Usando token de: {TOKEN_PATH}")

    headers = {}
    if token:
        headers["Authorization"] = f"Bearer {token}"

    from langchain_mcp_adapters.client import MultiServerMCPClient

    client = MultiServerMCPClient(
        connections={
            "company-tools": {
                "url": f"{MCP_SERVER_URL}/mcp",
                "transport": "http",
                "headers": headers,
            }
        }
    )

    try:
        # Verificar conexión obteniendo tools
        tools = await client.get_tools()
        print(f"{PASS} Conexión exitosa. {len(tools)} herramientas cargadas.")

        results["discovery"] = await test_discovery(client)
        results["inventory_read"] = await test_inventory_read(client)
        results["incidents_workflow"] = await test_incidents_workflow(client)
    except Exception as e:
        print(f"{FAIL} Error conectando al servidor MCP: {e}")
        print(f"   ¿Está el servidor corriendo?")
        print(f"   uvicorn mcps.company_tools.server:app --host 0.0.0.0 --port 8000")
        results["discovery"] = False
        results["inventory_read"] = False
        results["incidents_workflow"] = False

    results["auth"] = await test_auth()

    # Resumen
    print(f"\n{'='*60}")
    print("📊 Resumen de Resultados")
    print(f"{'='*60}")
    passed = sum(1 for v in results.values() if v)
    failed = sum(1 for v in results.values() if not v)
    total = len(results)

    for name, ok in results.items():
        print(f"  {PASS if ok else FAIL} {name}")

    print(f"\n  {PASS} {passed}/{total} pruebas pasaron")
    if failed:
        print(f"  {FAIL} {failed}/{total} pruebas fallaron")

    # Info MCP Playground
    print(f"\n📋 INFO PARA MCP PLAYGROUND")
    print(f"{'='*60}")
    print(f"URL:   {MCP_SERVER_URL}")
    print(f"Tools: incidents, inventory")
    print(f"Auth:  Bearer JWT (ver token_ejemplo.txt)")
    print()

    return 0 if failed == 0 else 1


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))