"""
Punto de entrada del Asistente Banco Faro.
Inicializa el pipeline RAG y el agente conversacional.
"""

import os
import sys
from pathlib import Path

# Asegurar que podemos importar desde src/
RAIZ = Path(__file__).resolve().parent
sys.path.insert(0, str(RAIZ))

from utils import (
    DOCS_DIR,
    DATA_DIR,
    MODELS_DIR,
    cargar_banco_json,
    cargar_datos,
    db_connect,
)
from rag import inicializar, buscar, generar_respuesta, no_lo_se


def iniciar_asistente(reindexar: bool = False):
    """
    Inicializa el asistente completo:
    1. Carga datos del banco (JSON)
    2. Inicializa pipeline RAG (índice Qdrant)
    3. Conecta base de datos (si está disponible)
    """
    print("=" * 50)
    print("🏦 Asistente Banco Faro")
    print("=" * 50)

    # 1. Cargar datos del banco
    print("\n📊 Cargando datos del banco...")
    try:
        data = cargar_banco_json()
        print(f"   ✓ {len(data.get('clientes', []))} clientes")
        print(f"   ✓ {len(data.get('cuentas', []))} cuentas")
        print(f"   ✓ {len(data.get('prestamos', []))} préstamos")
    except FileNotFoundError as e:
        print(f"   ⚠️  {e}")

    # 2. Inicializar pipeline RAG
    print("\n🧠 Inicializando pipeline RAG...")
    client = inicializar(forzar_reindexar=reindexar)
    print("   ✓ Pipeline RAG listo")
    print("   ✓ Pipeline RAG listo")

    # 3. Conectar base de datos (opcional)
    print("\n🗄️  Base de datos...")
    try:
        engine = db_connect()
        print("   ✓ Conexión exitosa")
    except Exception as e:
        print(f"   ⚠️  No conectado: {e}")
        engine = None

    print("\n" + "=" * 50)
    print("🚀 Asistente Banco Faro listo para usarse")
    print("=" * 50)

    return client


if __name__ == "__main__":
    client = iniciar_asistente()

    # Demo interactiva
    print("\n💬 Escribe tu consulta (o 'salir'):\n")
    while True:
        try:
            consulta = input("❓ > ").strip()
            if consulta.lower() in ("salir", "exit", "q"):
                break
            if not consulta:
                continue
            fragmentos = buscar(consulta)
            respuesta = generar_respuesta(consulta, fragmentos)
            print(f"\n🤖 {respuesta}\n")
        except (KeyboardInterrupt, EOFError):
            break

    print("\n👋 ¡Hasta luego!")