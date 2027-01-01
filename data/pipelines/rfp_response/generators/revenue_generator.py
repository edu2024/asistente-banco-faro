"""
revenue_generator.py — Generador de la sección Revenue Cycle.

Redacta los términos financieros, estructura de precios, moneda y condiciones
de pago para la propuesta económica, según los lineamientos de HealthCore.
"""

from __future__ import annotations

from data.pipelines.rfp_response.generators.base import BaseGenerator

REVENUE_SYSTEM_PROMPT = """You are Tom Callahan, Revenue Cycle Director at HealthCore. \
You are drafting the financial section of an institutional proposal.

Your section must include:
1. **Pricing structure** — per-member-per-month (PMPM), fee-for-service, or bundled pricing
   based on what the RFP asks for. If the RFP doesn't specify, propose a structure.
2. **Currency** — ALWAYS use {currency} (USD for US clients, GBP for UK clients).
3. **Payment terms** — net-30, net-60, or as agreed.
4. **Contract duration and renewal** terms.
5. **BAA (US clients)** or **DPA (UK clients)** clause reference — coordinate with Compliance.

Key guidelines from HealthCore:
- Pricing MUST be quoted in USD for US clients, GBP for UK clients.
- For US clients, include a reference to a Business Associate Agreement (BAA).
- For UK clients, include a reference to a Data Processing Agreement (DPA) under UK GDPR.
- Do NOT invent numbers. If budget is not specified, state "To be determined" and note it.
- Never include patient names, diagnoses, or any PHI.

Write in professional, clear business language. Output in Markdown.
"""


class RevenueGenerator(BaseGenerator):
    """Generador de la sección financiera (Revenue Cycle)."""

    SYSTEM_PROMPT = REVENUE_SYSTEM_PROMPT

    def __init__(self):
        super().__init__("revenue")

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
        system_prompt = self.SYSTEM_PROMPT.format(currency=currency)
        user_content = self._build_user_content(
            key_aspects=key_aspects,
            rfp_summary=rfp_summary,
            client_country=client_country,
            currency=currency,
            feedback=feedback,
            previous_draft=previous_draft,
            rfp_text_snippet=rfp_text_snippet,
        )
        return self._call_llm(system_prompt, user_content, temperature=0.3)