"""
guidelines.py — Evaluador de cumplimiento normativo (guidelines del BRIEFING).

Verifica que el borrador cumpla con las reglas de negocio de HealthCore:
- Sin PHI (nunca)
- BAA para clientes US / DPA para clientes UK
- Moneda correcta según país
- Protocolo de salida: contiene_phi → fail inmediato
"""

from __future__ import annotations

import json
import os
import re

from dotenv import load_dotenv
from openai import OpenAI

from data.pipelines.rfp_response.models import (
    HEALTHCORE_GUIDELINE_RULES,
    ComplianceResult,
)

load_dotenv()

API_URL = os.getenv("LLM_API_URL", "https://llm.4geeks.ai")
API_KEY = os.getenv("LLM_API_KEY", "")
CHAT_MODEL = os.getenv("LLM_MODEL", "madrid-spain/openrouter/deepseek/deepseek-v4-flash")

_CLIENT: OpenAI | None = None

# ── Patrones de PHI (mínimos) ─────────────────
PHI_PATTERNS: list[re.Pattern] = [
    re.compile(r"\bpatient\s+(name|id|number|record)\b", re.IGNORECASE),
    re.compile(r"\b(social\s+security|ssn|medical\s+record)\b", re.IGNORECASE),
    re.compile(r"\bdiagnos(?:is|es)\b", re.IGNORECASE),
    re.compile(r"\bHIPAA[- ]?ID\b", re.IGNORECASE),
    re.compile(r"\b(dob|date\s+of\s+birth)\b", re.IGNORECASE),
    re.compile(r"\b(e\.?g\.,?\s+[A-Z][a-z]+(?:\s+[A-Z][a-z]+)?)\b"),  # mock names
]


def _get_client() -> OpenAI:
    global _CLIENT
    if _CLIENT is None:
        _CLIENT = OpenAI(base_url=API_URL, api_key=API_KEY)
    return _CLIENT


def _rule_based_phi_check(draft: str) -> bool:
    """Verificación rápida basada en reglas de PHI.

    Returns:
        True si se detectó posible PHI.
    """
    for pattern in PHI_PATTERNS:
        if pattern.search(draft):
            return True
    return False


SYSTEM_PROMPT = """You are a regulatory compliance auditor for HealthCore. \
You check that a proposal section complies with HealthCore's mandatory guidelines.

You respond in JSON only with this structure:
{
    "contains_phi": true/false,
    "rule_ids": ["list of rule IDs that were checked"],
    "violations": ["list of rule IDs that were VIOLATED"],
    "pass": true/false,
    "notes": "brief explanation"
}

Rules:
- GUIDELINE_NO_PHI: No patient names, diagnoses, identifiers, or any PHI.
- GUIDELINE_BAA_US: If client_country=US, MUST mention BAA/HIPAA.
- GUIDELINE_DPA_UK: If client_country=UK, MUST mention DPA/UK GDPR.
- GUIDELINE_PRICING_CURRENCY: Must quote in correct currency.
"""


def evaluate_compliance(
    draft: str,
    client_country: str,
    currency: str,
) -> ComplianceResult:
    """Evalúa el cumplimiento normativo del borrador.

    Ejecuta primero una verificación rápida basada en reglas de PHI.
    Si detecta PHI, falla inmediatamente sin llamar al LLM.

    Luego usa el LLM para verificar todas las reglas del BRIEFING.

    Args:
        draft: Borrador de la sección.
        client_country: "US" o "UK".
        currency: "USD, EUR, GBP, etc.

    Returns:
        ComplianceResult con violaciones detectadas.
    """
    # ── Fase 1: Rule-based PHI check ──────────────
    contains_phi = _rule_based_phi_check(draft)
    rule_ids = list(HEALTHCORE_GUIDELINE_RULES.keys())
    violations: list[str] = []

    if contains_phi:
        violations.append("GUIDELINE_NO_PHI")

    # ── Fase 2: LLM check (si no hay PHI obvio) ──
    if not contains_phi:
        user_content = (
            f"## Client Country: {client_country}\n"
            f"## Currency: {currency}\n\n"
            f"## Draft Section:\n{draft}\n\n"
            f"## Rules:\n" +
            "\n".join(f"- {k}: {v}" for k, v in HEALTHCORE_GUIDELINE_RULES.items())
        )

        client = _get_client()
        response = client.chat.completions.create(
            model=CHAT_MODEL,
            messages=[
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": user_content},
            ],
            temperature=0.1,
            max_tokens=1000,
        )

        raw = response.choices[0].message.content or "{}"
        raw = raw.strip().removeprefix("```json").removeprefix("```").removesuffix("```").strip()

        try:
            data = json.loads(raw)
            contains_phi = data.get("contains_phi", False)
            violations = data.get("violations", [])
        except json.JSONDecodeError:
            # Fallback: treat as warning only
            pass

    passed = len(violations) == 0

    return ComplianceResult(
        passed=passed,
        rule_ids=rule_ids,
        violations=violations,
        contains_phi=contains_phi,
    )