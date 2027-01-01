"""
logging_config.py — Registro estructurado de invocaciones de herramientas.

Cada llamada a una herramienta debe generar una entrada de registro estructurada:

{
  "timestamp": "2026-07-07T12:00:00Z",
  "client_id": "agent-support-prod",
  "tool": "manage_incident_ticket",
  "input_summary": { "action": "get_status", "ticket_id": 482 },
  "result": "success",
  "duration_ms": 145
}
"""

from __future__ import annotations

import json
import logging
import time
from datetime import datetime, timezone
from typing import Any, Callable

# ── Logger ────────────────────────────────────

logger = logging.getLogger("mcp.company-tools")
logger.setLevel(logging.INFO)

# Handler para stdout (estructurado como JSON)
_handler = logging.StreamHandler()
_handler.setLevel(logging.INFO)

class JSONFormatter(logging.Formatter):
    """Formatea los logs como JSON en una línea."""

    def format(self, record: logging.LogRecord) -> str:
        log_entry = {
            "timestamp": datetime.fromtimestamp(record.created, tz=timezone.utc).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        # Añadir atributos extra si existen
        for key in ("client_id", "tool", "input_summary", "result", "duration_ms",
                     "error_code", "http_status"):
            val = getattr(record, key, None)
            if val is not None:
                log_entry[key] = val
        return json.dumps(log_entry, ensure_ascii=False)

_handler.setFormatter(JSONFormatter())
logger.addHandler(_handler)


# ── Decorador de registro de invocaciones ─────

def log_invocation(tool_name: str):
    """
    Decorador que registra cada invocación de herramienta con métricas.

    Uso:
        @log_invocation("manage_incident_ticket")
        async def mi_tool(...):
            ...
    """
    def decorator(func: Callable) -> Callable:
        async def wrapper(*args, **kwargs):
            t0 = time.time()
            client_id = kwargs.pop("_client_id", "unknown")
            try:
                result = await func(*args, **kwargs)
                duration = (time.time() - t0) * 1000
                logger.info(
                    "Tool invocation successful",
                    extra={
                        "client_id": client_id,
                        "tool": tool_name,
                        "input_summary": _build_summary(kwargs),
                        "result": "success",
                        "duration_ms": round(duration, 2),
                    },
                )
                return result
            except Exception as e:
                duration = (time.time() - t0) * 1000
                logger.info(
                    f"Tool invocation failed: {e}",
                    extra={
                        "client_id": client_id,
                        "tool": tool_name,
                        "input_summary": _build_summary(kwargs),
                        "result": "error",
                        "duration_ms": round(duration, 2),
                        "error_code": getattr(e, "error_code", "UNKNOWN_ERROR"),
                    },
                )
                raise
        return wrapper
    return decorator


def _build_summary(kwargs: dict) -> dict[str, Any]:
    """Construye un resumen seguro de los argumentos (sin datos sensibles)."""
    sensitive_keys = {"token", "password", "secret", "api_key"}
    summary = {}
    for k, v in kwargs.items():
        if k.startswith("_") or k in sensitive_keys:
            continue
        if isinstance(v, (str, int, float, bool)):
            summary[k] = v
        elif isinstance(v, dict):
            summary[k] = {sk: sv for sk, sv in v.items()
                          if not sk.startswith("_") and sk not in sensitive_keys}
        else:
            summary[k] = str(v)[:100]
    return summary


# ── Códigos de error ──────────────────────────

ERROR_CODES = {
    "AUTH_MISSING_TOKEN": {
        "code": "AUTH_MISSING_TOKEN",
        "http_status": 401,
        "message": "Token de acceso no proporcionado. Se requiere un token JWT válido.",
    },
    "AUTH_INVALID_TOKEN": {
        "code": "AUTH_INVALID_TOKEN",
        "http_status": 401,
        "message": "Token de acceso inválido o expirado. Verifique sus credenciales.",
    },
    "AUTH_INSUFFICIENT_SCOPES": {
        "code": "AUTH_INSUFFICIENT_SCOPES",
        "http_status": 403,
        "message": "El token no tiene los ámbitos necesarios para esta operación.",
    },
    "INVENTORY_WRITE_FORBIDDEN": {
        "code": "INVENTORY_WRITE_FORBIDDEN",
        "http_status": 403,
        "message": "Inventory tool is read-only. Write operations are not permitted on this MCP server.",
    },
    "VALIDATION_ERROR": {
        "code": "VALIDATION_ERROR",
        "http_status": 400,
        "message": "Error de validación en los parámetros de entrada.",
    },
    "NOT_FOUND": {
        "code": "NOT_FOUND",
        "http_status": 404,
        "message": "El recurso solicitado no fue encontrado.",
    },
    "UPSTREAM_ERROR": {
        "code": "UPSTREAM_ERROR",
        "http_status": 502,
        "message": "Error del servicio upstream al procesar la solicitud.",
    },
}


class MCPError(Exception):
    """Error controlado del servidor MCP con código y mensaje."""

    def __init__(self, error_code: str, detail: str | None = None):
        self.error_code = error_code
        self.info = ERROR_CODES.get(error_code, {
            "code": "UNKNOWN_ERROR",
            "http_status": 500,
            "message": "Error desconocido del servidor.",
        })
        self.detail = detail or self.info["message"]
        super().__init__(self.detail)

    def to_dict(self) -> dict[str, Any]:
        return {
            "error_code": self.error_code,
            "message": self.detail,
        }