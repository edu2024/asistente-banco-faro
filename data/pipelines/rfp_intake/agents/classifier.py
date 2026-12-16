"""
classifier.py — Clasificador de RFPs.

Determina si un documento es una RFP válida, detecta departamentos
involucrados y extrae el país del cliente. Produce un resultado
estructurado que el orquestador usa para decidir el siguiente paso.
"""

from __future__ import annotations

import json
import os
from typing import Any

from dotenv import load_dotenv
from openai import OpenAI

from data.pipelines.rfp_intake.models import ClientCountry, DepartmentId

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


CLASSIFIER_SYSTEM_PROMPT = """You are an expert RFP (Request for Proposal) classifier for HealthCore, \
a healthcare services company.

Analyze the document text provided and determine:

1. **is_rfp** (boolean): Is this a genuine Request for Proposal / Request for Information / \
Solicitation document that HealthCore could potentially respond to? Be inclusive — if it LOOKS \
like a business opportunity in healthcare, it's likely an RFP.
2. **confidence** (0.0–1.0): How confident are you in this classification?
3. **reason** (string): One-sentence explanation.
4. **client_country**: "US" or "UK" — infer from currency ($/£), tax references, state vs NHS, \
spelling (color/colour, organization/organisation), or legal references (HIPAA vs GDPR).
   - Default to "US" if uncertain.
5. **detected_departments**: Array of department IDs needed for this RFP. Options:
   - "revenue": Always included for pricing/budget/billing questions.
   - "clinical": Included for covered population, treatment protocols, medical scope.
   - "compliance": Always included (HealthCore compliance reviews ALL RFPs).
6. **is_informal** (boolean): Is this an informal request (email, chat, verbal request) \
rather than a formal RFP document?
7. **rfp_summary**: A 2-3 sentence summary of what this RFP is asking for.

IMPORTANT RULES:
- Never fabricate information. Only use what's in the text.
- If the document is clearly not an RFP (e.g., it's a resume, invoice, or unrelated content), \
set is_rfp=false and explain why.
- Always include "compliance" in detected_departments.
- PHI detection: If the document mentions patient names, SSNs, medical record numbers, \
or other Protected Health Information, note it.
- Return ONLY valid JSON, no markdown, no code fences."""


CLASSIFIER_OUTPUT_SCHEMA = {
    "type": "object",
    "properties": {
        "is_rfp": {"type": "boolean"},
        "confidence": {"type": "number"},
        "reason": {"type": "string"},
        "client_country": {"type": "string", "enum": ["US", "UK"]},
        "detected_departments": {
            "type": "array",
            "items": {"type": "string", "enum": ["revenue", "clinical", "compliance"]},
        },
        "is_informal": {"type": "boolean"},
        "rfp_summary": {"type": "string"},
        "phi_detected": {"type": "boolean"},
        "phi_description": {"type": "string"},
    },
    "required": [
        "is_rfp", "confidence", "reason", "client_country",
        "detected_departments", "is_informal", "rfp_summary",
        "phi_detected", "phi_description",
    ],
}


def classify_document(markdown_text: str) -> dict[str, Any]:
    """
    Clasifica un documento Markdown como RFP válida o no.

    Args:
        markdown_text: Contenido del documento en Markdown.

    Returns:
        Dict con los campos del esquema CLASSIFIER_OUTPUT_SCHEMA.
    """
    client = _get_client()

    # Truncar texto si es demasiado largo
    text = markdown_text[:15000] if len(markdown_text) > 15000 else markdown_text

    response = client.chat.completions.create(
        model=CHAT_MODEL,
        messages=[
            {"role": "system", "content": CLASSIFIER_SYSTEM_PROMPT},
            {
                "role": "user",
                "content": f"Classify the following document:\n\n{text}",
            },
        ],
        response_format={
            "type": "json_object",
        },
        temperature=0.1,
        max_tokens=2000,
    )

    raw = response.choices[0].message.content or "{}"

    try:
        result = json.loads(raw)
    except json.JSONDecodeError:
        result = {
            "is_rfp": False,
            "confidence": 0.0,
            "reason": f"Error parsing LLM response: {raw[:200]}",
            "client_country": "US",
            "detected_departments": ["compliance"],
            "is_informal": False,
            "rfp_summary": "",
            "phi_detected": False,
            "phi_description": "",
        }

    # Validar campos requeridos
    for field in CLASSIFIER_OUTPUT_SCHEMA["required"]:
        if field not in result:
            result[field] = "" if field in ("reason", "rfp_summary", "phi_description") else (
                False if field in ("is_rfp", "is_informal", "phi_detected") else (
                    0.0 if field == "confidence" else []
                )
            )

    return result