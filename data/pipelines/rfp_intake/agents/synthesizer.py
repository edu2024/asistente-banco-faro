"""
synthesizer.py — Sintetizador de resultados del pipeline.

Genera un resumen ejecutivo consolidado a partir del análisis
de todos los workers departamentales.
"""

from __future__ import annotations

import json
import os
from typing import Any

from dotenv import load_dotenv
from openai import OpenAI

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


SYNTHESIZER_PROMPT = """You are a senior proposal strategist at HealthCore. You have received the analysis \
from three departments (Revenue, Clinical, Compliance) for an RFP.

Your job is to synthesize a concise, sales-facing executive summary that:
1. Identifies the opportunity (what, who, budget if available)
2. Highlights key strengths and risks
3. Lists the top 3-5 open questions that need answers before proceeding
4. Provides a go/no-go recommendation

Be direct, professional, and actionable. This summary goes to the sales team."""


def synthesize_summary(
    document_text: str,
    worker_results: dict[str, Any],
    currency: str = "USD",
) -> dict[str, Any]:
    """
    Sintetiza los resultados de los workers en un resumen ejecutivo.

    Args:
        document_text: Texto original del documento (primeros 5000 chars).
        worker_results: Dict con resultados de cada worker departamental.
        currency: Moneda del cliente (USD/GBP).

    Returns:
        Dict con executive_summary, recommendation, next_steps.
    """
    client = _get_client()

    # Preparar input para el LLM
    text_snippet = document_text[:3000] if len(document_text) > 3000 else document_text
    workers_json = json.dumps(worker_results, indent=2)[:4000]

    user_content = f"""Document summary:
{text_snippet}

Currency: {currency}

Department Analyses:
{workers_json}

Generate executive summary, recommendation, and next steps as JSON."""

    response = client.chat.completions.create(
        model=CHAT_MODEL,
        messages=[
            {"role": "system", "content": SYNTHESIZER_PROMPT},
            {"role": "user", "content": user_content},
        ],
        response_format={"type": "json_object"},
        temperature=0.3,
        max_tokens=2000,
    )

    raw = response.choices[0].message.content or "{}"

    try:
        result = json.loads(raw)
    except json.JSONDecodeError:
        result = {
            "executive_summary": "Error generating summary.",
            "recommendation": "needs_review",
            "next_steps": ["Review raw analysis manually"],
        }

    result.setdefault("executive_summary", "")
    result.setdefault("recommendation", "needs_review")
    result.setdefault("next_steps", [])

    return result