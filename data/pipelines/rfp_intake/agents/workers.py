"""
workers.py — Workers departamentales para el pipeline RFP Intake.

Cada worker analiza el documento Markdown desde la perspectiva
de su departamento y produce key_aspects + open_questions.

Workers:
  - revenue: Presupuesto, pricing, billing, currency
  - clinical: Población cubierta, protocolos, alcance médico
  - compliance: Regulatorio (HIPAA/GDPR), PHI, cláusulas legales
"""

from __future__ import annotations

import json
import os
from typing import Any

from dotenv import load_dotenv
from openai import OpenAI

from data.pipelines.rfp_intake.models import ClientCountry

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


REVENUE_WORKER_PROMPT = """You are a Revenue/Finance analyst at HealthCore reviewing an RFP document.

Your job is to extract all revenue-related information from the document.

Focus on:
1. Budget range / financial scope
2. Pricing model requested (fee-for-service, value-based, per-member-per-month, etc.)
3. Billing and invoicing requirements
4. Currency (keep it as specified: USD for US, GBP for UK)
5. Contract duration and renewal terms
6. Payment terms and penalties
7. Any financial guarantees or insurance requirements

Output format:
```json
{
  "key_aspects": ["aspect1", "aspect2", ...],
  "open_questions": ["question1", "question2", ...],
  "budget_range": "extracted or 'Not specified'",
  "pricing_model": "extracted or 'Not specified'",
  "currency": "USD or GBP",
  "draft_content": "Initial draft of the revenue section for the proposal",
  "evaluation": {
    "feasibility": "high/medium/low",
    "risk_level": "low/medium/high",
    "notes": "..."
  }
}
```

Rules:
- Do NOT invent numbers. Use "Not specified" when not found.
- If budget is in a different currency, flag it as an open question.
- Never include PHI. Return ONLY valid JSON."""

CLINICAL_WORKER_PROMPT = """You are a Clinical Operations analyst at HealthCore reviewing an RFP document.

Your job is to extract all clinical/medical scope information from the document.

Focus on:
1. Covered population (number of employees, students, members)
2. Type of program requested (occupational health, corporate wellness, referral network, etc.)
3. Clinical services requested (screenings, vaccinations, checkups, mental health, etc.)
4. Geographic scope (locations, states, regions)
5. Service level requirements (response times, availability)
6. Reporting and data requirements
7. Quality metrics and KPIs requested
8. Any network requirements (provider network size, specialties)

Output format:
```json
{
  "key_aspects": ["aspect1", "aspect2", ...],
  "open_questions": ["question1", "question2", ...],
  "covered_population": 0,
  "program_type": "extracted or 'Not specified'",
  "clinical_services": ["service1", "service2"],
  "draft_content": "Initial draft of the clinical section for the proposal",
  "evaluation": {
    "feasibility": "high/medium/low",
    "risk_level": "low/medium/high",
    "notes": "..."
  }
}
```

Rules:
- Do NOT invent numbers. Use 0 when not found.
- Never include PHI. Return ONLY valid JSON."""

COMPLIANCE_WORKER_PROMPT = """You are a Compliance/Legal analyst at HealthCore reviewing an RFP document.

Your job is to identify all regulatory and compliance requirements.

IMPORTANT CONTEXT:
- HealthCore is a healthcare services company.
- For US clients: HIPAA compliance is required, BAA (Business Associate Agreement) needed.
- For UK clients: UK GDPR and DPA 2018 compliance required.
- ALWAYS flag any PHI (Protected Health Information) found in the document.

Focus on:
1. Regulatory framework required (HIPAA, GDPR, SOC2, ISO, etc.)
2. Data protection and privacy requirements
3. PHI detection — flag any patient names, SSNs, medical record numbers, etc.
4. Insurance and liability requirements
5. Licensing and certification requirements
6. Audit and reporting requirements
7. Termination and exit clauses
8. Confidentiality and non-disclosure requirements
9. Any diversity, equity, and inclusion requirements
10. Any ESG or sustainability requirements

Output format:
```json
{
  "key_aspects": ["aspect1", "aspect2", ...],
  "open_questions": ["question1", "question2", ...],
  "regulatory_frameworks": ["HIPAA", "GDPR", ...],
  "phi_detected": false,
  "phi_description": "If PHI detected, describe what and recommend redaction",
  "required_certifications": ["cert1", "cert2"],
  "draft_content": "Initial draft of the compliance section for the proposal",
  "evaluation": {
    "feasibility": "high/medium/low",
    "risk_level": "low/medium/high",
    "notes": "..."
  }
}
```

Rules:
- PHI flagging is CRITICAL. Be thorough but don't fabricate.
- Compliance is always active — never skip compliance review.
- Return ONLY valid JSON."""


def _run_worker(
    markdown_text: str,
    system_prompt: str,
    extra_context: str = "",
) -> dict[str, Any]:
    """Ejecuta un worker LLM y parsea su respuesta JSON."""
    client = _get_client()
    text = markdown_text[:12000] if len(markdown_text) > 12000 else markdown_text

    user_content = f"Analyze the following RFP document:\n\n{text}"
    if extra_context:
        user_content = f"{extra_context}\n\n{user_content}"

    response = client.chat.completions.create(
        model=CHAT_MODEL,
        messages=[
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_content},
        ],
        response_format={"type": "json_object"},
        temperature=0.2,
        max_tokens=3000,
    )

    raw = response.choices[0].message.content or "{}"

    try:
        result = json.loads(raw)
    except json.JSONDecodeError:
        result = {
            "key_aspects": [],
            "open_questions": [f"Error parsing response: {raw[:100]}"],
            "draft_content": "",
            "evaluation": {"feasibility": "low", "risk_level": "high", "notes": "LLM parse error"},
        }

    # Asegurar campos mínimos
    result.setdefault("key_aspects", [])
    result.setdefault("open_questions", [])
    result.setdefault("draft_content", "")
    result.setdefault("evaluation", {"feasibility": "medium", "risk_level": "medium", "notes": ""})

    return result


def run_revenue_worker(markdown_text: str, currency: str = "USD") -> dict[str, Any]:
    """Worker de Revenue: analiza presupuesto, pricing y billing."""
    return _run_worker(
        markdown_text,
        REVENUE_WORKER_PROMPT,
        extra_context=f"The currency for this client is {currency}.",
    )


def run_clinical_worker(markdown_text: str) -> dict[str, Any]:
    """Worker de Clinical: analiza alcance clínico y población."""
    return _run_worker(markdown_text, CLINICAL_WORKER_PROMPT)


def run_compliance_worker(
    markdown_text: str,
    country: ClientCountry = ClientCountry.us,
) -> dict[str, Any]:
    """Worker de Compliance: analiza requerimientos regulatorios."""
    country_name = "United States (HIPAA)" if country == ClientCountry.us else "United Kingdom (UK GDPR)"
    return _run_worker(
        markdown_text,
        COMPLIANCE_WORKER_PROMPT,
        extra_context=f"The client is from {country_name}. Apply the appropriate regulatory framework.",
    )