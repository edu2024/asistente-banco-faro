"""
agent_mcp.py — Agente LangGraph migrado a MCP.

ANTES: El agente llamaba directamente a las herramientas locales (tools_faro.py)
        y a APIs HTTP directas para incidents.

DESPUÉS: El agente carga herramientas MCP a través de langchain-mcp-adapters.
         Única vía para incidents: a través del nodo cliente MCP.

Migración:
  - lookup_ticket (HTTP directo) → mcp_incidents (vía langchain-mcp-adapters)
  - Herramienta de incidente directo en el registro → eliminada
  - Enrutamiento condicional entre RAG y herramientas se mantiene igual
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from typing import Any

# ── Asegurar imports ─────────────────────────
RAIZ = Path(__file__).resolve().parent.parent.parent
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))

from dotenv import load_dotenv
from langchain_mcp_adapters.client import MultiServerMCPClient

load_dotenv()

# ── Config ────────────────────────────────────
API_URL = os.getenv("LLM_API_URL", "https://llm.4geeks.ai")
API_KEY = os.getenv("LLM_API_KEY", "")
CHAT_MODEL = os.getenv("LLM_MODEL", "madrid-spain/openrouter/deepseek/deepseek-v4-flash")

# URL del servidor MCP company-tools (HTTP streaming)
MCP_SERVER_URL = os.getenv(
    "MCP_SERVER_URL",
    "http://localhost:8000",
)

# Token de acceso OAuth (en producción se obtiene del flujo OAuth)
MCP_ACCESS_TOKEN = os.getenv("MCP_ACCESS_TOKEN", "")


# ── Cliente MCP ──────────────────────────────

class MCPAgentClient:
    """
    Cliente que conecta con el servidor MCP company-tools
    usando langchain-mcp-adapters.
    """

    def __init__(self, server_url: str = MCP_SERVER_URL, access_token: str = MCP_ACCESS_TOKEN):
        self.server_url = server_url
        self.access_token = access_token
        self.client: MultiServerMCPClient | None = None
        self.tools: list[Any] = []
        self._connected = False

    async def connect(self):
        """Conecta al servidor MCP y carga las herramientas."""
        headers = {}
        if self.access_token:
            headers["Authorization"] = f"Bearer {self.access_token}"

        self.client = MultiServerMCPClient()
        self.client.add_http_server(
            server_id="company-tools",
            url=self.server_url,
            headers=headers,
        )

        try:
            context = await self.client.__aenter__()
            self.tools = context.tools
            self._connected = True
            print(f"✅ Conectado a MCP server: {self.server_url}")
            print(f"📦 Tools disponibles: {[t.name for t in self.tools]}")
        except Exception as e:
            print(f"⚠️  Error conectando a MCP server: {e}")
            self._connected = False

        return self

    async def disconnect(self):
        """Desconecta del servidor MCP."""
        if self.client and self._connected:
            await self.client.__aexit__(None, None, None)
            self._connected = False

    def get_tools(self) -> list[Any]:
        """Devuelve las herramientas MCP cargadas como LangChain tools."""
        if not self._connected or not self.client:
            return []
        return self.client.get_tools()

    def is_connected(self) -> bool:
        return self._connected


# ── Ejemplo de uso ────────────────────────────

async def demo_mcp_client():
    """
    Demostración del cliente MCP conectando al servidor company-tools.
    """
    client = MCPAgentClient()

    try:
        await client.connect()

        if not client.is_connected():
            print("⚠️  No se pudo conectar al servidor MCP.")
            print("   Asegúrate de que el servidor esté corriendo en", MCP_SERVER_URL)
            print("   Para iniciar el servidor:")
            print("   Servicios mock:")
            print("     python services/incidents/main.py &")
            print("     python services/inventory/main.py &")
            print("   Servidor MCP:")
            print("     uvicorn mcps.company_tools.server:app --host 0.0.0.0 --port 8000")
            return

        tools = client.get_tools()
        print(f"\n🔧 Herramientas disponibles ({len(tools)}):")
        for t in tools:
            print(f"   - {t.name}: {t.description[:80]}...")

        # Las herramientas se pueden usar directamente con LangGraph
        print("\n✅ Agente MCP listo para integrarse con LangGraph.")

    finally:
        await client.disconnect()


if __name__ == "__main__":
    import asyncio
    asyncio.run(demo_mcp_client())