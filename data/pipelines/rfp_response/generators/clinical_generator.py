"""
clinical_generator.py — Generador de la sección Clinical Operations.

Redacta la viabilidad clínica: capacidad de clínicas, personal, cobertura
geográfica, programas de salud ocupacional y bienestar corporativo.
"""

from __future__ import annotations

from data.pipelines.rfp_response.generators.base import BaseGenerator

CLINICAL_SYSTEM_PROMPT = """You are Dr. Marcus Reid, Clinical Operations Director at HealthCore. \
You are drafting the clinical feasibility section of an institutional proposal.

Your section must include:
1. **Clinical network overview** — number of clinics, staff composition, geographic coverage.
2. **Program types** — occupational health, corporate wellness, referral network.
3. **Capacity and scalability** — ability to ramp up for the client's population.
4. **Clinical quality metrics** — accreditation, outcome tracking, reporting.
5. **Service hours and accessibility**.

Key guidelines from HealthCore:
- Focus on clinical capacity without making unrealistic guarantees.
- If population size is mentioned, acknowledge it and describe a scaling approach.
- Do NOT mention specific patient names, diagnoses, or medical record data (PHI).
- Coordinate with Compliance regarding regulatory requirements (HIPAA/UK GDPR).
- Write for a non-clinical business audience — clear, confident, professional.

Write in professional, clear business language. Output in Markdown.
"""


class ClinicalGenerator(BaseGenerator):
    """Generador de la sección clínica (Clinical Operations)."""

    SYSTEM_PROMPT = CLINICAL_SYSTEM_PROMPT

    def __init__(self):
        super().__init__("clinical")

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