#!/usr/bin/env python3
"""
demo_mcp_agent.py — Agente conversacional que usa langchain-mcp-adapters.

Conecta al servidor MCP company-tools, carga las herramientas,
y permite conversar con el usuario usando function calling vía LLM.

Uso:
    # 1. Primero inicia los servicios:
    python services/incidents/main.py &
    python services/inventory/main.py &
    uvicorn mcps.company_tools.server:app --host 0.0.0.0 --port 8000 &

    # 2. Luego ejecuta este agente:
    python scripts/demo_mcp_agent.py

    # Con autenticación:
    MCP_ACCESS_TOKEN=<token> python scripts/demo_mcp_agent.py
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

# Asegurar imports
RAIZ = Path(__file__).resolve().parent.parent
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))

from dotenv import load_dotenv
load_dotenv()

# ── Config ────────────────────────────────────
API_URL = os.getenv("LLM_API_URL", "https://llm.4geeks.ai")
API_KEY = os.getenv("LLM_API_KEY", "")
CHAT_MODEL = os.getenv("LLM_MODEL", "madrid-spain/openrouter/deepseek/deepseek-v4-flash")
MCP_SERVER_URL = os.getenv("MCP_SERVER_URL", "http://localhost:8000")
MCP_ACCESS_TOKEN = os.getenv("MCP_ACCESS_TOKEN", "")


async def run_agent():
    """Conecta al MCP y ejecuta un loop conversacional."""
    from langchain_mcp_adapters.client import MultiServerMCPClient

    headers = {}
    if MCP_ACCESS_TOKEN:
        headers["Authorization"] = f"Bearer {MCP_ACCESS_TOKEN}"

    print("=" * 60)
    print("🤖 Asistente Banco Faro (MCP Agent)")
    print("=" * 60)
    print(f"📡 MCP Server: {MCP_SERVER_URL}")
    print(f"🧠 LLM:        {CHAT_MODEL}")
    print(f"🔑 Auth:       {'Sí' if MCP_ACCESS_TOKEN else 'No'}")
    print("=" * 60)

    # Conectar al servidor MCP
    client = MultiServerMCPClient(
        connections={
            "company-tools": {
                "url": f"{MCP_SERVER_URL}/mcp",
                "transport": "http",
                "headers": headers,
            }
        }
    )

    tools = await client.get_tools()
    print(f"\n✅ Conectado. {len(tools)} herramientas disponibles:")
    for t in tools:
        print(f"   🔧 {t.name}")

    # Loop conversacional simple
    print("\n💬 Escribe tu consulta (o 'salir', 'exit', 'q'):\n")

    while True:
        try:
            consulta = input("❓ > ").strip()
            if consulta.lower() in ("salir", "exit", "q"):
                break
            if not consulta:
                continue

            # Determinar qué tool llamar según la consulta
            respuesta = await procesar_consulta(consulta, tools)
            print(f"\n🤖 {respuesta}\n")

        except (KeyboardInterrupt, EOFError):
            break

    print("\n👋 ¡Hasta luego!")
    await client.__aexit__(None, None, None)


async def procesar_consulta(consulta: str, tools: list) -> str:
    """
    Procesa una consulta del usuario usando las herramientas MCP.

    En un escenario real esto lo haría un LLM con function calling.
    Aquí usamos rules simples para demostrar el uso de MCP tools.
    """
    consulta_lower = consulta.lower()

    # --- Incidents ---
    if any(p in consulta_lower for p in ["incidente", "ticket", "reportar", "error", "fallo"]):
        if any(p in consulta_lower for p in ["crear", "reportar", "nuevo", "abrir"]):
            title = consulta.replace("crear", "").replace("reportar", "").replace("incidente", "").strip()
            title = title or "Incidente reportado por usuario"
            severity = "alta" if any(s in consulta_lower for s in ["crítico", "urgente", "grave"]) else "media"
            result = await tools[0].ainvoke({
                "action": "create",
                "title": title[:100],
                "severity": severity,
            })
            data = json.loads(result[0]["text"])
            return f"✅ Incidente creado: **{data['id']}** — _{data['title']}_ (severidad: {data['severity']}, estado: {data['status']})"

        if any(p in consulta_lower for p in ["estado", "consultar", "ver"]):
            # Extraer ID
            words = consulta.split()
            ticket_id = None
            for w in words:
                if len(w) == 8 and w.isalnum():
                    ticket_id = w
                    break
            if not ticket_id:
                return "❌ Por favor proporciona el ID del ticket (ej: 'a1b2c3d4')"
            result = await tools[0].ainvoke({"action": "get_status", "ticket_id": ticket_id})
            data = json.loads(result[0]["text"])
            return f"📋 Ticket **{data['id']}**: _{data['title']}_ | Estado: **{data['status']}** | Severidad: {data['severity']}"

        if any(p in consulta_lower for p in ["actualizar", "cambiar", "mover", "resolver", "cerrar"]):
            words = consulta.split()
            ticket_id = None
            for w in words:
                if len(w) == 8 and w.isalnum():
                    ticket_id = w
                    break
            if not ticket_id:
                return "❌ Por favor proporciona el ID del ticket"
            status_map = {"resolver": "resuelto", "cerrar": "cerrado", "progreso": "en_progreso", "abrir": "abierto"}
            status = "en_progreso"
            for k, v in status_map.items():
                if k in consulta_lower:
                    status = v
                    break
            result = await tools[0].ainvoke({"action": "update", "ticket_id": ticket_id, "status": status})
            data = json.loads(result[0]["text"])
            return f"✅ Ticket **{data['id']}** actualizado a: **{data['status']}**"

    # --- Inventory ---
    if any(p in consulta_lower for p in ["inventario", "producto", "stock", "productos", "catálogo"]):
        if "product_id" in consulta or any(p in consulta_lower for p in ["prod-", "laptop", "monitor", "teclado"]):
            pid = "PROD-001"
            if "002" in consulta: pid = "PROD-002"
            elif "003" in consulta: pid = "PROD-003"
            elif "004" in consulta: pid = "PROD-004"
            elif "005" in consulta: pid = "PROD-005"
            result = await tools[1].ainvoke({"product_id": pid})
            data = json.loads(result[0]["text"])
            return f"📦 **{data['nombre']}** | Categoría: {data['categoria']} | Stock: **{data['stock']}** | Precio: {data['precio']}€"

        if any(p in consulta_lower for p in ["electrónica", "periféricos", "categoría"]):
            cat = "Electrónica" if "electrón" in consulta_lower else "Periféricos"
            result = await tools[1].ainvoke({"categoria": cat})
            data = json.loads(result[0]["text"])
            items = "\n".join(f"  - {p['nombre']} (stock: {p['stock']})" for p in data)
            return f"📦 Productos en '{cat}':\n{items}"

        # Listar todo
        result = await tools[1].ainvoke({})
        data = json.loads(result[0]["text"])
        items = "\n".join(f"  - {p['nombre']} (stock: {p['stock']}, {p['precio']}€)" for p in data)
        return f"📦 **Inventario completo** ({data['total']} productos):\n{items}"

    # --- Help / default ---
    return (
        "🤖 **Hola, soy el asistente MCP de Banco Faro.**\n\n"
        "Puedes pedirme:\n"
        "  🔧 **Incidents**: crear, consultar o actualizar tickets\n"
        "     Ej: 'crear incidente de prueba', 'ver estado a1b2c3d4'\n"
        "     Ej: 'actualizar ticket xyz12345 a resuelto'\n"
        "  📦 **Inventory**: consultar productos y stock\n"
        "     Ej: 'lista de productos', 'ver PROD-001', 'categoría Electrónica'\n"
    )


def main():
    import asyncio
    asyncio.run(run_agent())


if __name__ == "__main__":
    main()