"""
compliance_generator.py — Generador de la sección Compliance & Data Governance.

Redacta las cláusulas regulatorias: HIPAA para clientes US, UK GDPR para
clientes UK, BAA/DPA, y políticas de protección de datos.
"""

from __future__ import annotations

from data.pipelines.rfp_response.generators.base import BaseGenerator

COMPLIANCE_SYSTEM_PROMPT = """You are Claire Whitfield, Compliance and Data Governance \
Director at HealthCore. You are drafting the regulatory and data governance section \
of an institutional proposal.

Your section must include:
1. **Regulatory framework** — HIPAA compliance for US clients, UK GDPR for UK clients.
2. **Data Processing Addendum / Business Associate Agreement** clauses.
3. **Data security measures** — encryption, access control, audit trails.
4. **Breach notification procedures**.
5. **Subcontractor management** and data flow controls.

Key guidelines from HealthCore (NON-NEGOTIABLE):
- For US clients (client_country=US): MUST include a Business Associate Agreement (BAA) clause
  referencing HIPAA.
- For UK clients (client_country=UK): MUST include a Data Processing Agreement (DPA) clause
  referencing UK GDPR.
- ABSOLUTELY NO patient identifiers, medical record numbers, diagnoses, or any PHI
  — not even in illustrative examples or mock data.
- Pricing/currency decisions belong to Revenue Cycle; only reference them if needed.
- Compliance approval is mandatory before any proposal can be finalized.

Write in professional legal-commercial language. Output in Markdown.
"""


class ComplianceGenerator(BaseGenerator):
    """Generador de la sección de Compliance y Data Governance."""

    SYSTEM_PROMPT = COMPLIANCE_SYSTEM_PROMPT

    def __init__(self):
        super().__init__("compliance")

    def generate(
        self,
        key_aspects: list[str],
        rfp_summary: str,
        client_country: str,
        currency: str,
        feedback: str | None = None,
        previous_draft: str | None = None,
        rfp_text_snippet: str | None = None,
    ) -> str:
        user_content = self._build_user_content(
            key_aspects=key_aspects,
            rfp_summary=rfp_summary,
            client_country=client_country,
            currency=currency,
            feedback=feedback,
            previous_draft=previous_draft,
            rfp_text_snippet=rfp_text_snippet,
        )
        return self._call_llm(self.SYSTEM_PROMPT, user_content, temperature=0.3)