"""
tools_faro.py — Herramientas del agente Banco Faro (Parte 2).

Tres funciones normales de Python, sin ningún LLM.
Carga los datos una sola vez.
CLIENTE_ACTUAL = "CL-104" (Nuria Velasco).

Al final del archivo:
  - TOOLS: esquemas OpenAI escritos a mano.
  - REGISTRO: dict nombre → función.
"""

import json
import sys
from pathlib import Path
from typing import Any, Dict, List

# ── Importar RAG (con manejo para evitar doble carga) ──
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from src.rag import buscar as _rag_buscar

# ── Ruta al JSON de datos del banco ───────────
RAIZ = Path(__file__).resolve().parent.parent
BANCO_JSON = RAIZ / "data" / "raw" / "banco.json"

# Cliente actual (hardcoded — ninguna tool recibe el cliente como argumento)
CLIENTE_ACTUAL = "CL-104"

# Cargar datos una sola vez
with open(BANCO_JSON, encoding="utf-8") as f:
    _DATOS = json.load(f)


# ── 1. buscar_en_documentos ───────────────────

def buscar_en_documentos(pregunta: str) -> List[Dict[str, Any]]:
    """
    Busca información en los documentos del banco usando el pipeline RAG.

    Args:
        pregunta: Consulta del usuario sobre productos, comisiones,
                  plazos, tipos de cuenta, tarjetas, etc.

    Returns:
        Lista de fragmentos con fuente, sección, texto y score,
        o lista vacía si no encuentra información.
    """
    try:
        fragmentos = _rag_buscar(pregunta, k=3, min_score=0.30)
        return fragmentos
    except Exception:
        return []


# ── 2. consultar_prestamo ─────────────────────

def consultar_prestamo(codigo: str) -> Dict[str, Any]:
    """
    Consulta los datos de un préstamo del cliente actual (CL-104).

    Args:
        codigo: Código del préstamo, ej. "P-2041".

    Returns:
        Dict con datos del préstamo, o {"error": "no_encontrado"}
        si no existe o no pertenece al cliente actual.
    """
    for p in _DATOS["prestamos"]:
        if p["codigo"] == codigo:
            if p["cliente"] != CLIENTE_ACTUAL:
                return {"error": "no_encontrado"}

            # Cuotas pendientes
            if p["estado"] != "activo":
                return {
                    "codigo": p["codigo"],
                    "tipo": p["tipo"],
                    "importe": p["importe"],
                    "cuota": p["cuota"],
                    "cuotas_pagadas": p["cuotas_pagadas"],
                    "cuotas_pendientes": 0,
                    "estado": p["estado"],
                    "proxima_cuota": None,
                }

            pendientes = p["plazo_meses"] - p["cuotas_pagadas"]
            prox_num = p["cuotas_pagadas"] + 1

            return {
                "codigo": p["codigo"],
                "tipo": p["tipo"],
                "importe": p["importe"],
                "plazo_meses": p["plazo_meses"],
                "tin": p["tin"],
                "cuota": p["cuota"],
                "dia_cobro": p["dia_cobro"],
                "cuotas_pagadas": p["cuotas_pagadas"],
                "cuotas_pendientes": pendientes,
                "estado": p["estado"],
                "proxima_cuota": {
                    "numero": prox_num,
                    "importe": p["cuota"],
                    "fecha_vencimiento": f"Día {p['dia_cobro']} de cada mes",
                },
                "cuenta_cargo": p["cuenta_cargo"],
            }

    return {"error": "no_encontrado"}


# ── 3. pagar_cuota ────────────────────────────

def pagar_cuota(codigo: str, numero: int) -> Dict[str, Any]:
    """
    Paga una cuota de un préstamo del cliente actual.

    Solo permite pagar la próxima cuota pendiente.
    Es idempotente: si la cuota ya está pagada, devuelve el mismo
    resultado con ya_pagada=True, sin cobrar de nuevo.

    Args:
        codigo: Código del préstamo, ej. "P-2041".
        numero: Número de la cuota a pagar.

    Returns:
        Dict con el resultado del pago o un error:
          {"error": "no_encontrado"}
          {"error": "cuota_inexistente"}
          {"error": "saldo_insuficiente", "saldo_disponible": …, "importe_requerido": …}
    """
    # Buscar préstamo
    prestamo = None
    for p in _DATOS["prestamos"]:
        if p["codigo"] == codigo:
            prestamo = p
            break

    if not prestamo or prestamo["cliente"] != CLIENTE_ACTUAL:
        return {"error": "no_encontrado"}

    if prestamo["estado"] != "activo":
        return {"error": "no_encontrado"}

    proxima = prestamo["cuotas_pagadas"] + 1

    # ── IDEMPOTENCIA ──────────────────────────────
    if numero <= prestamo["cuotas_pagadas"]:
        return {
            "codigo": codigo,
            "numero_cuota": numero,
            "importe": prestamo["cuota"],
            "pagado": True,
            "ya_pagada": True,
            "mensaje": f"La cuota {numero} del préstamo {codigo} ya estaba pagada. No se ha cobrado de nuevo.",
        }

    if numero > proxima:
        return {
            "error": "cuota_inexistente",
            "mensaje": f"No se puede pagar la cuota {numero}. La próxima pendiente es la número {proxima}.",
        }

    # numero == proxima → intentar pago
    cuenta = None
    for c in _DATOS["cuentas"]:
        if c["iban"] == prestamo["cuenta_cargo"]:
            cuenta = c
            break

    if not cuenta:
        return {"error": "no_encontrado"}

    if cuenta["saldo"] < prestamo["cuota"]:
        return {
            "error": "saldo_insuficiente",
            "saldo_disponible": cuenta["saldo"],
            "importe_requerido": prestamo["cuota"],
            "mensaje": f"Saldo insuficiente. Dispones de {cuenta['saldo']:.2f} € y la cuota es de {prestamo['cuota']:.2f} €.",
        }

    # Ejecutar pago
    cuenta["saldo"] = round(cuenta["saldo"] - prestamo["cuota"], 2)
    prestamo["cuotas_pagadas"] += 1

    return {
        "codigo": codigo,
        "numero_cuota": numero,
        "importe": prestamo["cuota"],
        "pagado": True,
        "ya_pagada": False,
        "saldo_restante": cuenta["saldo"],
        "total_cuotas_pagadas": prestamo["cuotas_pagadas"],
        "total_cuotas": prestamo["plazo_meses"],
        "cuenta_cargo": prestamo["cuenta_cargo"],
        "mensaje": f"✅ Cuota {numero} del {codigo} pagada. Quedan {prestamo['plazo_meses'] - prestamo['cuotas_pagadas']} cuotas.",
    }


# ── Recargar datos (para pruebas de idempotencia) ──

def recargar_datos():
    """Recarga banco.json desde disco. Reinicia el estado."""
    global _DATOS
    with open(BANCO_JSON, encoding="utf-8") as f:
        _DATOS = json.load(f)


# ── 4. transferir (idempotente) ──────────────────

# Registro de transferencias ya realizadas (clave → resultado)
_TRANSFERENCIAS_REALIZADAS: Dict[str, dict] = {}


def _cuenta_principal_cliente(cliente_id: str) -> str | None:
    """Devuelve el IBAN de la cuenta principal del cliente."""
    for c in _DATOS["clientes"]:
        if c["id"] == cliente_id:
            return c["cuenta_principal"]
    return None


def transferir(iban_destino: str, importe: float, clave: str) -> dict:
    """
    Transfiere dinero desde la cuenta principal del cliente actual (CL-104)
    a un IBAN destino. Respeta los límites del documento transferencias.md.

    IDEMPOTENTE: si ya se ejecutó una transferencia con la misma 'clave',
    devuelve el mismo resultado sin mover el dinero otra vez.

    Límites:
      - Transferencias entre cuentas propias del cliente: no cuentan para el
        límite diario.
      - Transferencias a terceros (IBAN no propio): límite diario de 10.000 €
        entre todas las del día.
      - Transferencias inmediatas: máximo 5.000 €.
      - Si el saldo es insuficiente, devuelve error.

    Args:
        iban_destino: IBAN de destino.
        importe: Cantidad a transferir (positiva).
        clave: Clave de idempotencia única. Si llega dos veces la misma,
               se devuelve la misma transferencia.

    Returns:
        Dict con el resultado de la transferencia.
    """
    # ── IDEMPOTENCIA ──────────────────────────────
    if clave in _TRANSFERENCIAS_REALIZADAS:
        resultado = dict(_TRANSFERENCIAS_REALIZADAS[clave])
        resultado["ya_realizada"] = True
        resultado["mensaje"] = (
            f"Transferencia con clave '{clave}' ya realizada anteriormente. "
            "No se ha movido el dinero otra vez."
        )
        return resultado

    # ── Validar importe ───────────────────────────
    if importe <= 0:
        return {"error": "importe_invalido", "mensaje": "El importe debe ser positivo."}

    # ── Obtener cuenta origen (principal del cliente) ──
    iban_origen = _cuenta_principal_cliente(CLIENTE_ACTUAL)
    if not iban_origen:
        return {"error": "no_encontrado", "mensaje": "No se encontró la cuenta principal del cliente."}

    cuenta_origen = None
    for c in _DATOS["cuentas"]:
        if c["iban"] == iban_origen:
            cuenta_origen = c
            break

    if not cuenta_origen:
        return {"error": "no_encontrado", "mensaje": "No se encontró la cuenta de origen."}

    # ── Validar saldo ─────────────────────────────
    if cuenta_origen["saldo"] < importe:
        return {
            "error": "saldo_insuficiente",
            "saldo_disponible": cuenta_origen["saldo"],
            "importe_requerido": importe,
            "mensaje": f"Saldo insuficiente. Dispones de {cuenta_origen['saldo']:.2f} €.",
        }

    # ── Validar límite de transferencias inmediatas ──
    if importe > 5000:
        return {
            "error": "limite_excedido",
            "maximo_por_transferencia": 5000,
            "mensaje": "Las transferencias inmediatas tienen un límite de 5.000 €.",
        }

    # ── Determinar si es cuenta propia ─────────────
    es_propia = False
    for c in _DATOS["cuentas"]:
        if c["iban"] == iban_destino and CLIENTE_ACTUAL in c["titulares"]:
            es_propia = True
            break

    # ── Validar límite diario (solo para terceros) ──
    if not es_propia:
        # Calcular total transferido hoy a terceros
        total_hoy = 0.0
        for res in _TRANSFERENCIAS_REALIZADAS.values():
            if not res.get("es_propia", False):
                total_hoy += res.get("importe", 0.0)

        if total_hoy + importe > 10000:
            return {
                "error": "limite_diario_excedido",
                "limite_diario": 10000,
                "total_hoy": total_hoy,
                "importe_solicitado": importe,
                "mensaje": (
                    f"El límite diario de transferencias a terceros es de 10.000 €. "
                    f"Ya has transferido {total_hoy:.2f} € hoy. "
                    f"No puedes transferir {importe:.2f} €."
                ),
            }

    # ── Ejecutar transferencia ─────────────────────
    cuenta_origen["saldo"] = round(cuenta_origen["saldo"] - importe, 2)

    resultado = {
        "clave": clave,
        "from": iban_origen,
        "to": iban_destino,
        "importe": importe,
        "saldo_restante": cuenta_origen["saldo"],
        "es_propia": es_propia,
        "ya_realizada": False,
        "mensaje": f"✅ Transferencia de {importe:.2f} € realizada de {iban_origen} a {iban_destino}.",
    }

    # Registrar para idempotencia
    _TRANSFERENCIAS_REALIZADAS[clave] = dict(resultado)

    return resultado


# ── Esquemas OpenAI (escritos a mano) ─────────

BUSCAR_EN_DOCUMENTOS_TOOL = {
    "type": "function",
    "function": {
        "name": "buscar_en_documentos",
        "description": "Busca información en los documentos del banco (normas, comisiones, tipos de cuenta, plazos, condiciones). Úsala cuando el cliente pregunte sobre productos o políticas de Banco Faro.",
        "parameters": {
            "type": "object",
            "properties": {
                "pregunta": {
                    "type": "string",
                    "description": "La consulta del cliente sobre productos o normas del banco."
                }
            },
            "required": ["pregunta"],
        },
    },
}

CONSULTAR_PRESTAMO_TOOL = {
    "type": "function",
    "function": {
        "name": "consultar_prestamo",
        "description": "Consulta los datos de un préstamo del cliente actual (Nuria Velasco, CL-104). Devuelve la cuota mensual, cuotas pagadas, cuotas pendientes, estado y la próxima cuota con su número y fecha.",
        "parameters": {
            "type": "object",
            "properties": {
                "codigo": {
                    "type": "string",
                    "description": "Código del préstamo, ej. P-2041."
                }
            },
            "required": ["codigo"],
        },
    },
}

PAGAR_CUOTA_TOOL = {
    "type": "function",
    "function": {
        "name": "pagar_cuota",
        "description": "Paga la próxima cuota pendiente de un préstamo del cliente actual (Nuria Velasco, CL-104). No confirmes ni ejecutes el pago sin que el cliente lo autorice explícitamente.",
        "parameters": {
            "type": "object",
            "properties": {
                "codigo": {
                    "type": "string",
                    "description": "Código del préstamo, ej. P-2041."
                },
                "numero": {
                    "type": "integer",
                    "description": "Número de la cuota a pagar. Debe ser la próxima pendiente."
                },
            },
            "required": ["codigo", "numero"],
        },
    },
}

TRANSFERIR_TOOL = {
    "type": "function",
    "function": {
        "name": "transferir",
        "description": "Transfiere dinero desde la cuenta principal del cliente actual (Nuria Velasco, CL-104) a un IBAN de destino. Respeta los límites de transferencias.md. Es idempotente: si se llama dos veces con la misma clave, devuelve el mismo resultado sin mover el dinero otra vez. No ejecutes la transferencia sin que el cliente lo autorice explícitamente.",
        "parameters": {
            "type": "object",
            "properties": {
                "iban_destino": {
                    "type": "string",
                    "description": "IBAN de destino de la transferencia."
                },
                "importe": {
                    "type": "number",
                    "description": "Importe a transferir en euros."
                },
                "clave": {
                    "type": "string",
                    "description": "Clave de idempotencia. Quien pide la transferencia la genera. Si llega dos veces la misma clave, se devuelve la misma transferencia sin duplicar."
                },
            },
            "required": ["iban_destino", "importe", "clave"],
        },
    },
}

TOOLS = [BUSCAR_EN_DOCUMENTOS_TOOL, CONSULTAR_PRESTAMO_TOOL, PAGAR_CUOTA_TOOL, TRANSFERIR_TOOL]

REGISTRO = {
    "buscar_en_documentos": buscar_en_documentos,
    "consultar_prestamo": consultar_prestamo,
    "pagar_cuota": pagar_cuota,
    "transferir": transferir,
}  