"""
checkpointer.py — Checkpointer SQLite durable para la Parte 3.

Provee un mecanismo de checkpointing que persiste el estado del grafo
en SQLite usando thread_ids namespaced por ticket_id y departamento.

thread_id se construye como:
  rfp-{ticket_id}            → para estado global del ticket
  rfp-{ticket_id}:{department} → para estado por departamento (branches)

Esto permite:
  - Recuperar estado tras reinicio del proceso.
  - Ejecutar concurrentemente múltiples tickets sin colisión.
  - Reanudar desde el punto exacto de interrupción.
"""

from __future__ import annotations

import json
import logging
import sqlite3
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

from data.pipelines.rfp_produce.models import ProduceState

logger = logging.getLogger(__name__)

# ── Default path ──────────────────────────────
# Se puede sobreescribir vía env PRODUCE_CHECKPOINTER_DB_PATH
_DEFAULT_DB_DIR = Path(__file__).resolve().parent.parent.parent.parent / "db"
_DEFAULT_DB_PATH = str(_DEFAULT_DB_DIR / "produce_checkpoints.sqlite")


class ProduceCheckpointer:
    """Checkpointer SQLite durable para el estado de la Parte 3.

    Tabla: produce_checkpoints
      thread_id   TEXT PRIMARY KEY  — rfp-{ticket_id} o rfp-{ticket_id}:{dept}
      state_json  TEXT              — Estado serializado como JSON
      updated_at  TEXT              — Timestamp ISO de última actualización

    Uso:
        cp = ProduceCheckpointer()
        cp.save("rfp-HC-ABC123", state)
        loaded = cp.load("rfp-HC-ABC123")
        cp.delete("rfp-HC-ABC123")
    """

    _local = threading.local()

    def __init__(self, db_path: str | None = None) -> None:
        self.db_path = db_path or _DEFAULT_DB_PATH

    def _get_connection(self) -> sqlite3.Connection:
        """Obtiene conexión SQLite thread-local."""
        if not hasattr(self._local, "conn") or self._local.conn is None:
            db_dir = Path(self.db_path).parent
            db_dir.mkdir(parents=True, exist_ok=True)
            conn = sqlite3.connect(self.db_path, check_same_thread=False)
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA journal_mode=WAL")
            conn.execute("PRAGMA busy_timeout=5000")
            self._init_table(conn)
            self._local.conn = conn
        return self._local.conn

    def _init_table(self, conn: sqlite3.Connection) -> None:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS produce_checkpoints (
                thread_id   TEXT PRIMARY KEY,
                state_json  TEXT NOT NULL,
                updated_at  TEXT NOT NULL
            )
        """)
        conn.commit()

    # ── Métodos principales ────────────────────

    def save(self, thread_id: str, state: ProduceState) -> None:
        """Persiste el estado en SQLite."""
        conn = self._get_connection()
        now = datetime.now(timezone.utc).isoformat()
        state_json = json.dumps(state.to_dict(), ensure_ascii=False)

        conn.execute(
            """INSERT INTO produce_checkpoints (thread_id, state_json, updated_at)
               VALUES (?, ?, ?)
               ON CONFLICT(thread_id) DO UPDATE SET
                   state_json = excluded.state_json,
                   updated_at = excluded.updated_at""",
            (thread_id, state_json, now),
        )
        conn.commit()
        logger.debug("Checkpoint saved thread_id=%s", thread_id)

    def load(self, thread_id: str) -> ProduceState | None:
        """Carga el estado desde SQLite. Retorna None si no existe."""
        conn = self._get_connection()
        row = conn.execute(
            "SELECT state_json FROM produce_checkpoints WHERE thread_id = ?",
            (thread_id,),
        ).fetchone()

        if row is None:
            logger.debug("Checkpoint not found thread_id=%s", thread_id)
            return None

        data = json.loads(row["state_json"])
        return ProduceState(**data)

    def delete(self, thread_id: str) -> None:
        """Elimina un checkpoint."""
        conn = self._get_connection()
        conn.execute(
            "DELETE FROM produce_checkpoints WHERE thread_id = ?",
            (thread_id,),
        )
        conn.commit()
        logger.debug("Checkpoint deleted thread_id=%s", thread_id)

    def list_tickets(self) -> list[str]:
        """Lista todos los ticket_ids que tienen checkpoint (global)."""
        conn = self._get_connection()
        rows = conn.execute(
            "SELECT DISTINCT thread_id FROM produce_checkpoints "
            "WHERE thread_id NOT LIKE '%:%'"
        ).fetchall()
        return [r["thread_id"] for r in rows]

    def list_branches(self, ticket_id: str) -> list[str]:
        """Lista los branches (thread_ids con :department) para un ticket."""
        conn = self._get_connection()
        rows = conn.execute(
            "SELECT thread_id FROM produce_checkpoints "
            "WHERE thread_id LIKE ?",
            (f"rfp-{ticket_id}:%",),
        ).fetchall()
        return [r["thread_id"] for r in rows]

    def close(self) -> None:
        """Cierra la conexión SQLite."""
        if hasattr(self._local, "conn") and self._local.conn:
            self._local.conn.close()
            self._local.conn = None

    # ── Helpers de thread_id ───────────────────

    @staticmethod
    def global_thread_id(ticket_id: str) -> str:
        """Construye el thread_id global para un ticket."""
        return f"rfp-{ticket_id}"

    @staticmethod
    def branch_thread_id(ticket_id: str, department: str) -> str:
        """Construye el thread_id para un branch departamental."""
        return f"rfp-{ticket_id}:{department}"


# ── Singleton para uso en la aplicación ────────

_default_checkpointer: ProduceCheckpointer | None = None
_lock = threading.Lock()


def get_checkpointer(db_path: str | None = None) -> ProduceCheckpointer:
    """Obtiene (o crea) el checkpointer singleton."""
    global _default_checkpointer
    if _default_checkpointer is None:
        with _lock:
            if _default_checkpointer is None:
                _default_checkpointer = ProduceCheckpointer(db_path=db_path)
    return _default_checkpointer