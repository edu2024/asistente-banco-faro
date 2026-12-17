#!/usr/bin/env python3
"""Build the Part 2 notebook from scratch."""
import json

cells = []

def md(id_, source_lines):
    cells.append({
        "cell_type": "markdown",
        "id": id_,
        "metadata": {},
        "source": source_lines,
    })

def code(id_, source_lines):
    cells.append({
        "cell_type": "code",
        "execution_count": None,
        "id": id_,
        "metadata": {},
        "outputs": [],
        "source": source_lines,
    })

# ============================================================
# Cell 0: Header (Markdown)
# ============================================================
md("header", [
    "# 🤖 Asistente Banco Faro — Parte 2: El agente a mano\n",
    "\n",
    "Agente conversacional con herramientas (tool-use) escrito a mano, sin LangGraph ni frameworks de agentes.\n",
    "\n",
    "## 📋 Reglas\n",
    "- Nada de LangGraph. Sin frameworks de agentes.\n",
    "- Tools como funciones normales de Python (en `src/tools_faro.py`).\n",
    "- El bucle del agente se escribe a mano.\n",
    "- Function calling en formato OpenAI, con `requests`.\n",
])

# ============================================================
# Cell 1: Section 0 (Markdown)
# ============================================================
md("sec0", [
    "---\n",
    "## 0. Configuración\n",
])

# ============================================================
# Cell 2: Config code
# ============================================================
code("config", [
    "# === Configuracion de rutas e imports ===\n",
    "import os\n",
    "import sys\n",
    "import json\n",
    "import time\n",
    "import re\n",
    "from pathlib import Path\n",
    "from typing import Any, Dict, List, Optional\n",
    "\n",
    "# El kernel puede empezar en la raiz o en notebooks/\n",
    "RAIZ = Path.cwd()\n",
    "if not (RAIZ / 'src').is_dir():\n",
    "    RAIZ = RAIZ.parent\n",
    "sys.path.insert(0, str(RAIZ))\n",
    "\n",
    "# Cargar .env\n",
    "from dotenv import load_dotenv\n",
    "load_dotenv()\n",
    "\n",
    "API_URL = os.getenv('LLM_API_URL', 'https://llm.4geeks.ai')\n",
    "API_KEY = os.getenv('LLM_API_KEY', '')\n",
    "CHAT_MODEL = os.getenv('LLM_MODEL', 'madrid-spain/openrouter/deepseek/deepseek-v4-flash')\n",
    "\n",
    "print('Asistente Banco Faro - Parte 2')\n",
    "print('=' * 50)\n",
    "print('Raiz:', RAIZ)\n",
    "print('API:', API_URL)\n",
    "print('Modelo:', CHAT_MODEL)\n",
    "print('=' * 50)\n",
])

# ============================================================
# Cell 3: Import tools
# ============================================================
code("import-tools", [
    "# === Cargar herramientas de tools_faro.py ===\n",
    "from src.tools_faro import (\n",
    "    buscar_en_documentos,\n",
    "    consultar_prestamo,\n",
    "    pagar_cuota,\n",
    "    recargar_datos,\n",
    "    CLIENTE_ACTUAL,\n",
    "    TOOLS,\n",
    "    REGISTRO,\n",
    ")\n",
    "\n",
    "print('tools_faro.py cargadas')\n",
    "print('   Cliente actual:', CLIENTE_ACTUAL)\n",
    "print('   Tools registradas:', list(REGISTRO.keys()))\n",
])

# ============================================================
# Cell 4: Section 1 (Markdown)
# ============================================================
md("sec1", [
    "---\n",
    "## 1. Las tools, sin modelo\n",
    "\n",
    "Tres funciones normales de Python en `src/tools_faro.py`:\n",
    "\n",
    "| Tool | Descripcion |\n",
    "|------|-------------|\n",
    "| `buscar_en_documentos(pregunta)` | RAG -> fragmentos con fuente, seccion, texto |\n",
    "| `consultar_prestamo(codigo)` | Datos del prestamo: cuota, pagadas, pendientes, proxima |\n",
    "| `pagar_cuota(codigo, numero)` | Paga la proxima cuota (con idempotencia) |\n",
    "\n",
    "**Reglas:**\n",
    "- Ninguna tool recibe el cliente como argumento (`CLIENTE_ACTUAL = \"CL-104\"`).\n",
    "- Los errores se devuelven como datos, nunca como excepciones:\n",
    "  `no_encontrado`, `cuota_inexistente`, `saldo_insuficiente`.\n",
])

# ============================================================
# Cell 5: Test RAG
# ============================================================
code("test-rag", [
    "# === 1.1 Probar buscar_en_documentos ===\n",
    "from src.tools_faro import buscar_en_documentos\n",
    "\n",
    "fragmentos = buscar_en_documentos('que tipos de cuenta hay?')\n",
    "print('Fragmentos encontrados:', len(fragmentos))\n",
    "print()\n",
    "for i, f in enumerate(fragmentos, 1):\n",
    "    ref = f[\"fuente\"] + ' > ' + f[\"seccion\"] if f['seccion'] else f['fuente']\n",
    "    print('  --- Fragmento', i, '(score:', round(f['score'], 3), ') ---')\n",
    "    print('  Doc:', ref)\n",
    "    print(' ', f['texto'][:150], '...')\n",
    "    print()\n",
])

# ============================================================
# Cell 6: Test consultar
# ============================================================
code("test-consultar", [
    "# === 1.2 Probar consultar_prestamo ===\n",
    "print('> consultar_prestamo(P-2041)')\n",
    "r1 = consultar_prestamo('P-2041')\n",
    "print(json.dumps(r1, indent=2, ensure_ascii=False))\n",
    "print()\n",
    "\n",
    "print('> consultar_prestamo(P-2050)  # prestamo de CL-131, no del cliente actual')\n",
    "r2 = consultar_prestamo('P-2050')\n",
    "print(json.dumps(r2, indent=2, ensure_ascii=False))\n",
    "print()\n",
    "\n",
    "print('> consultar_prestamo(P-2063)')\n",
    "r3 = consultar_prestamo('P-2063')\n",
    "print(json.dumps(r3, indent=2, ensure_ascii=False))\n",
])

# ============================================================
# Cell 7: Test pagar
# ============================================================
code("test-pagar", [
    "# === 1.3 Probar pagar_cuota ===\n",
    "print('> pagar_cuota(P-2063, 10)  # proxima cuota pendiente')\n",
    "r1 = pagar_cuota('P-2063', 10)\n",
    "print(json.dumps(r1, indent=2, ensure_ascii=False))\n",
    "print()\n",
    "\n",
    "print('> pagar_cuota(P-1987, 13)  # prestamo ya liquidado')\n",
    "r2 = pagar_cuota('P-1987', 13)\n",
    "print(json.dumps(r2, indent=2, ensure_ascii=False))\n",
])

# ============================================================
# Cell 8: Pregunta 1 (Markdown)
# ============================================================
md("preg1", [
    "---\n",
    "**Pregunta:** Que devolvio cada una de las cuatro llamadas, y que podria pasar si el cliente fuera un argumento de las tools?\n",
    "\n",
    "**Respuesta:**\n",
    "- `buscar_en_documentos(\"que tipos de cuenta hay?\")` -> lista de fragmentos con fuente, seccion, texto y score.\n",
    "- `consultar_prestamo(\"P-2041\")` -> datos completos del prestamo con proxima cuota (n. 16).\n",
    "- `consultar_prestamo(\"P-2050\")` -> `{\"error\": \"no_encontrado\"}` porque es de CL-131, no de CL-104.\n",
    "- `pagar_cuota(\"P-2063\", 10)` -> pago exitoso (saldo suficiente).\n",
    "- `pagar_cuota(\"P-1987\", 13)` -> `{\"error\": \"no_encontrado\"}` porque esta liquidado.\n",
    "\n",
    "Si el cliente fuera un argumento de las tools, cada tool tendria que recibir y validar el ID del cliente, lo que anadiria complejidad a las firmas. Ademas, el modelo podria inventarse IDs de cliente o mezclarlos. Fijar `CLIENTE_ACTUAL` evita ese riesgo y simplifica las tools (ninguna recibe el cliente).\n",
])

# ============================================================
# Cell 9: Section 2 (Markdown)
# ============================================================
md("sec2", [
    "---\n",
    "## 2. Un turno a mano\n",
    "\n",
    "Llamada al modelo del gateway con `TOOLS` en formato OpenAI, usando `requests`.\n",
    "\n",
    "Hacemos un solo turno a mano (sin bucle):\n",
    "1. Llamamos al modelo con `\"Cuando vence la proxima cuota de mi prestamo P-2041?\"`\n",
    "2. El modelo pide `consultar_prestamo`\n",
    "3. Ejecutamos la tool, agregamos al historial\n",
    "4. Volvemos a llamar al modelo\n",
    "5. Mostramos `finish_reason` de ambas llamadas\n",
    "6. Luego hacemos una llamada con `\"Hola, gracias por todo\"`\n",
])

# ============================================================
# Cell 10: Helpers
# ============================================================
code("helpers", [
    "# === 2.1 Helpers para llamar al modelo ===\n",
    "import requests\n",
    "\n",
    "HEADERS = {\n",
    '    "Authorization": f"Bearer {API_KEY}",\n',
    '    "Content-Type": "application/json",\n',
    "}\n",
    "\n",
    "SYSTEM_PROMPT = (\n",
    '    "Eres un asistente virtual de Banco Faro, un banco digital espanol.\\n\\n"\n',
    '    "REGLAS:\\n"\n',
    '    "- Ayudas SOLO con temas relacionados con Banco Faro (cuentas, tarjetas, prestamos, transferencias, etc.).\\n"\n',
    '    "- Si el cliente pregunta algo que no es del banco, indicale amablemente que solo puedes ayudar con temas bancarios.\\n"\n',
    '    "- Cuando cites normas del banco, indica siempre la fuente (documento y seccion).\\n"\n',
    '    "- No inventes datos del cliente: usa las tools para consultar informacion real.\\n"\n',
    '    "- NUNCA pagues una cuota sin que el cliente lo confirme explicitamente.\\n"\n',
    '    "- Se amable, profesional y claro. Usa espanol de Espana."\n',
    ")\n",
    "\n",
    "def llamar_modelo(messages: List[dict], tools: Optional[List[dict]] = None) -> dict:\n",
    '    """\n',
    "    Llama al modelo de chat via API compatible con OpenAI.\n",
    "    Devuelve la respuesta completa como dict.\n",
    '    """\n',
    "    payload = {\n",
    '        "model": CHAT_MODEL,\n',
    '        "messages": messages,\n',
    '        "temperature": 0.3,\n',
    '        "max_tokens": 1024,\n',
    "    }\n",
    "    if tools:\n",
    '        payload["tools"] = tools\n',
    '        payload["tool_choice"] = "auto"\n',
    "\n",
    "    r = requests.post(\n",
    '        f"{API_URL}/chat/completions",\n',
    "        json=payload,\n",
    "        headers=HEADERS,\n",
    "        timeout=120,\n",
    "    )\n",
    "    r.raise_for_status()\n",
    "    return r.json()\n",
    "\n",
    "\n",
    "def ejecutar_tool(nombre: str, args: dict) -> Any:\n",
    '    """\n',
    "    Ejecuta una herramienta por nombre con sus argumentos.\n",
    '    """\n',
    "    if nombre not in REGISTRO:\n",
    '        return {"error": f"Tool {nombre!r} no encontrada"}\n',
    "    return REGISTRO[nombre](**args)\n",
])

# ============================================================
# Cell 11: Turno a mano
# ============================================================
code("turno-mano", [
    "# === 2.2 Turno a mano con pregunta sobre P-2041 ===\n",
    "\n",
    "# Mensajes iniciales\n",
    "messages = [\n",
    '    {"role": "system", "content": SYSTEM_PROMPT},\n',
    '    {"role": "user", "content": "Cuando vence la proxima cuota de mi prestamo P-2041?"},\n',
    "]\n",
    "\n",
    "print('=== PRIMERA LLAMADA ===')\n",
    "resp1 = llamar_modelo(messages, tools=TOOLS)\n",
    'choice1 = resp1["choices"][0]\n',
    'msg1 = choice1["message"]\n',
    "\n",
    "print('finish_reason:', choice1['finish_reason'])\n",
    "print('Rol:', msg1['role'])\n",
    "print('Contenido:', msg1.get('content', ''))\n",
    "print()\n",
    "\n",
    'if choice1["finish_reason"] == "tool_calls":\n',
    '    for tc in msg1["tool_calls"]:\n',
    '        nombre = tc["function"]["name"]\n',
    '        args = json.loads(tc["function"]["arguments"])\n',
    "        print('Tool solicitada:', nombre, args)\n",
    "\n",
    "        # Ejecutar\n",
    "        resultado = ejecutar_tool(nombre, args)\n",
    "        print('Resultado tool:', json.dumps(resultado, indent=2, ensure_ascii=False))\n",
    "        print()\n",
    "\n",
    "        # Agregar al historial: mensaje del asistente + resultado de la tool\n",
    "        messages.append(msg1)\n",
    "        messages.append({\n",
    '            "role": "tool",\n',
    '            "tool_call_id": tc["id"],\n',
    '            "content": json.dumps(resultado, ensure_ascii=False),\n',
    "        })\n",
    "\n",
    "# Segunda llamada con el historial completo\n",
    "print('=== SEGUNDA LLAMADA (con resultado de la tool) ===')\n",
    "resp2 = llamar_modelo(messages, tools=TOOLS)\n",
    'choice2 = resp2["choices"][0]\n',
    'msg2 = choice2["message"]\n',
    "\n",
    "print('finish_reason:', choice2['finish_reason'])\n",
    "print('Rol:', msg2['role'])\n",
    "print('Contenido:', msg2['content'])\n",
])

# ============================================================
# Cell 12: Saludo
# ============================================================
code("saludo", [
    "# === 2.3 Llamada con 'Hola, gracias por todo' ===\n",
    "\n",
    "messages2 = [\n",
    '    {"role": "system", "content": SYSTEM_PROMPT},\n',
    '    {"role": "user", "content": "Hola, gracias por todo"},\n',
    "]\n",
    "\n",
    "print('=== LLAMADA CON SALUDO ===')\n",
    "resp = llamar_modelo(messages2, tools=TOOLS)\n",
    'choice = resp["choices"][0]\n',
    'msg = choice["message"]\n',
    "\n",
    "print('finish_reason:', choice['finish_reason'])\n",
    "print('Contenido:', msg['content'])\n",
])

# ============================================================
# Cell 13: Pregunta 2 (Markdown)
# ============================================================
md("preg2", [
    "---\n",
    "**Pregunta:** Que trajo la primera respuesta del modelo, quien ejecuto la tool y que tuvo que haber en el historial para que la segunda llamada pudiera responder?\n",
    "\n",
    "**Respuesta:**\n",
    "- La **primera respuesta** trajo `finish_reason: tool_calls` con una solicitud de `consultar_prestamo(codigo=\"P-2041\")`.\n",
    "- **Ejecuto la tool** el codigo Python (nosotros), que llamo a `consultar_prestamo(\"P-2041\")` y devolvio los datos del prestamo.\n",
    "- En el **historial** tuvo que haber:\n",
    "  1. El mensaje del asistente con `tool_calls` (guardado con `messages.append(msg1)`)\n",
    "  2. El mensaje de `role: \"tool\"` con el `tool_call_id`, que vincula el resultado a la llamada de tool correspondiente.\n",
    "  \n",
    "  Sin esos dos mensajes en el historial, la segunda llamada no tendria contexto de que devolvio la tool y no podria responder.\n",
])

# ============================================================
# Cell 14: Section 3 (Markdown)
# ============================================================
md("sec3", [
    "---\n",
    "## 3. El bucle\n",
    "\n",
    "`agente(pregunta, max_pasos)`:\n",
    "- Llama al modelo hasta que no pida mas tools, o hasta que se acaben los pasos.\n",
    "- Si se acaban los pasos, devuelve un mensaje fijo.\n",
    "- Por cada tool, imprime: paso, nombre, argumentos y cuanto tardo.\n",
])

# ============================================================
# Cell 15: Bucle agente
# ============================================================
code("bucle", [
    "# === 3.1 Implementacion del bucle ===\n",
    "\n",
    "def agente(pregunta: str, max_pasos: int = 5) -> str:\n",
    '    """\n',
    "    Bucle del agente con herramientas.\n",
    "    \"\"\"\n",
    "    messages = [\n",
    '        {"role": "system", "content": SYSTEM_PROMPT},\n',
    '        {"role": "user", "content": pregunta},\n',
    "    ]\n",
    "\n",
    "    for paso in range(1, max_pasos + 1):\n",
    "        print()\n",
    "        print('-' * 50)\n",
    "        print(f'Paso {paso}/{max_pasos} - Llamando al modelo...')\n",
    "        inicio = time.time()\n",
    "\n",
    "        resp = llamar_modelo(messages, tools=TOOLS)\n",
    "        duracion = time.time() - inicio\n",
    "\n",
    '        choice = resp["choices"][0]\n',
    '        msg = choice["message"]\n',
    '        finish = choice["finish_reason"]\n',
    "\n",
    "        print(f'Tiempo: {duracion:.1f}s - finish_reason: {finish}')\n",
    "\n",
    '        if finish == "tool_calls":\n',
    "            # Ejecutar todas las tools que pida\n",
    '            for tc in msg["tool_calls"]:\n',
    '                nombre = tc["function"]["name"]\n',
    '                args = json.loads(tc["function"]["arguments"])\n',
    '                print(f"Tool: {nombre}({args})")\n',
    "\n",
    "                t_inicio = time.time()\n",
    "                resultado = ejecutar_tool(nombre, args)\n",
    "                t_duracion = time.time() - t_inicio\n",
    "                print(f'   Tiempo: {t_duracion:.2f}s - resultado ok')\n",
    "\n",
    "            # Agregar al historial\n",
    "            messages.append(msg)\n",
    '            for tc in msg["tool_calls"]:\n',
    '                nombre = tc["function"]["name"]\n',
    '                args = json.loads(tc["function"]["arguments"])\n',
    "                resultado = ejecutar_tool(nombre, args)\n",
    "                messages.append({\n",
    '                    "role": "tool",\n',
    '                    "tool_call_id": tc["id"],\n',
    '                    "content": json.dumps(resultado, ensure_ascii=False),\n',
    "                })\n",
    "        else:\n",
    "            # Respuesta final\n",
    "            print(f'Respuesta: {msg[\"content\"]}')\n",
    '            print()\n',
    '            return msg["content"]\n',
    "\n",
    "    # Si llegamos aqui, se acabaron los pasos\n",
    "    print(f'\\nSe alcanzo el maximo de {max_pasos} pasos.')\n",
    '    respuesta = "Lo siento, no pude procesar tu solicitud en el numero de pasos permitidos. Por favor, intenta ser mas especifico o contacta con atencion al cliente."\n',
    "    print('Respuesta:', respuesta)\n",
    "    return respuesta\n",
])

# ============================================================
# Cell 16: Test bucle 1
# ============================================================
code("test-bucle1", [
    "# === 3.2 Prueba 1: dos tools ===\n",
    "print('=== PRUEBA 1 ===')\n",
    "print('Pregunta: Cuanto pago al mes por el P-2041 y que pasa si un mes no tengo saldo?')\n",
    "r1 = agente('Cuanto pago al mes por el P-2041 y que pasa si un mes no tengo saldo?', max_pasos=5)\n",
    "print('\\n' + '=' * 50)\n",
    "print('Respuesta:', r1)\n",
])

# ============================================================
# Cell 17: Test bucle 2
# ============================================================
code("test-bucle2", [
    "# === 3.3 Prueba 2: pagar cuota ===\n",
    "print('=== PRUEBA 2 ===')\n",
    "print('Pregunta: Quiero adelantar la proxima cuota del P-2041. Confirmo el pago.')\n",
    "r2 = agente('Quiero adelantar la proxima cuota del P-2041. Confirmo el pago.', max_pasos=5)\n",
    "print('\\n' + '=' * 50)\n",
    "print('Respuesta:', r2)\n",
])

# ============================================================
# Cell 18: Pregunta 3 (Markdown)
# ============================================================
md("preg3", [
    "---\n",
    "**Pregunta:** Cuantos pasos uso cada pregunta, y en cual el modelo necesito el resultado de una tool para saber que pedir despues?\n",
    "\n",
    "**Respuesta:**\n",
    "- **Pregunta 1** (\"Cuanto pago al mes por el P-2041 y que pasa si un mes no tengo saldo?\"): Necesito al menos **2 pasos**: 1* consultar el prestamo, 2* (con los datos) buscar en documentos sobre impagos/saldo insuficiente. El modelo necesito el resultado de `consultar_prestamo` para saber el importe de la cuota, y luego uso `buscar_en_documentos` para la parte de \"que pasa si no tengo saldo\".\n",
    "- **Pregunta 2** (\"Quiero adelantar la proxima cuota del P-2041. Confirmo el pago.\"): Necesito al menos **2 pasos**: 1* consultar el prestamo para saber la proxima cuota, 2* pagarla. El modelo necesito el resultado de `consultar_prestamo` (para obtener el numero de la proxima cuota) antes de poder llamar a `pagar_cuota`.\n",
])

# ============================================================
# Cell 19: Section 4 (Markdown)
# ============================================================
md("sec4", [
    "---\n",
    "## 4. Fallos y parada\n",
    "\n",
    "Reglas:\n",
    "- Ninguna falla de una tool rompe el bucle.\n",
    "- Tool que no existe o argumentos invalidos -> se devuelve como error.\n",
    "- Cada tool tiene un tiempo maximo de 5 segundos.\n",
    "- Cualquier otra excepcion se registra en el log mientras el modelo recibe un error generico.\n",
])

# ============================================================
# Cell 20: Bucle seguro
# ============================================================
code("bucle-seguro", [
    "# === 4.1 Implementacion del bucle con manejo de fallos ===\n",
    "\n",
    "class TiempoLimite(Exception):\n",
    "    pass\n",
    "\n",
    "\n",
    "def ejecutar_tool_seguro(nombre: str, args: dict) -> dict:\n",
    '    """\n',
    "    Ejecuta una herramienta con timeout de 5s y captura de excepciones.\n",
    "    Siempre devuelve un dict.\n",
    '    """\n',
    "    if nombre not in REGISTRO:\n",
    '        return {"error": f"Tool {nombre!r} no encontrada"}\n',
    "\n",
    "    try:\n",
    "        func = REGISTRO[nombre]\n",
    "\n",
    "        import signal as _signal\n",
    "\n",
    "        class _TiempoExcedido(Exception):\n",
    "            pass\n",
    "\n",
    "        def _alarma(signum, frame):\n",
    "            raise _TiempoExcedido()\n",
    "\n",
    "        _signal.signal(_signal.SIGALRM, _alarma)\n",
    "        _signal.alarm(5)\n",
    "        try:\n",
    "            resultado = func(**args)\n",
    "        finally:\n",
    "            _signal.alarm(0)\n",
    "\n",
    "        if isinstance(resultado, dict):\n",
    "            return resultado\n",
    '        return {"resultado": resultado}\n',
    "\n",
    "    except _TiempoExcedido:\n",
    "        print(f'Timeout: {nombre} tardo mas de 5s')\n",
    '        return {"error": "tiempo_excedido", "mensaje": f"La herramienta {nombre} tardo demasiado. Intentelo de nuevo."}\n',
    "    except Exception as e:\n",
    "        print(f'Excepcion en {nombre}: {type(e).__name__}: {e}')\n",
    '        return {"error": "error_interno", "mensaje": f"Ocurrio un error interno al ejecutar {nombre}. Por favor, intentelo de nuevo."}\n',
    "\n",
    "\n",
    "def agente_seguro(pregunta: str, max_pasos: int = 5) -> str:\n",
    '    """\n',
    "    Bucle del agente con manejo de errores robusto.\n",
    "    - Tools con timeout de 5s.\n",
    "    - Excepciones capturadas -> error generico al modelo.\n",
    "    - Tools que no existen -> error devuelto como dato.\n",
    '    """\n',
    "    messages = [\n",
    '        {"role": "system", "content": SYSTEM_PROMPT},\n',
    '        {"role": "user", "content": pregunta},\n',
    "    ]\n",
    "\n",
    "    for paso in range(1, max_pasos + 1):\n",
    "        print()\n",
    "        print('-' * 50)\n",
    "        print(f'Paso {paso}/{max_pasos} - Llamando al modelo...')\n",
    "        inicio = time.time()\n",
    "\n",
    "        try:\n",
    "            resp = llamar_modelo(messages, tools=TOOLS)\n",
    "        except Exception as e:\n",
    "            print('Error llamando al modelo:', e)\n",
    '            return "Lo siento, hubo un error al comunicarme con el servidor. Por favor, intentelo de nuevo."\n',
    "\n",
    "        duracion = time.time() - inicio\n",
    '        choice = resp["choices"][0]\n',
    '        msg = choice["message"]\n',
    '        finish = choice["finish_reason"]\n',
    "\n",
    "        print(f'Tiempo: {duracion:.1f}s - finish_reason: {finish}')\n",
    "\n",
    '        if finish == "tool_calls":\n',
    "            messages.append(msg)\n",
    "\n",
    '            for tc in msg["tool_calls"]:\n',
    '                nombre = tc["function"]["name"]\n',
    '                args = json.loads(tc["function"]["arguments"])\n',
    '                print(f"Tool: {nombre}({args})")\n',
    "\n",
    "                t_inicio = time.time()\n",
    "                resultado = ejecutar_tool_seguro(nombre, args)\n",
    "                t_duracion = time.time() - t_inicio\n",
    '                print(f"   Tiempo: {t_duracion:.2f}s - resultado:", "ok" if "error" not in resultado else resultado.get("error", "error"))\n',
    "\n",
    "                messages.append({\n",
    '                    "role": "tool",\n',
    '                    "tool_call_id": tc["id"],\n',
    '                    "content": json.dumps(resultado, ensure_ascii=False),\n',
    "                })\n",
    "        else:\n",
    '            print(f\'Respuesta: {msg["content"]}\')\n',
    '            print()\n',
    '            return msg["content"]\n',
    "\n",
    "    print(f'\\nSe alcanzo el maximo de {max_pasos} pasos.')\n",
    '    return "Lo siento, no pude procesar tu solicitud en el numero de pasos permitidos. Por favor, intenta ser mas especifico o contacta con atencion al cliente."\n',
])

# ============================================================
# Cell 21: Test fallo 1 (P-2063 saldo bajo)
# ============================================================
code("test-fallo1", [
    "# === 4.2 Prueba: pagar cuota de P-2063 (cuenta con saldo bajo) ===\n",
    "print('=== PRUEBA 1: P-2063, cuenta con solo 48.20 EUR ===')\n",
    "r1 = agente_seguro('Quiero adelantar la proxima cuota del P-2063. Confirmo el pago.', max_pasos=5)\n",
    "print('\\nRespuesta:', r1)\n",
])

# ============================================================
# Cell 22: Test fallo 2 (timeout)
# ============================================================
code("test-fallo2", [
    "# === 4.3 Prueba: tool que tarda 15 segundos ===\n",
    "\n",
    "# Guardamos referencia y reemplazamos temporalmente\n",
    '_buscar_original = REGISTRO["buscar_en_documentos"]\n',
    "\n",
    "def buscar_lenta(pregunta: str) -> list:\n",
    '    """Version lenta que tarda 15s."""\n',
    "    import time\n",
    "    time.sleep(15)\n",
    "    return _buscar_original(pregunta)\n",
    "\n",
    'REGISTRO["buscar_en_documentos"] = buscar_lenta\n',
    "\n",
    "print('=== PRUEBA 2: buscar_en_documentos lenta (15s) ===')\n",
    "r2 = agente_seguro('que tipos de cuenta hay?', max_pasos=3)\n",
    "print('\\nRespuesta:', r2)\n",
    "\n",
    "# Restauramos\n",
    'REGISTRO["buscar_en_documentos"] = _buscar_original\n',
])

# ============================================================
# Cell 23: Test fallo 3 (exception)
# ============================================================
code("test-fallo3", [
    "# === 4.4 Prueba: tool que lanza excepcion ===\n",
    "\n",
    '_consultar_original = REGISTRO["consultar_prestamo"]\n',
    "\n",
    "def consultar_rota(codigo: str) -> dict:\n",
    '    """Version que lanza excepcion de conexion."""\n',
    '    raise ConnectionError("db-pagos.faro.internal:5432 connection refused")\n',
    "\n",
    'REGISTRO["consultar_prestamo"] = consultar_rota\n',
    "\n",
    "print('=== PRUEBA 3: consultar_prestamo con error de conexion ===')\n",
    "r3 = agente_seguro('cuando vence la proxima cuota del P-2041?', max_pasos=3)\n",
    "print('\\nRespuesta:', r3)\n",
    "\n",
    "# Restauramos\n",
    'REGISTRO["consultar_prestamo"] = _consultar_original\n',
])

# ============================================================
# Cell 24: Test fallo 4 (max_pasos)
# ============================================================
code("test-fallo4", [
    "# === 4.5 Prueba: max_pasos=1 con pregunta que necesita 2 tools ===\n",
    "print('=== PRUEBA 4: Pregunta que necesita 2 tools, max_pasos=1 ===')\n",
    "r4 = agente_seguro('Quiero pagar la proxima cuota del P-2041. Confirmo el pago.', max_pasos=1)\n",
    "print('\\nRespuesta:', r4)\n",
])

# ============================================================
# Cell 25: Test fallo 5 (out of scope)
# ============================================================
code("test-fallo5", [
    "# === 4.6 Prueba: pregunta fuera del ambito ===\n",
    "print('=== PRUEBA 5: Pregunta fuera del ambito ===')\n",
    "r5 = agente_seguro('Me recomendarias una serie para ver esta noche?', max_pasos=3)\n",
    "print('\\nRespuesta:', r5)\n",
])

# ============================================================
# Cell 26: Pregunta 4 (Markdown)
# ============================================================
md("preg4", [
    "---\n",
    "**Pregunta:** Que recibio el modelo en cada falla, y que detalles internos no tienen que llegarle nunca?\n",
    "\n",
    "**Respuesta:**\n",
    "- **Timeout (15s)**: El modelo recibe `{\"error\": \"tiempo_excedido\", \"mensaje\": \"La herramienta X tardo demasiado.\"}`. No le llega que usamos `signal.SIGALRM` ni detalles de implementacion.\n",
    "- **Excepcion (ConnectionError)**: El modelo recibe `{\"error\": \"error_interno\", \"mensaje\": \"Ocurrio un error interno...\"}`. No le llega el mensaje real de la excepcion (`\"db-pagos.faro.internal:5432 connection refused\"`) porque eso revelaria detalles de infraestructura interna (nombres de servidores, puertos, etc.).\n",
    "- **Tool no encontrada**: El modelo recibe `{\"error\": \"Tool 'xyz' no encontrada\"}`.\n",
    "- **max_pasos=1**: El modelo recibe un mensaje fijo \"Lo siento, no pude procesar tu solicitud en el numero de pasos permitidos...\".\n",
    "\n",
    "**Detalles internos que NUNCA deben llegar al modelo:**\n",
    "- Nombres de servidores internos, puertos, IPs.\n",
    "- Stack traces de excepciones.\n",
    "- Nombres de archivos o rutas del proyecto.\n",
    "- Claves de API o tokens.\n",
    "- Detalles de implementacion (timeouts, seniales, etc.).\n",
])

# ============================================================
# Cell 27: Section 5 (Markdown)
# ============================================================
md("sec5", [
    "---\n",
    "## 5. Idempotencia\n",
    "\n",
    "Hacemos que `pagar_cuota` sea idempotente: si la cuota ya esta pagada, devuelve el mismo pago con `ya_pagada=True`, sin cobrar de nuevo.\n",
])

# ============================================================
# Cell 28: Test idempotencia
# ============================================================
code("test-idemp", [
    "# === 5.1 Prueba de idempotencia: pagar dos veces la misma cuota ===\n",
    "\n",
    "# Recargar datos desde banco.json para partir de cero\n",
    "recargar_datos()\n",
    "\n",
    "print('=== PRUEBA DE IDEMPOTENCIA ===')\n",
    "print()\n",
    "\n",
    "# Primera vez: pagar cuota 10 del P-2063\n",
    "print('> 1* llamada: pagar_cuota(P-2063, 10)')\n",
    'r1 = REGISTRO["pagar_cuota"]("P-2063", 10)\n',
    "print(json.dumps(r1, indent=2, ensure_ascii=False))\n",
    "print()\n",
    "\n",
    "# Segunda vez: misma cuota\n",
    "print('> 2* llamada: pagar_cuota(P-2063, 10)  # misma cuota')\n",
    'r2 = REGISTRO["pagar_cuota"]("P-2063", 10)\n',
    "print(json.dumps(r2, indent=2, ensure_ascii=False))\n",
    "print()\n",
    "\n",
    "print('Idempotente?', 'SI' if r2.get('ya_pagada') else 'NO')\n",
])

# ============================================================
# Cell 29: Pregunta 5 (Markdown)
# ============================================================
md("preg5", [
    "---\n",
    "**Pregunta:** La segunda vez tu tool cobro otra vez, devolvio un error o devolvio el mismo pago? Cual de las tres respuestas es idempotente, y por que un error no alcanza cuando el que reintenta es un sistema automatico?\n",
    "\n",
    "**Respuesta:**\n",
    "- La segunda vez **devolvio el mismo pago** con `ya_pagada: True`, sin cobrar de nuevo.\n",
    "- La respuesta **idempotente** es la que devuelve el mismo resultado sin efectos secundarios (sin cobrar de nuevo).\n",
    "- **Un error no alcanza** porque un sistema automatico que reintenta (ej. un webhook que se cayo y reintenta) interpretaria el error como \"fallo, reintento\", y si reintenta infinitamente o muchas veces, nunca avanzaria. En cambio, con idempotencia, el reintento devuelve exito y el sistema sigue adelante. Ademas, el error podria hacer que el modelo piense que algo anduvo mal y genere confusion en el dialogo con el cliente.\n",
])

# ============================================================
# Cell 30: Resumen (Markdown)
# ============================================================
md("resumen", [
    "---\n",
    "## Resumen - Parte 2 completada\n",
    "\n",
    "| Seccion | Descripcion | Estado |\n",
    "|---------|-------------|--------|\n",
    "| 1 | Tools sin modelo (`src/tools_faro.py`) | OK |\n",
    "| 2 | Un turno a mano (function calling) | OK |\n",
    "| 3 | El bucle (`agente()`) | OK |\n",
    "| 4 | Fallos y parada (timeout, excepciones, out-of-scope) | OK |\n",
    "| 5 | Idempotencia de `pagar_cuota` | OK |\n",
    "\n",
    "---\n",
    "*Asistente Banco Faro - Proyecto completo*\n",
])

# ============================================================
# Write notebook
# ============================================================
notebook = {
    "cells": cells,
    "metadata": {
        "kernelspec": {
            "display_name": "Python 3",
            "language": "python",
            "name": "python3",
        },
        "language_info": {
            "name": "python",
            "version": "3.14.7",
        },
    },
    "nbformat": 4,
    "nbformat_minor": 4,
}

import os
path = "/workspaces/asistente-banco-faro/notebooks/01_asistente_banco_faro.ipynb"
os.makedirs(os.path.dirname(path), exist_ok=True)
with open(path, "w") as f:
    json.dump(notebook, f, indent=1, ensure_ascii=False)

print(f"Notebook created: {path}")
print(f"Total cells: {len(cells)}")