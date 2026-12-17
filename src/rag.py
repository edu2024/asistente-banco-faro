"""
Parte 1 · Pipeline RAG del Asistente Banco Faro.

Usa LangChain text-splitters para chunking y Qdrant (modo local)
como vector store. Sin LangGraph, sin frameworks de agentes.

Uso desde terminal:
    python src/rag.py "¿qué tipos de cuenta hay?"
    python src/rag.py --reconstruir
"""

import argparse
import os
import sys
from pathlib import Path
from typing import List, Dict, Optional

import requests
from dotenv import load_dotenv
from langchain_text_splitters import (
    MarkdownHeaderTextSplitter,
    RecursiveCharacterTextSplitter,
)
from qdrant_client import QdrantClient
from qdrant_client.http import models as qrest

load_dotenv()

# ── Config ────────────────────────────────────

API_URL = os.getenv("LLM_API_URL", "https://llm.4geeks.ai")
API_KEY = os.getenv("LLM_API_KEY", "")
EMBEDDING_MODEL = os.getenv(
    "EMBEDDING_MODEL",
    "madrid-spain/openrouter/perplexity/pplx-embed-v1-0.6b",
)
CHAT_MODEL = os.getenv(
    "LLM_MODEL",
    "madrid-spain/openrouter/deepseek/deepseek-v4-flash",
)
RAIZ = Path(__file__).resolve().parent.parent
DOCS_DIR = RAIZ / "data" / "raw" / "docs"
QDRANT_DIR = RAIZ / "models" / "qdrant"
COLECCION = "banco_faro"
DIM = 1024  # dimensión del modelo de embeddings
UMBRAL_MINIMO = 0.30  # umbral por defecto para buscar()


# ── Helpers API ───────────────────────────────

def _headers() -> dict:
    return {"Authorization": f"Bearer {API_KEY}", "Content-Type": "application/json"}


def obtener_embedding(texto: str) -> List[float]:
    """Obtiene el embedding de un texto vía API."""
    payload = {"model": EMBEDDING_MODEL, "input": texto}
    try:
        r = requests.post(f"{API_URL}/embeddings", json=payload, headers=_headers(), timeout=60)
        r.raise_for_status()
        return r.json()["data"][0]["embedding"]
    except Exception as e:
        print(f"⚠️  Error obteniendo embedding: {e}", file=sys.stderr)
        return [0.0] * DIM


def obtener_embeddings_batch(textos: List[str]) -> List[List[float]]:
    """Obtiene embeddings de múltiples textos en un solo request."""
    payload = {"model": EMBEDDING_MODEL, "input": textos}
    try:
        r = requests.post(f"{API_URL}/embeddings", json=payload, headers=_headers(), timeout=120)
        r.raise_for_status()
        data = r.json()["data"]
        data.sort(key=lambda x: x["index"])
        return [d["embedding"] for d in data]
    except Exception as e:
        print(f"⚠️  Error en batch embedding: {e}", file=sys.stderr)
        return [[0.0] * DIM for _ in textos]


def chat_completion(messages: List[dict]) -> str:
    """Llama al modelo de chat vía API."""
    payload = {
        "model": CHAT_MODEL,
        "messages": messages,
        "temperature": 0.3,
        "max_tokens": 1024,
    }
    try:
        r = requests.post(f"{API_URL}/chat/completions", json=payload, headers=_headers(), timeout=120)
        r.raise_for_status()
        return r.json()["choices"][0]["message"]["content"].strip()
    except Exception as e:
        print(f"⚠️  Error en chat: {e}", file=sys.stderr)
        return "Lo siento, hubo un error al procesar tu consulta."


# ── 1. Cargar documentos ─────────────────────

def _detectar_idioma(nombre_archivo: str) -> str:
    """Detecta el idioma del documento por su nombre."""
    if nombre_archivo == "international-clients.md":
        return "en"
    return "es"


def cargar_docs(ruta: Path) -> List[Dict[str, str]]:
    """
    Carga todos los .md del directorio.
    Devuelve lista de dicts con: fuente, texto, idioma.
    """
    docs = []
    if not ruta.exists():
        print(f"⚠️  No existe el directorio: {ruta}", file=sys.stderr)
        return docs
    for f in sorted(ruta.glob("*.md")):
        texto = f.read_text(encoding="utf-8").strip()
        if texto:
            docs.append({
                "fuente": f.name,
                "texto": texto,
                "idioma": _detectar_idioma(f.name),
            })
    print(f"📄 {len(docs)} docs cargados desde {ruta}")
    return docs


# ── 2. Chunking con LangChain ─────────────────

def chunk_docs(docs: List[Dict]) -> List[Dict]:
    """
    Parte los documentos en chunks.

    - Para la mayoría de docs usa MarkdownHeaderTextSplitter: divide por ##.
    - aviso-fiestas.md no tiene títulos → RecursiveCharacterTextSplitter.

    Cada chunk lleva:
      - texto: contenido del fragmento
      - fuente: nombre del archivo
      - seccion: título de la sección ## (o '' si no aplica)
      - idioma: es / en
    """
    todos = []

    # Splitter para docs con estructura de títulos ##
    md_splitter = MarkdownHeaderTextSplitter(
        headers_to_split_on=[("##", "seccion")],
    )
    # Splitter de respaldo para docs sin títulos
    txt_splitter = RecursiveCharacterTextSplitter(
        chunk_size=500,
        chunk_overlap=80,
        separators=["\n\n", "\n", ". ", " "],
    )

    for doc in docs:
        fuente = doc["fuente"]
        idioma = doc["idioma"]

        if fuente == "aviso-fiestas.md":
            # Sin títulos: partimos con el splitter de texto
            fragmentos = txt_splitter.split_text(doc["texto"])
            for frag in fragmentos:
                todos.append({
                    "texto": frag,
                    "fuente": fuente,
                    "seccion": "",
                    "idioma": idioma,
                })
        else:
            # Con títulos ##: usamos MarkdownHeaderTextSplitter
            try:
                splits = md_splitter.split_text(doc["texto"])
            except Exception as e:
                print(f"⚠️  Error con MarkdownHeaderTextSplitter en {fuente}: {e}", file=sys.stderr)
                fragmentos = txt_splitter.split_text(doc["texto"])
                for frag in fragmentos:
                    todos.append({
                        "texto": frag,
                        "fuente": fuente,
                        "seccion": "",
                        "idioma": idioma,
                    })
                continue

            for split in splits:
                metadata = split.metadata if hasattr(split, 'metadata') else {}
                seccion = metadata.get("seccion", "")
                texto_chunk = split.page_content if hasattr(split, 'page_content') else str(split)

                # Si el chunk queda muy grande, lo sub-partimos
                if len(texto_chunk) > 600:
                    sub_frags = txt_splitter.split_text(texto_chunk)
                    for sf in sub_frags:
                        todos.append({
                            "texto": sf,
                            "fuente": fuente,
                            "seccion": seccion,
                            "idioma": idioma,
                        })
                else:
                    todos.append({
                        "texto": texto_chunk,
                        "fuente": fuente,
                        "seccion": seccion,
                        "idioma": idioma,
                    })

    print(f"🔪 → {len(todos)} chunks")
    return todos


# ── 3. Indexar en Qdrant (modo local) ─────────

def _crear_cliente() -> QdrantClient:
    """Crea o conecta un cliente Qdrant en modo local."""
    QDRANT_DIR.mkdir(parents=True, exist_ok=True)
    return QdrantClient(path=str(QDRANT_DIR))


def indexar_en_qdrant(chunks: List[Dict]) -> QdrantClient:
    """
    Indexa los chunks en Qdrant (modo local).
    La colección se almacena en models/qdrant/.
    """
    client = _crear_cliente()

    # (Re)crear colección
    if client.collection_exists(COLECCION):
        client.delete_collection(COLECCION)
    client.create_collection(
        collection_name=COLECCION,
        vectors_config=qrest.VectorParams(size=DIM, distance=qrest.Distance.COSINE),
    )

    # Generar embeddings por lotes e insertar
    textos = [c["texto"] for c in chunks]
    print(f"🔮 Generando {len(textos)} embeddings...")
    puntos = []
    batch_size = 10
    for i in range(0, len(textos), batch_size):
        batch_textos = textos[i : i + batch_size]
        embeds = obtener_embeddings_batch(batch_textos)
        for j, emb in enumerate(embeds):
            idx = i + j
            chunk = chunks[idx]
            payload = {
                "texto": chunk["texto"],
                "fuente": chunk["fuente"],
                "seccion": chunk["seccion"],
                "idioma": chunk["idioma"],
            }
            puntos.append(qrest.PointStruct(id=idx, vector=emb, payload=payload))
        print(f"   → {min(i + batch_size, len(textos))}/{len(textos)}")

    client.upsert(collection_name=COLECCION, points=puntos)
    print(f"✅ {len(puntos)} chunks indexados en Qdrant (local: {QDRANT_DIR})")
    return client


# ── 4. Buscar (función pública) ───────────────

_CLIENTE_GLOBAL: Optional[QdrantClient] = None


def _obtener_cliente() -> QdrantClient:
    """Obtiene o crea el cliente Qdrant global."""
    global _CLIENTE_GLOBAL
    if _CLIENTE_GLOBAL is None:
        if QDRANT_DIR.exists() and any(QDRANT_DIR.iterdir()):
            _CLIENTE_GLOBAL = _crear_cliente()
        else:
            print("⚠️  No hay índice. Ejecuta --reconstruir primero.", file=sys.stderr)
            _CLIENTE_GLOBAL = _crear_cliente()
    return _CLIENTE_GLOBAL


def buscar(
    pregunta: str,
    k: int = 3,
    idioma: Optional[str] = None,
    min_score: float = UMBRAL_MINIMO,
) -> List[Dict]:
    """
    Busca los k chunks más relevantes para la pregunta.

    Parámetros:
        pregunta: texto de la consulta.
        k: número de fragmentos a recuperar (default 3).
        idioma: filtrar por idioma ('es', 'en', o None para todos).
        min_score: umbral de similitud mínimo. Fragmentos por debajo se descartan.

    Devuelve lista de dicts con:
        - score: puntuación de similitud (0-1)
        - fuente: nombre del archivo
        - seccion: título de la sección
        - texto: contenido del fragmento
        - idioma: idioma del fragmento
    """
    client = _obtener_cliente()
    if not client:
        return []

    q_emb = obtener_embedding(pregunta)
    if not q_emb or all(v == 0.0 for v in q_emb):
        return []

    # Qdrant v1.20+ usa query_points en vez de search
    resultados = client.query_points(
        collection_name=COLECCION,
        query=q_emb,
        limit=k * 3,  # pedimos más para poder filtrar
        with_payload=True,
    )

    fragmentos = []
    for r in resultados.points:
        score = r.score
        if score < min_score:
            continue
        payload = r.payload
        if idioma and payload.get("idioma") != idioma:
            continue
        fragmentos.append({
            "score": score,
            "fuente": payload.get("fuente", ""),
            "seccion": payload.get("seccion", ""),
            "texto": payload.get("texto", ""),
            "idioma": payload.get("idioma", ""),
        })
        if len(fragmentos) >= k:
            break

    return fragmentos


# ── 5. Responder (con modelo) ─────────────────

SYSTEM_PROMPT = (
    "Eres un asistente virtual de Banco Faro, un banco digital español.\n\n"
    "REGLAS:\n"
    "- Responde SOLO con la información de los documentos proporcionados.\n"
    "- Si no tienes información suficiente, di que no lo sabes.\n"
    "- Sé amable, profesional y claro.\n"
    "- Usa español de España.\n"
    "- No inventes comisiones, plazos o condiciones que no aparezcan en los documentos.\n"
    "- Si el usuario pregunta algo que no está en los documentos, sugiérele que contacte con atención al cliente."
)


def generar_respuesta(consulta: str, fragmentos: List[Dict]) -> str:
    """Genera una respuesta usando el modelo de chat con los fragmentos como contexto."""
    if not fragmentos:
        return no_lo_se()

    ctx_lines = []
    for f in fragmentos:
        fuente = f.get("fuente", "?")
        seccion = f.get("seccion", "")
        texto = f.get("texto", "")
        ref = f" ({fuente} › {seccion})" if seccion else f" ({fuente})"
        ctx_lines.append(f"---{ref}\n{texto}")

    ctx = "\n\n".join(ctx_lines)
    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {
            "role": "user",
            "content": (
                f"Contexto:\n{ctx}\n\n---\n\n"
                f"Consulta: {consulta}\n\n"
                f"Responde basándote SOLO en el contexto:"
            ),
        },
    ]
    return chat_completion(messages)


def no_lo_se() -> str:
    """Respuesta cuando no hay información suficiente."""
    return (
        "No lo sé. No he encontrado información suficiente en los documentos "
        "del banco para responder a tu pregunta. "
        "Si quieres, contacta con atención al cliente para más detalles."
    )


# ── 6. Pipeline completo ──────────────────────

def inicializar(forzar_reindexar: bool = False) -> QdrantClient:
    """
    Carga documentos, los chunkea y los indexa en Qdrant.
    Si ya existe el índice y forzar_reindexar=False, solo conecta.
    """
    global _CLIENTE_GLOBAL

    existe_indice = QDRANT_DIR.exists() and any(QDRANT_DIR.iterdir())

    if existe_indice and not forzar_reindexar:
        print("📂 Índice existente encontrado. Conectando...")
        _CLIENTE_GLOBAL = _crear_cliente()
        print(f"✅ Qdrant listo ({QDRANT_DIR})")
        return _CLIENTE_GLOBAL

    docs = cargar_docs(DOCS_DIR)
    if not docs:
        print("⚠️  No hay documentos para indexar.", file=sys.stderr)
        return None

    chunks = chunk_docs(docs)
    if not chunks:
        print("⚠️  No se generaron chunks.", file=sys.stderr)
        return None

    _CLIENTE_GLOBAL = indexar_en_qdrant(chunks)
    return _CLIENTE_GLOBAL


# ── 7. CLI ────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(
        description="Pipeline RAG del Asistente Banco Faro"
    )
    parser.add_argument(
        "pregunta",
        nargs="?",
        type=str,
        help="Consulta que quieres hacer al asistente",
    )
    parser.add_argument(
        "--reconstruir",
        action="store_true",
        help="Reconstruye el índice desde cero",
    )
    parser.add_argument(
        "-k",
        type=int,
        default=3,
        help="Número de fragmentos a recuperar (default: 3)",
    )
    parser.add_argument(
        "--min-score",
        type=float,
        default=UMBRAL_MINIMO,
        help=f"Umbral mínimo de similitud (default: {UMBRAL_MINIMO})",
    )

    args = parser.parse_args()

    # Modo reconstruir
    if args.reconstruir:
        inicializar(forzar_reindexar=True)
        print("✅ Índice reconstruido completamente.")
        return

    # Sin pregunta: mostrar ayuda
    if not args.pregunta:
        parser.print_help()
        return

    # Inicializar (si no hay índice, reconstruye automáticamente)
    if not (QDRANT_DIR.exists() and any(QDRANT_DIR.iterdir())):
        print("🔨 No hay índice. Reconstruyendo...")
        inicializar(forzar_reindexar=True)
    else:
        inicializar(forzar_reindexar=False)

    # Buscar
    fragmentos = buscar(
        args.pregunta,
        k=args.k,
        min_score=args.min_score,
    )

    if not fragmentos:
        print(f"\n{no_lo_se()}\n")
        return

    # Mostrar resultado
    print(f"\n{'='*55}")
    print(f"❓ {args.pregunta}")
    print(f"{'='*55}\n")

    for i, f in enumerate(fragmentos, 1):
        fuente = f.get("fuente", "?")
        seccion = f.get("seccion", "")
        score = f.get("score", 0.0)
        texto = f.get("texto", "")

        ref = f"{fuente} › {seccion}" if seccion else fuente
        print(f"─── Fragmento {i} (score: {score:.3f}) ───")
        print(f"📄 {ref}")
        print(f"{texto}")
        print()

    # Respuesta del modelo
    print(f"{'─'*55}")
    respuesta = generar_respuesta(args.pregunta, fragmentos)
    print(f"🤖 {respuesta}")
    print(f"{'─'*55}\n")


if __name__ == "__main__":
    main()