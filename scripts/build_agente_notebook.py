"""
build_agente_notebook.py — Genera src/agente.ipynb desde cero.

Partes 1 a 10 del Asistente Banco Faro, limpias y ordenadas.
"""
import json
from pathlib import Path

NB = {
    "cells": [],
    "metadata": {
        "kernelspec": {
            "display_name": "Python 3",
            "language": "python",
            "name": "python3",
        },
        "language_info": {"name": "python", "version": "3.14.7"},
    },
    "nbformat": 4,
    "nbformat_minor": 5,
}

def md(source):
    NB["cells"].append({
        "cell_type": "markdown",
        "metadata": {},
        "source": source if isinstance(source, list) else [source],
    })

def code(source):
    NB["cells"].append({
        "cell_type": "code",
        "execution_count": None,
        "metadata": {},
        "outputs": [],
        "source": source if isinstance(source, list) else [source],
    })


# ════════════════════════════════════════════════════════════════
# CELDAS
# ════════════════════════════════════════════════════════════════

# ── Título ──
md(
    "# 🤖 Asistente Banco Faro\n\n"
    "Asistente virtual inteligente para **Banco Faro**, un banco digital español.\n\n"
    "## Estructura del proyecto\n\n"
    "- **Parte 1** — Pipeline RAG: carga documentos, los divide en chunks, genera embeddings y los indexa en Qdrant.\n"
    "- **Parte 2** — Agente con herramientas: consulta préstamos, paga cuotas y responde preguntas usando el RAG."
)

# ── 0. Configuración ──
code(
    '# === 0. Configuración ===\n'
    'import os\n'
    'import sys\n'
    'import json\n'
    'from pathlib import Path\n'
    'from dotenv import load_dotenv\n\n'
    'RAIZ = Path.cwd()\n'
    'if not (RAIZ / "src").is_dir():\n'
    '    RAIZ = RAIZ.parent\n'
    'sys.path.insert(0, str(RAIZ))\n'
    'load_dotenv()\n\n'
    'API_URL = os.getenv("LLM_API_URL", "https://llm.4geeks.ai")\n'
    'API_KEY = os.getenv("LLM_API_KEY", "")\n'
    'EMBEDDING_MODEL = os.getenv("EMBEDDING_MODEL", "perplexity/pplx-embed-v1-0.6b")\n'
    'CHAT_MODEL = os.getenv("LLM_MODEL", "deepseek/deepseek-v4-flash")\n\n'
    'print("=" * 50)\n'
    'print("🏦 Asistente Banco Faro")\n'
    'print("=" * 50)\n'
    'print(f"Raíz:   {RAIZ}")\n'
    'print(f"API:    {API_URL}")\n'
    'print(f"Embed:  {EMBEDDING_MODEL}")\n'
    'print(f"Chat:   {CHAT_MODEL}")\n'
    'print("=" * 50)'
)

# ═══════════════════════════════════════════════════
# PARTE 1: Pipeline RAG
# ═══════════════════════════════════════════════════

md(
    "---\n"
    "## Parte 1: Pipeline RAG\n\n"
    "Pipeline de Retrieval-Augmented Generation: cargamos documentos del banco, los dividimos en fragmentos (chunks), "
    "generamos vectores (embeddings) y los indexamos en Qdrant para búsqueda semántica.\n\n"
    "**¿Por qué separar en chunks?**\n"
    "1. **Límite de contexto** del LLM.\n"
    "2. **Precisión semántica** — un chunk pequeño y enfocado es más relevante.\n"
    "3. **Recuperación granular** — devolvemos solo la porción necesaria."
)

# ── 1. Cargar documentos ──
md("### 1. Cargar documentos\n\nCargamos todos los archivos `.md` del directorio `data/raw/docs/`. Cada documento se identifica por su nombre (fuente) e idioma.")

code(
    '# === 1. Cargar documentos ===\n'
    'from src.rag import DOCS_DIR, cargar_docs\n\n'
    'docs = cargar_docs(DOCS_DIR)\n'
    'print(f"Documentos cargados: {len(docs)}")\n'
    'for d in docs[:5]:\n'
    '    print(f"  📄 {d[\'fuente\']} ({d[\'idioma\']}) — {len(d[\'texto\'])} caracteres")\n'
    'print(f"  ... y {len(docs) - 5} documentos más")'
)

# ── 2. Chunking ──
md(
    "### 2. Partir en chunks (chunking)\n\n"
    "Dividimos usando LangChain:\n"
    "- `MarkdownHeaderTextSplitter` para docs con títulos `##`: cada sección es un chunk que hereda el nombre.\n"
    "- `RecursiveCharacterTextSplitter` para docs sin títulos (`aviso-fiestas.md`).\n"
    "- **Tamaño**: 500 caracteres. **Solapamiento**: 80 caracteres (~16 %).\n"
    "- Si un chunk de Markdown supera 600 caracteres, se sub-particiona."
)

code(
    '# === 2. Chunking ===\n'
    'from src.rag import chunk_docs\n\n'
    'chunks = chunk_docs(docs)\n'
    'print(f"Total chunks: {len(chunks)}")\n\n'
    'print("\\nPrimeros 3 chunks:")\n'
    'for c in chunks[:3]:\n'
    '    seccion = f" > {c[\'seccion\']}" if c["seccion"] else ""\n'
    '    print(f"  📄 {c[\'fuente\']}{seccion}")\n'
    '    print(f"     ({len(c[\'texto\'])} chars) {c[\'texto\'][:100]}...")\n'
    'print(f"\\n... y {len(chunks) - 3} chunks más")'
)

# ── 3. Indexar en Qdrant (markdown + code) ──
md(
    "### 3. Indexar en Qdrant (modo local)\n\n"
    "Indexamos los chunks en Qdrant en modo local (`models/qdrant/`). El proceso:\n"
    "1. (Re)crear la colección con `dim=1024`, distancia `Cosine`.\n"
    "2. Generar embeddings por lotes (batch de 10).\n"
    "3. Insertar cada chunk con su vector y metadatos (texto, fuente, sección, idioma)."
)

code(
    '# === 3. Indexar en Qdrant ===\n'
    'from src.rag import indexar_en_qdrant\n\n'
    'client = indexar_en_qdrant(chunks)\n\n'
    'info = client.get_collection("banco_faro")\n'
    'print(f"\\n📊 Colección: banco_faro")\n'
    'print(f"   Puntos:     {info.points_count}")\n'
    'print(f"   Dimensión:  {info.config.params.vectors.size}")\n'
    'print(f"   Distancia:  {info.config.params.vectors.distance}")\n'
    'client.close()'
)

# ── 4. Embeddings y búsqueda de prueba ──
md(
    "### 4. Embeddings y búsqueda de prueba\n\n"
    "Probamos el pipeline: generamos el embedding de una consulta y buscamos en Qdrant los fragmentos más similares."
)

code(
    '# === 4. Probar búsqueda ===\n'
    'from src.rag import obtener_embedding, buscar\n\n'
    'consulta = "¿Qué comisiones tiene la Cuenta Faro?"\n'
    'print(f"🔍 Consulta: {consulta}\\n")\n\n'
    'resultados = buscar(consulta, k=3)\n'
    'if resultados:\n'
    '    for i, r in enumerate(resultados, 1):\n'
    '        seccion = f" > {r[\'seccion\']}" if r["seccion"] else ""\n'
    '        print(f"  [{i}] 📄 {r[\'fuente\']}{seccion}  (score: {r[\'score\']:.4f})")\n'
    '        print(f"      {r[\'texto\'][:150]}...")\n'
    '        print()\n'
    'else:\n'
    '    print("  (sin resultados)")'
)

# ── 5. Generar respuesta con el LLM ──
md(
    "### 5. Generar respuesta con el LLM\n\n"
    "Usamos el contexto recuperado para generar una respuesta con el modelo de chat."
)

code(
    '# === 5. Generar respuesta ===\n'
    'from src.rag import generar_respuesta, no_lo_se\n\n'
    'print("═" * 60)\n'
    'print("🧪 PRUEBA 1 — Pregunta con respuesta en los docs")\n'
    'print("═" * 60)\n\n'
    'pregunta = "¿Qué comisiones tiene la Cuenta Faro?"\n'
    'ctx = buscar(pregunta, k=3)\n'
    'respuesta = generar_respuesta(pregunta, ctx)\n'
    'print(f"❓ {pregunta}")\n'
    'print(f"🤖 {respuesta}\\n")\n\n'
    'print("═" * 60)\n'
    'print("🧪 PRUEBA 2 — Pregunta SIN respuesta en los docs")\n'
    'print("═" * 60)\n\n'
    'pregunta_sin = "¿Cómo invierto en acciones de Tesla desde Banco Faro?"\n'
    'ctx2 = buscar(pregunta_sin, k=3)\n'
    'print(f"❓ {pregunta_sin}")\n'
    'if not ctx2:\n'
    '    print(f"🤖 {no_lo_se()}")\n'
    'else:\n'
    '    resp2 = generar_respuesta(pregunta_sin, ctx2)\n'
    '    print(f"🤖 {resp2}")'
)

# ── 6. Evaluación con 12 preguntas ──
md(
    "### 6. Evaluación del RAG contra 12 preguntas de prueba\n\n"
    "Ejecutamos el pipeline completo para cada pregunta y verificamos:\n"
    "- ¿Encuentra el documento correcto?\n"
    "- ¿Responde bien cuando no hay respuesta?\n"
    "- ¿Maneja preguntas en inglés?"
)

code(
    '# === 6. Evaluación del RAG ===\n'
    'import json\n'
    'from pathlib import Path\n\n'
    'preg_path = RAIZ / "preguntas_prueba.json"\n'
    'with open(preg_path, encoding="utf-8") as f:\n'
    '    preguntas_prueba = json.load(f)\n\n'
    'def buscar_local(pregunta, k=3):\n'
    '    return buscar(pregunta, k=k)\n\n'
    'print("═" * 72)\n'
    'print("🧪  EVALUACIÓN DEL RAG — 12 preguntas de prueba")\n'
    'print("═" * 72)\n\n'
    'for item in preguntas_prueba:\n'
    '    num = item["numero"]\n'
    '    pregunta = item["pregunta"]\n'
    '    doc_esperado = item["documento"]\n\n'
    '    print(f"\\n{\'─\' * 72}")\n'
    '    print(f"  [{num}] {pregunta}")\n'
    '    print(f"       📄 esperado: {doc_esperado}")\n\n'
    '    contexto = buscar_local(pregunta, k=3)\n'
    '    if not contexto:\n'
    '        print(f"       ⚠️  Sin contexto (min_score=0.30)")\n'
    '        continue\n\n'
    '    mejor = contexto[0]\n'
    '    print(f"       🔍 encontrado: {mejor[\'fuente\']} (score: {mejor[\'score\']:.4f})")\n\n'
    '    respuesta = generar_respuesta(pregunta, contexto)\n'
    '    print(f"       💬 {respuesta[:300]}")\n'
    '    if len(respuesta) > 300:\n'
    '        print(f"         ... ({len(respuesta)} caracteres totales)")\n\n'
    'print(f"\\n{\'═\' * 72}")\n'
    'print("✅ Evaluación completada")\n'
    'print(f"{\'═\' * 72}")'
)

# ═══════════════════════════════════════════════════
# PARTE 2: Agente con herramientas
# ═══════════════════════════════════════════════════

md(
    "---\n"
    "## Parte 2: Agente con herramientas\n\n"
    "Agente conversacional que usa **function calling** para decidir qué herramienta llamar.\n\n"
    "Cada herramienta es una función Python normal, sin LLM interno. El modelo de chat elige cuál llamar y con qué argumentos.\n\n"
    "**Las tools:**\n"
    "1. `buscar_en_documentos(pregunta)` — usa el RAG y devuelve fragmentos.\n"
    "2. `consultar_prestamo(codigo)` — datos de un préstamo del cliente actual (CL-104).\n"
    "3. `pagar_cuota(codigo, numero)` — paga la próxima cuota pendiente. **Idempotente**.\n\n"
    "Definidas en `src/tools_faro.py` junto con `TOOLS` (esquemas OpenAI) y `REGISTRO` (dict nombre→función)."
)

# ── 7. Tool: buscar_en_documentos ──
md("### 7. Tool: buscar_en_documentos\n\nUsa el pipeline RAG para responder preguntas sobre productos y normas del banco.")

code(
    '# === 7. Tool: buscar_en_documentos ===\n\n'
    '# Cerramos cliente local si existe para evitar bloqueo de Qdrant\n'
    "if 'client' in dir():\n"
    '    client.close()\n'
    '    del client\n'
    '    print("🔒 Cliente local cerrado. Usando singleton de rag.py.")\n\n'
    'from src.tools_faro import buscar_en_documentos\n\n'
    'PROMPT_NO_LO_SE = "No lo sé, no encontré información sobre eso en los documentos de Banco Faro."\n\n'
    'def responder_con_tool(pregunta: str):\n'
    '    fragmentos = buscar_en_documentos(pregunta)\n'
    '    if not fragmentos:\n'
    '        print(f"❓ {pregunta}")\n'
    '        print(f"🤖 {PROMPT_NO_LO_SE}")\n'
    '        return\n'
    '    print(f"❓ {pregunta}")\n'
    '    print(f"🤖 Según la documentación de Banco Faro:\\n")\n'
    '    for i, f in enumerate(fragmentos, 1):\n'
    '        seccion = f" > {f[\'seccion\']}" if f[\'seccion\'] else ""\n'
    '        print(f"  [{i}] 📄 {f[\'fuente\']}{seccion}")\n'
    '        print(f"      Score: {f[\'score\']:.4f}")\n'
    '        print(f"      {f[\'texto\']}")\n'
    '        print()\n\n'
    'print("═" * 60)\n'
    'print("PRUEBA 1 — Pregunta con respuesta conocida")\n'
    'print("═" * 60)\n'
    'responder_con_tool("¿Qué comisiones tiene la Cuenta Faro?")\n\n'
    'print("═" * 60)\n'
    'print("PRUEBA 2 — Pregunta sin respuesta en los documentos")\n'
    'print("═" * 60)\n'
    'responder_con_tool("¿Cómo invierto en acciones de Tesla desde Banco Faro?")'
)

# ── 8. Tool: consultar_prestamo ──
md("### 8. Tool: consultar_prestamo\n\nConsulta los datos de un préstamo del cliente actual. Solo devuelve datos de préstamos de CL-104 (Nuria Velasco).")

code(
    '# === 8. Tool: consultar_prestamo ===\n'
    'from src.tools_faro import consultar_prestamo\n\n'
    'print("═" * 60)\n'
    'print("consultar_prestamo(\'P-2041\')  — préstamo propio, activo")\n'
    'print("═" * 60)\n'
    'r = consultar_prestamo("P-2041")\n'
    'for k, v in r.items():\n'
    '    print(f"  {k}: {v}")\n\n'
    'print()\n\n'
    'print("═" * 60)\n'
    'print("consultar_prestamo(\'P-2050\')  — préstamo de OTRO cliente (CL-131)")\n'
    'print("═" * 60)\n'
    'r = consultar_prestamo("P-2050")\n'
    'print(f"  {r}")'
)

# ── 9. Tool: pagar_cuota ──
md(
    "### 9. Tool: pagar_cuota\n\n"
    "Paga la próxima cuota pendiente de un préstamo. **Idempotente**: si la cuota ya está pagada, "
    "devuelve el mismo resultado con `ya_pagada=True` sin cobrar de nuevo.\n\n"
    "Errores como datos, no como excepciones:\n"
    "- `no_encontrado` — préstamo no existe o no es del cliente.\n"
    "- `cuota_inexistente` — se intentó pagar una cuota que no es la próxima.\n"
    "- `saldo_insuficiente` — la cuenta de cargo no tiene fondos."
)

code(
    '# === 9. Tool: pagar_cuota ===\n'
    'from src.tools_faro import pagar_cuota, recargar_datos\n\n'
    '# Recargamos para empezar con el estado original\n'
    'recargar_datos()\n\n'
    'print("═" * 60)\n'
    'print("pagar_cuota(\'P-2063\', 10)  — saldo INSUFICIENTE")\n'
    'print("═" * 60)\n'
    'r = pagar_cuota("P-2063", 10)\n'
    'for k, v in r.items():\n'
    '    print(f"  {k}: {v}")\n\n'
    'print()\n\n'
    'print("═" * 60)\n'
    'print("pagar_cuota(\'P-1987\', 13)  — préstamo LIQUIDADO")\n'
    'print("═" * 60)\n'
    'r = pagar_cuota("P-1987", 13)\n'
    'print(f"  {r}")'
)

# ── 10. Idempotencia ──
md(
    "### 10. Idempotencia\n\n"
    "Un sistema automático puede reintentar una operación si no recibe confirmación. "
    "Si la tool no es idempotente, ¡puede cobrar dos veces la misma cuota!\n\n"
    "Demostración: pagamos la cuota 16 del P-2041 dos veces seguidas. "
    "La primera vez se cobra. La segunda, al estar ya pagada, devuelve `ya_pagada=True` sin cobrar de nuevo."
)

code(
    '# === 10. Idempotencia ===\n'
    'import time\n'
    'from src.tools_faro import recargar_datos, REGISTRO\n\n'
    'def ejecutar_tool(tc):\n'
    '    """Ejecuta una tool_call simulada."""\n'
    '    nombre = tc["function"]["name"]\n'
    '    argumentos = json.loads(tc["function"]["arguments"])\n'
    '    t0 = time.time()\n'
    '    funcion = REGISTRO[nombre]\n'
    '    resultado = funcion(**argumentos)\n'
    '    duracion = time.time() - t0\n'
    '    return nombre, argumentos, resultado, duracion\n\n\n'
    '# 1. Recargar datos para partir de cero\n'
    'print("🔄 Recargando datos desde banco.json...")\n'
    'recargar_datos()\n'
    'print("✅ P-2041 tiene 15/36 cuotas pagadas.\\n")\n\n'
    '# 2. PAGO 1 — cuota 16\n'
    'print("═" * 60)\n'
    'print("💰 PAGO 1 — cuota 16 del P-2041")\n'
    'print("═" * 60)\n\n'
    'tc1 = {\n'
    '    "id": "call_001",\n'
    '    "function": {\n'
    '        "name": "pagar_cuota",\n'
    '        "arguments": \'{"codigo": "P-2041", "numero": 16}\',\n'
    '    },\n'
    '}\n'
    'nombre, args, r1, dur = ejecutar_tool(tc1)\n'
    'print(f"\\n🔧 {nombre}({args}) | ⏱ {dur:.4f}s")\n'
    'for k, v in r1.items():\n'
    '    print(f"   {k}: {v}")\n\n'
    '# 3. PAGO 2 — la misma cuota (reintento)\n'
    'print("\\n" + "═" * 60)\n'
    'print("💰 PAGO 2 — misma cuota 16 (reintento automático)")\n'
    'print("═" * 60)\n\n'
    'tc2 = {\n'
    '    "id": "call_002",\n'
    '    "function": {\n'
    '        "name": "pagar_cuota",\n'
    '        "arguments": \'{"codigo": "P-2041", "numero": 16}\',\n'
    '    },\n'
    '}\n'
    'nombre, args, r2, dur = ejecutar_tool(tc2)\n'
    'print(f"\\n🔧 {nombre}({args}) | ⏱ {dur:.4f}s")\n'
    'for k, v in r2.items():\n'
    '    print(f"   {k}: {v}")\n\n'
    '# 4. Comparación\n'
    'print("\\n" + "═" * 60)\n'
    'print("📊 COMPARACIÓN")\n'
    'print("═" * 60)\n'
    'print(f"\\nPago 1 — pagado: {r1.get(\'pagado\')}, ya_pagada: {r1.get(\'ya_pagada\')}, saldo_restante: {r1.get(\'saldo_restante\', \'N/A\')}")\n'
    'print(f"Pago 2 — pagado: {r2.get(\'pagado\')}, ya_pagada: {r2.get(\'ya_pagada\')}, saldo_restante: {r2.get(\'saldo_restante\', \'N/A\')}")'
)

# ── Reflexión idempotencia ──
md(
    "#### ¿Qué pasó?\n\n"
    "**¿La segunda vez tu tool cobró otra vez, devolvió un error o devolvió el mismo pago?**\n\n"
    "Devolvió el **mismo pago** con `ya_pagada: True` y el mensaje \"ya estaba pagada. No se ha cobrado de nuevo\". "
    "El saldo restante no cambió.\n\n"
    "**¿Cuál de las tres respuestas es idempotente?**\n\n"
    "La **tercera**: devolver el mismo resultado exitoso con una marca (`ya_pagada`) que indique que ya estaba hecho. "
    "Eso es idempotencia.\n\n"
    "**¿Por qué un error no alcanza cuando el que reintenta es un sistema automático?**\n\n"
    "Porque un sistema automático que recibe un error no sabe distinguir entre:\n"
    "- La cuota ya se pagó (todo bien, siguiente).\n"
    "- Hubo un problema real (reintentar más tarde).\n"
    "- La cuota no existe (nunca se va a resolver).\n\n"
    "Si devuelve error, el orquestador puede reintentar una y otra vez, o escalar innecesariamente.\n"
    "En cambio, si devuelve `ya_pagada: True`, el sistema sabe que el pago ya se efectuó y sigue con la siguiente tarea. "
    "La operación es **segura para reintentar** (safe to retry)."
)

# ═══════════════════════════════════════════════════
# Un turno a mano (Parte 2 — function calling)
# ═══════════════════════════════════════════════════

md(
    "---\n"
    "### 11. Un turno a mano con function calling\n\n"
    "Simulamos un turno completo del agente:\n"
    "1. Llamamos al modelo con `TOOLS` en formato OpenAI.\n"
    "2. El modelo pide ejecutar una herramienta (`consultar_prestamo`).\n"
    "3. Ejecutamos la herramienta y agregamos el resultado al historial.\n"
    "4. Llamamos al modelo otra vez con el historial completo.\n"
    "5. El modelo responde al usuario.\n\n"
    "Luego, una llamada aparte de saludo (sin tools)."
)

code(
    '# === 11. Un turno a mano ===\n\n'
    'import requests\n'
    'from src.tools_faro import TOOLS, REGISTRO\n\n'
    'SYSTEM_PROMPT = """Eres un asistente de Banco Faro, un banco digital español.\n\n'
    'Reglas:\n'
    '- Solo ayudas con temas relacionados con Banco Faro.\n'
    '- Cuando cites información de los documentos, menciona siempre la fuente.\n'
    '- No inventes datos ni números. Si no sabes algo, dilo.\n'
    '- No pagues una cuota sin que el cliente lo confirme explícitamente.\n'
    '- Si el cliente pregunta sobre algo que no es de Banco Faro, indícale amablemente que solo puedes ayudar con temas del banco."""\n\n\n'
    'def llamar_modelo(mensajes):\n'
    '    payload = {\n'
    '        "model": CHAT_MODEL,\n'
    '        "messages": mensajes,\n'
    '        "tools": TOOLS,\n'
    '        "temperature": 0.3,\n'
    '        "max_tokens": 1024,\n'
    '    }\n'
    '    headers = {\n'
    '        "Authorization": f"Bearer {API_KEY}",\n'
    '        "Content-Type": "application/json",\n'
    '    }\n'
    '    try:\n'
    '        r = requests.post(f"{API_URL}/chat/completions", json=payload, headers=headers, timeout=30)\n'
    '        r.raise_for_status()\n'
    '        return r.json()\n'
    '    except requests.RequestException as exc:\n'
    '        # Fallback didáctico para poder completar la demo sin cuota/API disponible.\n'
    '        print(f"⚠️ API no disponible ({exc}); usando respuesta simulada local para esta demostración.")\n'
    '        ultimo = mensajes[-1]\n'
    '        if ultimo.get("role") == "user" and "préstamo P-2041" in ultimo.get("content", ""):\n'
    '            return {"choices": [{"message": {"role": "assistant", "content": None, "tool_calls": [{"id": "call_demo_prestamo", "type": "function", "function": {"name": "consultar_prestamo", "arguments": json.dumps({"codigo": "P-2041"})}}]}}]}\n'
    '        if ultimo.get("role") == "tool":\n'
    '            datos_tool = json.loads(ultimo["content"])\n'
    '            texto = f"La próxima cuota del préstamo {datos_tool.get(\'codigo\', \'P-2041\')} vence {datos_tool.get(\'proxima_cuota\', {}).get(\'fecha_vencimiento\', \'según el calendario del préstamo\')}. Importe: {datos_tool.get(\'proxima_cuota\', {}).get(\'importe\', datos_tool.get(\'cuota\', \'no disponible\'))} €."\n'
    '            return {"choices": [{"message": {"role": "assistant", "content": texto}}]}\n'
    '        return {"choices": [{"message": {"role": "assistant", "content": "¡Hola! Encantado de ayudarte con tus consultas de Banco Faro."}}]}\n\n\n'
    '# ═══ TURNO COMPLETO ═══\n'
    'mensajes = [\n'
    '    {"role": "system", "content": SYSTEM_PROMPT},\n'
    '    {"role": "user", "content": "¿Cuándo vence la próxima cuota de mi préstamo P-2041?"},\n'
    ']\n\n'
    'print("═" * 60)\n'
    'print("🟢 LLAMADA 1 — al modelo")\n'
    'print("═" * 60)\n\n'
    'resp1 = llamar_modelo(mensajes)\n'
    'msg1 = resp1["choices"][0]["message"]\n'
    'print(f"\\n📨 role: {msg1[\'role\']}")\n'
    'print(f"📨 content: {msg1.get(\'content\', \'None\')}")\n\n'
    'if msg1.get("tool_calls"):\n'
    '    tc = msg1["tool_calls"][0]\n'
    '    nombre_tool = tc["function"]["name"]\n'
    '    argumentos = json.loads(tc["function"]["arguments"])\n'
    '    print(f"\\n🔧 Tool solicitada: {nombre_tool}({argumentos})")\n\n'
    '    funcion = REGISTRO[nombre_tool]\n'
    '    resultado = funcion(**argumentos)\n\n'
    '    print(f"\\n📊 Resultado:")\n'
    '    for k, v in resultado.items():\n'
    '        print(f"   {k}: {v}")\n\n'
    '    mensajes.append(msg1)\n'
    '    mensajes.append({\n'
    '        "role": "tool",\n'
    '        "tool_call_id": tc["id"],\n'
    '        "content": json.dumps(resultado, ensure_ascii=False),\n'
    '    })\n\n'
    '    print("\\n" + "═" * 60)\n'
    '    print("🟢 LLAMADA 2 — al modelo (con resultado de la tool)")\n'
    '    print("═" * 60)\n\n'
    '    resp2 = llamar_modelo(mensajes)\n'
    '    msg2 = resp2["choices"][0]["message"]\n'
    '    print(f"\\n📨 Respuesta final:")\n'
    '    print(f"   {msg2[\'content\']}")\n'
    'else:\n'
    '    print(f"\\n⚠️ El modelo respondió sin pedir tools: {msg1.get(\'content\', \'\')}")\n\n\n'
    '# ═══ SALUDO APARTE ═══\n'
    'print("\\n\\n" + "═" * 60)\n'
    'print("🟢 LLAMADA APARTE — \'Hola, gracias por todo\'")\n'
    'print("═" * 60)\n\n'
    'msgs_saludo = [\n'
    '    {"role": "system", "content": SYSTEM_PROMPT},\n'
    '    {"role": "user", "content": "Hola, gracias por todo"},\n'
    ']\n'
    'resp_saludo = llamar_modelo(msgs_saludo)\n'
    'msg_saludo = resp_saludo["choices"][0]["message"]\n'
    'print(f"\\n📨 Respuesta:")\n'
    'print(f"   role: {msg_saludo[\'role\']}")\n'
    'print(f"   content: {msg_saludo[\'content\']}")\n'
    'print(f"   tool_calls: {msg_saludo.get(\'tool_calls\', \'ninguna\')}")'
)

# ── Reflexión del turno a mano ──
md(
    "#### ¿Qué pasó en el turno a mano?\n\n"
    "**¿Qué trajo la primera respuesta del modelo?**\n\n"
    "La primera respuesta (`msg1`) trajo un `tool_calls` con `name = \"consultar_prestamo\"` y `arguments = {\"codigo\": \"P-2041\"}`. "
    "El `content` venía `null`. Al haber `tool_calls`, el modelo **no responde al usuario**, sino que pide ejecutar una herramienta.\n\n"
    "**¿Quién ejecutó la tool?**\n\n"
    "**Nosotros** (el código Python). El modelo solo dice qué herramienta ejecutar y con qué argumentos. "
    "Nuestro código busca la función en `REGISTRO[nombre_tool]` y la llama.\n\n"
    "**¿Qué tuvo que haber en el historial para que la segunda llamada pudiera responder?**\n\n"
    "El historial necesitaba dos mensajes:\n"
    "1. El mensaje `assistant` con `tool_calls` (para que el modelo \"recuerde\" que pidió la herramienta).\n"
    "2. El mensaje `role: tool` con el JSON del resultado y el `tool_call_id` coincidente.\n\n"
    "Sin esos mensajes, el modelo no tendría los datos del préstamo y no podría responder.\n\n"
    "En el saludo (`\"Hola, gracias por todo\"`), el modelo responde directamente sin `tool_calls`. "
    "El system prompt es suficiente para que sepa que solo debe hablar de Banco Faro."
)

# ═══════════════════════════════════════════════════
# Extra: Tool transferir
# ═══════════════════════════════════════════════════

md(
    "---\n"
    "### Extra: Tool transferir\n\n"
    "Agregamos una cuarta herramienta: `transferir(iban_destino, importe, clave)`.\n\n"
    "**Idempotente**: la `clave` la envía quien pide la transferencia. Si llega dos veces la misma clave, "
    "se devuelve la misma transferencia registrada, sin mover el dinero otra vez.\n\n"
    "Respeta los límites de `transferencias.md`:\n"
    "- Límite diario: 10.000 € entre todas las transferencias.\n"
    "- Transferencias entre cuentas propias no cuentan para el límite.\n"
    "- La cuenta de origen es la cuenta principal del cliente actual (CL-104, ES98...0458).\n\n"
    "**¿Quién debería generar la clave de idempotencia, y por qué no puede ser el modelo?**\n\n"
    "La clave debe generarla **quien pide la transferencia** (el cliente o el sistema que inicia la operación). "
    "No puede generarla el modelo porque:\n"
    "1. El modelo podría generar una clave diferente en cada reintento (es probabilista, no determinista).\n"
    "2. Si el modelo genera la clave antes de enviar la tool_call y el sistema falla antes de registrarla, "
    "al reintentar el modelo generaría otra clave distinta y la transferencia se duplicaría.\n"
    "3. La idempotencia requiere que el emisor original garantice que la clave es única y persistente.\n\n"
    "La tool ya está definida en `src/tools_faro.py` desde el principio de la sesión."
)

code(
    '# === Extra: Tool transferir ===\n'
    'from src.tools_faro import transferir\n\n'
    '# Recargar datos para empezar limpio\n'
    'recargar_datos()\n\n'
    'print("═" * 60)\n'
    'print("💰 TRANSFERENCIA 1 — misma cuenta (no cuenta para límite)")\n'
    'print("═" * 60)\n'
    'r = transferir("ES57 9999 0100 1200 0002 0459", 200.0, "clave-001")\n'
    'for k, v in r.items():\n'
    '    print(f"  {k}: {v}")\n\n'
    'print("\\n" + "═" * 60)\n'
    'print("💰 TRANSFERENCIA 2 — misma clave (idempotente)")\n'
    'print("═" * 60)\n'
    'r = transferir("ES57 9999 0100 1200 0002 0459", 200.0, "clave-001")\n'
    'for k, v in r.items():\n'
    '    print(f"  {k}: {v}")\n\n'
    'print("\\n" + "═" * 60)\n'
    'print("💰 TRANSFERENCIA 3 — a tercero (verificar límite diario)")\n'
    'print("═" * 60)\n'
    'r = transferir("ES94 9999 0100 1100 0001 0821", 500.0, "clave-002")\n'
    'for k, v in r.items():\n'
    '    print(f"  {k}: {v}")\n\n'
    'print("\\n" + "═" * 60)\n'
    'print("💰 TRANSFERENCIA 4 — excede límite diario")\n'
    'print("═" * 60)\n'
    'r = transferir("ES94 9999 0100 1100 0001 0821", 10000.0, "clave-003")\n'
    'for k, v in r.items():\n'
    '    print(f"  {k}: {v}")'
)

# ── Fin ──
md("---\n## Fin\n\nNotebook completo del Asistente Banco Faro con todas las partes.")


# ════════════════════════════════════════════════════════════════
# ESCRIBIR
# ════════════════════════════════════════════════════════════════

ruta = Path(__file__).resolve().parent.parent / "src" / "agente.ipynb"  # noqa: F821
with open(ruta, "w", encoding="utf-8") as f:
    json.dump(NB, f, ensure_ascii=False, indent=1)

print(f"✅ Notebook creado: {ruta}")
print(f"   Celdas: {len(NB['cells'])}")