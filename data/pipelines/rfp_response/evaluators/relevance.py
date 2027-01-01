"""
relevance.py — Evaluador de pertinencia.

Verifica mediante LLM que el borrador departamental cubra adecuadamente
los requerimientos de la RFP (key_aspects) y reporta aspectos faltantes.
"""

from __future__ import annotations

import json
import os
from typing import Any

from dotenv import load_dotenv
from openai import OpenAI

from data.pipelines.rfp_response.models import RelevanceResult

load_dotenv()

API_URL = os.getenv("LLM_API_URL", "https://llm.4geeks.ai")
API_KEY = os.getenv("LLM_API_KEY", "")
CHAT_MODEL = os.getenv("LLM_MODEL", "madrid-spain/openrouter/deepseek/deepseek-v4-flash")

_CLIENT: OpenAI | None = None


def _get_client() -> OpenAI:
    global _CLIENT
    if _CLIENT is None:
        _CLIENT = OpenAI(base_url=API_URL, api_key=API_KEY)
    return _CLIENT


SYSTEM_PROMPT = """You are a proposal quality reviewer. You evaluate whether a \
department section of an institutional proposal adequately addresses the key aspects \
identified from the RFP analysis.

You respond in JSON only with this structure:
{
    "pass": true/false,
    "missing_aspects": ["list of key aspects not adequately covered"]
}

Criteria:
- PASS if the draft covers ALL key aspects meaningfully.
- FAIL if ANY key aspect is missing, barely mentioned, or superficially addressed.
- For each missing aspect, provide a brief description of what is lacking.
"""


def evaluate_relevance(
    draft: str,
    key_aspects: list[str],
    department_name: str,
) -> RelevanceResult:
    """Evalúa si el borrador cubre los key_aspects de la RFP.

    Args:
        draft: Borrador de la sección departamental.
        key_aspects: Aspectos clave que debe cubrir.
        department_name: Nombre del departamento (para contexto).

    Returns:
        RelevanceResult con pass/missing_aspects.
    """
    user_content = (
        f"## Department: {department_name}\n\n"
        f"## Draft:\n{draft}\n\n"
        f"## Key Aspects to Cover:\n" + "\n".join(f"- {a}" for a in key_aspects)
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
    # Strip code fences if present
    raw = raw.strip().removeprefix("```json").removeprefix("```").removesuffix("```").strip()

    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        # Fallback: fail gracefully
        data = {"pass": False, "missing_aspects": ["Could not parse evaluator response"]}

    return RelevanceResult(
        passed=data.get("pass", False),
        missing_aspects=data.get("missing_aspects", []),
    )