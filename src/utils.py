"""Utilidades del Asistente Banco Faro.

Incluye:
  - Conexión a base de datos
  - Carga de datos (CSV / JSON)
  - Carga de datos del banco (JSON con clientes, cuentas, préstamos)
  - Rutas del proyecto
"""

import json
import os
from pathlib import Path
from typing import Any, Dict, List

import pandas as pd
from dotenv import load_dotenv
from sqlalchemy import create_engine

# Cargar variables de entorno
load_dotenv()

# ── Rutas del proyecto ────────────────────────
RAIZ = Path(__file__).resolve().parent.parent
DATA_DIR = RAIZ / "data"
DATA_RAW = DATA_DIR / "raw"
DATA_INTERIM = DATA_DIR / "interim"
DATA_PROCESSED = DATA_DIR / "processed"
DATA_NEW = DATA_DIR / "new"
MODELS_DIR = RAIZ / "models"
SRC_DIR = RAIZ / "src"

# Ruta de los documentos del banco (data/raw/docs/)
DOCS_DIR = DATA_RAW / "docs"


# ── Base de datos ─────────────────────────────

def db_connect():
    """Conecta a la base de datos usando DATABASE_URL del .env."""
    url = os.getenv("DATABASE_URL")
    if not url:
        raise ValueError("DATABASE_URL no está configurada en el archivo .env")
    engine = create_engine(url)
    engine.connect()
    return engine


# ── Carga de archivos planos ──────────────────

def cargar_datos(nombre: str, ruta: Path | None = None) -> pd.DataFrame:
    """Carga un CSV o JSON desde data/raw/ o data/new/."""
    if ruta is None:
        ruta = DATA_RAW
    archivos = list(ruta.glob(f"{nombre}.*"))
    if not archivos:
        raise FileNotFoundError(f"No se encontró {nombre} en {ruta}")
    archivo = archivos[0]
    if archivo.suffix == ".csv":
        return pd.read_csv(archivo)
    elif archivo.suffix == ".json":
        return pd.read_json(archivo)
    else:
        raise ValueError(f"Formato no soportado: {archivo.suffix}")


# ── Carga de datos del banco (JSON) ───────────

def cargar_banco_json(ruta: Path | None = None) -> Dict[str, Any]:
    """
    Carga el archivo banco.json y devuelve su contenido como dict.
    El JSON contiene: clientes, cuentas, préstamos.
    """
    if ruta is None:
        ruta = DOCS_DIR.parent  # data/raw/
    archivo = ruta / "banco.json"
    if not archivo.exists():
        # Intentar en data/raw/ directamente
        archivo = DATA_RAW / "banco.json"
    if not archivo.exists():
        raise FileNotFoundError(f"No se encontró banco.json en {ruta} ni en {DATA_RAW}")

    with open(archivo, "r", encoding="utf-8") as f:
        data = json.load(f)
    print(f"📊 banco.json cargado: {len(data.get('clientes', []))} clientes, "
          f"{len(data.get('cuentas', []))} cuentas, "
          f"{len(data.get('prestamos', []))} préstamos")
    return data


def buscar_cliente_por_id(cliente_id: str) -> Dict[str, Any] | None:
    """Busca un cliente por su ID en banco.json."""
    data = cargar_banco_json()
    for c in data.get("clientes", []):
        if c["id"] == cliente_id:
            return c
    return None


def buscar_cuenta_por_iban(iban: str) -> Dict[str, Any] | None:
    """Busca una cuenta por IBAN en banco.json."""
    data = cargar_banco_json()
    for c in data.get("cuentas", []):
        if c["iban"] == iban:
            return c
    return None


def buscar_prestamos_cliente(cliente_id: str) -> List[Dict[str, Any]]:
    """Devuelve todos los préstamos de un cliente."""
    data = cargar_banco_json()
    return [p for p in data.get("prestamos", []) if p["cliente"] == cliente_id]


def buscar_prestamo_por_codigo(codigo: str) -> Dict[str, Any] | None:
    """Busca un préstamo por su código."""
    data = cargar_banco_json()
    for p in data.get("prestamos", []):
        if p["codigo"] == codigo:
            return p
    return None