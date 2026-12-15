#!/usr/bin/env bash
# start_mcp_services.sh — Inicia los servicios mock y el servidor MCP
#
# Uso:
#   bash scripts/start_mcp_services.sh
#
# Para MCP Playground en Codespaces:
#   1. Ejecuta este script
#   2. Reenvía el puerto 8000 con visibilidad PÚBLICA
#   3. Copia la URL de Codespaces en https://www.mcpplayground.tech/playground

set -e

ROOT_DIR="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT_DIR"

echo "=" * 60
echo "🏭 Iniciando servicios MCP company-tools"
echo "=" * 60

# Activar entorno virtual
if [ -d ".venv" ]; then
    source .venv/bin/activate
fi

# 1. Servicio de Incidents (puerto 8001)
echo ""
echo "📡 Iniciando servicio de Incidents (puerto 8001)..."
python services/incidents/main.py &
INCIDENTS_PID=$!
echo "   PID: $INCIDENTS_PID"

# 2. Servicio de Inventory (puerto 8002)
echo ""
echo "📡 Iniciando servicio de Inventory (puerto 8002)..."
python services/inventory/main.py &
INVENTORY_PID=$!
echo "   PID: $INVENTORY_PID"

# Esperar a que los servicios estén listos
sleep 2

# 3. Servidor MCP company-tools (puerto 8000)
echo ""
echo "🚀 Iniciando servidor MCP company-tools (puerto 8000)..."
uvicorn mcps.company_tools.server:app --host 0.0.0.0 --port 8000 &
MCP_PID=$!
echo "   PID: $MCP_PID"

echo ""
echo "=" * 60
echo "✅ Servicios iniciados"
echo "=" * 60
echo "   Incidents API:   http://localhost:8001"
echo "   Inventory API:   http://localhost:8002"
echo "   MCP Server:      http://localhost:8000"
echo "   MCP SSE:         http://localhost:8000/mcp"
echo ""
echo "📋 Para probar:"
echo "   python scripts/test_mcp_playground.py"
echo ""
echo "🎮 Para MCP Playground:"
echo "   1. Reenvía el puerto 8000 con visibilidad pública"
echo "   2. Abre https://www.mcpplayground.tech/playground"
echo "   3. Pega la URL: https://<codespace>.<region>.github.dev:8000"
echo ""
echo "⚠️  Para detener: kill $INCIDENTS_PID $INVENTORY_PID $MCP_PID"
echo "=" * 60

# Esperar a que los procesos terminen
wait