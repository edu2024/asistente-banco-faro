# NOTAS.md — Decisiones y explicaciones del proyecto

## Parte 1: Pipeline RAG (src/rag.py)

**Pregunta guía:** ¿Por qué es necesario separar el texto en fragmentos (chunks) antes de indexarlo? ¿Qué criterios usaste para elegir el tamaño y el solapamiento?

**Respuesta:**

Separar el texto en chunks es necesario porque:
1. **Límite de contexto del LLM**: los modelos tienen una ventana de contexto limitada. Si indexamos documentos enteros, al recuperarlos podríamos exceder ese límite al generar la respuesta.
2. **Precisión semántica**: un chunk pequeño y enfocado en un solo tema tiene más probabilidades de ser relevante para la consulta del usuario que un documento largo que mezcla varios temas. La similitud coseno entre el embedding de la consulta y el del chunk es más precisa.
3. **Recuperación granular**: permite devolver al LLM solo la porción del documento que realmente necesita para responder, mejorando la calidad de la respuesta.

**Criterios usados:**
- **Chunking principal**: `MarkdownHeaderTextSplitter` con `headers_to_split_on=[("##", "seccion")]` para la mayoría de documentos. Esto respeta la estructura de títulos `##` que tienen los archivos .md del banco, y cada chunk hereda el nombre de la sección como metadato.
- **Documento especial (`aviso-fiestas.md`)**: al no tener títulos `##`, se procesa con `RecursiveCharacterTextSplitter` con `chunk_size=500` y `chunk_overlap=80`.
- **Tamaño de chunk (500 caracteres)**: elegí 500 caracteres porque las secciones del banco con títulos `##` suelen tener uno o dos párrafos. 500 caracteres abarcan bien ese contenido sin ser demasiado largos.
- **Solapamiento (80 caracteres)**: ~16 % del chunk. Garantiza que ideas que quedan en el corte entre dos chunks no se pierdan.
- **Separadores**: `["\n\n", "\n", ". ", " "]` en el splitter de respaldo, priorizando saltos de párrafo para no cortar frases.
- **Sub-partición**: si un chunk de MarkdownHeaderTextSplitter supera 600 caracteres, se sub-parte con `RecursiveCharacterTextSplitter` para mantener tamaños manejables.

**Otras decisiones técnicas (Parte 1):**
- **Qdrant en modo local**: se almacena en `models/qdrant/` con `QdrantClient(path=...)`. No usa Docker ni modo in-memory. API v1.20 → `query_points()` en vez de `search()`.
- **Distancia coseno, dim 1024**: compatible con el modelo `pplx-embed-v1-0.6b`.
- **Umbral por defecto 0.30**: fragmentos por debajo se descartan como ruido.
- **Idioma**: detectado por nombre de archivo (`international-clients.md` → `en`, resto → `es`). `buscar()` permite filtrar por `idioma=`.


## Parte 2: Agente con herramientas (src/agente.ipynb)

**Pregunta guía:** ¿Qué ventajas tiene separar las herramientas del bucle principal del agente? ¿Cómo decidiste qué herramientas incluir?

**Respuesta:**

**Ventajas de separar herramientas del bucle principal:**
1. **Modularidad**: cada herramienta es una función independiente que se puede probar, modificar o extender sin tocar el bucle de control. Si añado una nueva funcionalidad (ej. bloquear tarjeta), solo creo la herramienta y la registro en el diccionario.
2. **Legibilidad**: el bucle principal (`procesar()`) se limita a interpretar la intención del usuario y delegar en la herramienta adecuada. No mezcla lógica de negocio con control de flujo.
3. **Mantenibilidad**: si cambia la lógica de un producto (ej. cómo se calcula una cuota), solo toco la herramienta específica. El bucle no se ve afectado.
4. **Extensibilidad**: añadir una nueva herramienta es tan simple como escribir una función y agregarla al diccionario `self.herramientas`. No hay que reestructurar nada.

**Criterios para elegir herramientas:**
- **Casos de uso reales del banco**: analicé los documentos para identificar qué preguntas hacen los clientes (saldo, préstamos, cuotas, tarjetas, transferencias).
- **Datos disponibles**: el JSON `banco.json` tiene clientes, cuentas y préstamos, así que incluí herramientas que los consultan (`consultar_saldo`, `info_prestamos`, `pagar_cuota`).
- **RAG como comodín**: para preguntas que requieren información de los documentos (comisiones, tipos de cuenta, etc.), la herramienta `preguntar_faq` usa el pipeline RAG.
- **Herramientas incluidas**:
  - `saludo` / `ayuda`: entrada y orientación al usuario.
  - `consultar_saldo`: consulta cuentas del banco.json.
  - `info_prestamos`: lista préstamos del cliente.
  - `pagar_cuota`: simula pago si hay saldo.
  - `info_producto`: pregunta al RAG sobre productos.
  - `preguntar_faq`: fallback RAG para cualquier consulta.