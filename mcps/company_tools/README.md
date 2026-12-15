# MCP Company Tools — Banco Faro

Servidor MCP que expone herramientas de la empresa (incidents e inventory) con autenticación JWT.

## Arquitectura

```
                    ┌─────────────────────────────────┐
                    │    MCP Client / Playground       │
                    │  (langchain-mcp-adapters, curl)  │
                    └──────────┬──────────────────────┘
                               │ HTTP Streamable
                               ▼
                    ┌─────────────────────────────────┐
                    │  FastMCP Server (server.py)      │
                    │  Transport: streamable-http      │
                    │  Auth: mcpauth (Bearer JWT)      │
                    └──┬──────────────┬───────────────┘
                       │              │
                       ▼              ▼
              ┌────────────┐  ┌──────────────┐
              │ Incidents  │  │  Inventory   │
              │ (FastAPI)  │  │  (FastAPI)   │
              │ :8001      │  │  :8002       │
              └────────────┘  └──────────────┘
```

## Archivos clave

| Archivo | Propósito |
|---------|-----------|
| `server.py` | Servidor FastMCP con las tools `incidents` e `inventory` |
| `auth.py` | `verify_access_token()` — verificación JWT RS256 con `cryptography` |
| `static_jwks.json` | Clave pública RSA para verificar tokens (desarrollo) |
| `private_key.json` | ⚠️ Clave privada para firmar tokens **NO subir a producción** |
| `token_ejemplo.txt` | Token JWT de ejemplo válido por 1 hora |
| `tools/incidents.py` | Lógica de gestión de incidentes |
| `tools/inventory.py` | Lógica de inventario (solo lectura) |

## Uso

### 1. Iniciar servicios backend

```bash
python services/incidents/main.py &
python services/inventory/main.py &
```

### 2. Iniciar servidor MCP

```bash
uvicorn mcps.company_tools.server:app --host 0.0.0.0 --port 8000
```

### 3. Probar desde MCP Playground

URL: `http://localhost:8000`

### 4. Usar desde Python (langchain-mcp-adapters)

```python
from langchain_mcp_adapters.client import MultiServerMCPClient

client = MultiServerMCPClient(
    connections={
        "company-tools": {
            "url": "http://localhost:8000/mcp",
            "transport": "http",
        }
    }
)

tools = await client.get_tools()
# tools[0] = incidents, tools[1] = inventory
```

### 5. Probar autenticación

```bash
# Sin token → 401
curl http://localhost:8000/mcp

# Con token → 200
TOKEN=$(cat mcps/company_tools/token_ejemplo.txt)
curl -H "Authorization: Bearer $TOKEN" http://localhost:8000/mcp
```

## Generar nuevo token

```bash
python scripts/generate_jwks.py
```

Esto regenera `private_key.json`, `static_jwks.json` y `token_ejemplo.txt`.

## Debug

```bash
python scripts/test_mcp_playground.py
python scripts/demo_mcp_agent.py
```