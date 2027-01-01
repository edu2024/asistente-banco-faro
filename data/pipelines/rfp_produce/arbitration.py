"""
arbitration.py — Nodo de arbitraje para la Parte 3.

Detecta contradicciones en el estado estructurado del grafo y las resuelve
mediante el árbitro fijo del BRIEFING HealthCore §7.

Triggers de conflicto (HealthCore §7):
  - phi-detected:
      Cualquier sección o artefacto tiene contains_phi: true o incluye
      identificadores de paciente.
      → Claire Whitfield (compliance): parada dura, request_changes o descarte.

  - baa-dpa-mismatch:
      Cliente US sin cláusula BAA, o UK sin DPA/UK GDPR, o instrumento
      incorrecto para el país.
      → Claire Whitfield: fuerza request_changes en compliance y secciones
        que embeban la cláusula incorrecta.

  - capacity-vs-population:
      La capacidad clínica/staff de clinical no cubre la población
      cubierta por revenue.
      → Tom Callahan (Revenue; dueño del ticket) tras confirmar Compliance
        que no hay PHI: reducir población o añadir sedes.

  - currency-mismatch:
      Las secciones discrepan en moneda, o moneda no coincide con país.
      → Claire Whitfield: reescribir a la moneda correcta.

Agentes pueden SEÑALAR un conflicto; no deben RESOLVERLO por consenso libre.
Compliance siempre gana en triggers de PHI / regulatorios.
"""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Any

from data.pipelines.rfp_produce.models import (
    CONFLICT_ARBITERS,
    CONFLICT_RULES,
    ArbitrationResult,
    ConflictTrigger,
    DepartmentApprovalStatus,
    ProduceState,
    TicketProduceStatus,
    TraceEntry,
)

logger = logging.getLogger(__name__)


def _phi_detected(state: ProduceState) -> list[ArbitrationResult]:
    """Trigger 1: phi-detected — usa campo booleano estructurado."""
    results = []
    if state.phi_detected_any:
        results.append(ArbitrationResult(
            conflict_id=ConflictTrigger.phi_detected.value,
            departments=list(state.departments.keys()),
            arbiter=CONFLICT_ARBITERS[ConflictTrigger.phi_detected.value],
            rule="CONTEXT_ARBITRATION_PHI_HARD_STOP",
            resolution=CONFLICT_RULES["CONTEXT_ARBITRATION_PHI_HARD_STOP"],
            next_action="block_synthesizer",
        ))
        logger.warning(
            "CONFLICT phi-detected ticket=%s — HARD STOP",
            state.ticket_id,
        )
    # También escanear evaluations por si el flag no se sincronizó
    for dept, eval_data in state.department_evaluations.items():
        if eval_data.get("compliance", {}).get("contains_phi", False):
            state.phi_detected_any = True
            results.append(ArbitrationResult(
                conflict_id=ConflictTrigger.phi_detected.value,
                departments=[dept],
                arbiter=CONFLICT_ARBITERS[ConflictTrigger.phi_detected.value],
                rule="CONTEXT_ARBITRATION_PHI_HARD_STOP",
                resolution=f"PHI detected in department '{dept}': {CONFLICT_RULES['CONTEXT_ARBITRATION_PHI_HARD_STOP']}",
                next_action="block_synthesizer",
            ))
            logger.warning(
                "CONFLICT phi-detected in department=%s ticket=%s",
                dept, state.ticket_id,
            )
    return results


def _baa_dpa_mismatch(state: ProduceState) -> list[ArbitrationResult]:
    """Trigger 2: baa-dpa-mismatch — usa campo booleano estructurado + país."""
    results = []
    expected_baa = state.client_country == "US"
    expected_dpa = state.client_country == "UK"

    if expected_baa and not state.baa_clause_present:
        results.append(ArbitrationResult(
            conflict_id=ConflictTrigger.baa_dpa_mismatch.value,
            departments=["compliance"],
            arbiter=CONFLICT_ARBITERS[ConflictTrigger.baa_dpa_mismatch.value],
            rule="CONTEXT_ARBITRATION_BAA_DPA_RESOLVE",
            resolution=(
                f"US client without BAA clause. "
                f"{CONFLICT_RULES['CONTEXT_ARBITRATION_BAA_DPA_RESOLVE']}"
            ),
            next_action="request_changes:compliance",
        ))
        logger.warning(
            "CONFLICT baa-dpa-mismatch ticket=%s country=%s BAA missing",
            state.ticket_id, state.client_country,
        )

    if expected_dpa and not state.baa_clause_present:
        results.append(ArbitrationResult(
            conflict_id=ConflictTrigger.baa_dpa_mismatch.value,
            departments=["compliance"],
            arbiter=CONFLICT_ARBITERS[ConflictTrigger.baa_dpa_mismatch.value],
            rule="CONTEXT_ARBITRATION_BAA_DPA_RESOLVE",
            resolution=(
                f"UK client without DPA/UK GDPR clause. "
                f"{CONFLICT_RULES['CONTEXT_ARBITRATION_BAA_DPA_RESOLVE']}"
            ),
            next_action="request_changes:compliance",
        ))
        logger.warning(
            "CONFLICT baa-dpa-mismatch ticket=%s country=%s DPA missing",
            state.ticket_id, state.client_country,
        )

    return results


def _capacity_vs_population(state: ProduceState) -> list[ArbitrationResult]:
    """Trigger 3: capacity-vs-population — comparación numérica estructurada."""
    results = []

    if state.clinical_capacity > 0 and state.covered_population > 0:
        if state.clinical_capacity < state.covered_population:
            gap = state.covered_population - state.clinical_capacity
            results.append(ArbitrationResult(
                conflict_id=ConflictTrigger.capacity_vs_population.value,
                departments=["clinical", "revenue"],
                arbiter=CONFLICT_ARBITERS[ConflictTrigger.capacity_vs_population.value],
                rule="CONTEXT_ARBITRATION_CAPACITY_VS_POPULATION",
                resolution=(
                    f"Clinical capacity ({state.clinical_capacity}) < "
                    f"covered population ({state.covered_population}). "
                    f"Gap={gap}. "
                    f"{CONFLICT_RULES['CONTEXT_ARBITRATION_CAPACITY_VS_POPULATION']}"
                ),
                next_action="request_changes:revenue,clinical",
            ))
            logger.warning(
                "CONFLICT capacity-vs-population ticket=%s "
                "capacity=%d population=%d gap=%d",
                state.ticket_id,
                state.clinical_capacity, state.covered_population, gap,
            )

    return results


def _currency_mismatch(state: ProduceState) -> list[ArbitrationResult]:
    """Trigger 4: currency-mismatch — comparación directa de strings."""
    results = []
    expected_currency = "GBP" if state.client_country == "UK" else "USD"

    if state.currency != expected_currency:
        results.append(ArbitrationResult(
            conflict_id=ConflictTrigger.currency_mismatch.value,
            departments=list(state.departments.keys()),
            arbiter=CONFLICT_ARBITERS[ConflictTrigger.currency_mismatch.value],
            rule="CONTEXT_ARBITRATION_CURRENCY_MISMATCH",
            resolution=(
                f"Currency mismatch: expected={expected_currency}, "
                f"actual={state.currency}. "
                f"{CONFLICT_RULES['CONTEXT_ARBITRATION_CURRENCY_MISMATCH']}"
            ),
            next_action="proceed",
        ))
        # Auto-corregir
        state.currency = expected_currency
        logger.warning(
            "CONFLICT currency-mismatch ticket=%s expected=%s actual=%s — auto-fixed",
            state.ticket_id, expected_currency, state.currency,
        )

    return results


def detect_conflicts(state: ProduceState) -> list[ArbitrationResult]:
    """Detecta conflictos en el estado estructurado del grafo.

    Cada trigger usa campos estructurados (no texto libre):
      1. phi-detected         → state.phi_detected_any (booleano)
      2. baa-dpa-mismatch     → state.baa_clause_present (booleano) + client_country
      3. capacity-vs-population → clinical_capacity vs covered_population (enteros)
      4. currency-mismatch    → state.currency vs expected (strings)

    Returns:
        Lista de ArbitrationResult con los conflictos detectados.
        Vacía si no hay conflictos.
    """
    results: list[ArbitrationResult] = []

    # Orden: PHI primero (hard stop inmediato)
    results.extend(_phi_detected(state))

    # Si hay PHI, no seguimos evaluando — hard stop
    if state.phi_detected_any:
        return results

    results.extend(_baa_dpa_mismatch(state))
    results.extend(_capacity_vs_population(state))
    results.extend(_currency_mismatch(state))

    return results


def resolve_conflicts(
    state: ProduceState,
    conflicts: list[ArbitrationResult],
) -> ProduceState:
    """Aplica las resoluciones de arbitraje al estado.

    Para conflictos con next_action=request_changes, marca los
    departamentos como changes_requested.

    Para conflictos con next_action=block_synthesizer, bloquea
    la generación del documento final.

    Args:
        state: Estado actual del grafo.
        conflicts: Lista de ArbitrationResult a aplicar.

    Returns:
        ProduceState actualizado tras aplicar las resoluciones.
    """
    if not conflicts:
        return state

    # Marcar estado como arbitrating
    state.status = TicketProduceStatus.arbitrating.value

    # Aplicar cada conflicto
    for conflict in conflicts:
        next_action = conflict.next_action

        if next_action.startswith("request_changes:"):
            # Extraer departamentos del next_action
            depts_str = next_action.split("request_changes:")[1]
            target_depts = [d.strip() for d in depts_str.split(",") if d.strip()]

            for dept in target_depts:
                if dept in state.departments:
                    state.departments[dept] = DepartmentApprovalStatus.changes_requested
                    logger.info(
                        "Arbitration: marking department=%s as changes_requested "
                        "(conflict=%s)",
                        dept, conflict.conflict_id,
                    )

        elif next_action == "block_synthesizer":
            logger.warning(
                "Arbitration: synthesizer blocked (conflict=%s)",
                conflict.conflict_id,
            )
            state.error_message = (
                f"Synthesizer blocked due to conflict: {conflict.conflict_id}"
            )

        # Si es phi-detected, el synthesizer NO debe correr nunca
        if conflict.conflict_id == ConflictTrigger.phi_detected.value:
            logger.error(
                "PHI detected in ticket=%s — hard stop. Synthesizer blocked.",
                state.ticket_id,
            )
            state.error_message = (
                "HARD STOP: PHI detected. Synthesizer must not run. "
                "All content must be redacted."
            )

        # Registrar en trazabilidad
        trace = TraceEntry(
            agent="arbitration",
            input_ref=f"detect:{conflict.conflict_id}",
            output_ref=f"resolve:{conflict.next_action}",
            timestamp=datetime.now(timezone.utc).isoformat(),
            metadata=conflict.to_dict(),
        )
        state.trace.append(trace)

    # Agregar resultados al estado
    state.arbitration_results.extend(conflicts)

    logger.info(
        "Arbitration complete for ticket=%s conflicts=%d",
        state.ticket_id, len(conflicts),
    )

    return state


def arbitration_node(state: ProduceState) -> ProduceState:
    """Nodo de arbitraje completo para el grafo.

    Detecta conflictos y aplica resoluciones en un solo paso.

    Args:
        state: Estado actual del grafo.

    Returns:
        ProduceState actualizado.
    """
    conflicts = detect_conflicts(state)
    return resolve_conflicts(state, conflicts)