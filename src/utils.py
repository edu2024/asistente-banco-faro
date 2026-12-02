"""Utilidades del Asistente Banco Faro."""

import os
from pathlib import Path
from dotenv import load_dotenv
from sqlalchemy import create_engine
import pandas as pd

# Cargar variables de entorno
load_dotenv()

# Rutas del proyecto
RAIZ = Path(__file__).resolve().parent.parent
DATA_DIR = RAIZ / "data"
MODELS_DIR = RAIZ / "models"


def db_connect():
    """Conecta a la base de datos usando DATABASE_URL del .env."""
    engine = create_engine(os.getenv("DATABASE_URL"))
    engine.connect()
    return engine


def cargar_datos(nombre: str, ruta: Path | None = None) -> pd.DataFrame:
    """Carga un CSV o JSON desde data/raw/ o data/new/."""
    if ruta is None:
        ruta = DATA_DIR / "raw"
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