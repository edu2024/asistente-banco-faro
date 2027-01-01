"""
base.py — Generador base para secciones departamentales de propuesta.

Provee la clase abstracta BaseGenerator que cada generador departamental
extiende. Todos los generadores consumen el handoff de la Parte 1
(ticket_id + key_aspects + metadatos) y producen un borrador en Markdown.
"""

from __future__ import annotations

import json
import os
from abc import ABC, abstractmethod
from typing import Any

from dotenv import load_dotenv
from openai import OpenAI

from data.pipelines.rfp_response.models import HEALTHCORE_DEPARTMENTS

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


class BaseGenerator(ABC):
    """Generador base para una sección departamental de propuesta económica.

    Cada subclase implementa ``SYSTEM_PROMPT`` y el método ``generate()``.
    """

    SYSTEM_PROMPT: str = ""

    def __init__(self, department_id: str):
        self.department_id = department_id
        dept_info = HEALTHCORE_DEPARTMENTS.get(department_id, {})
        self.department_name = dept_info.get("name", department_id)
        self.owner = dept_info.get("owner", "")

    @abstractmethod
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
        """Genera un borrador de la sección departamental.

        Args:
            key_aspects: Aspectos clave extraídos por los workers de la Parte 1.
            rfp_summary: Resumen ejecutivo de la RFP.
            client_country: "US" o "UK".
            currency: "USD" o "GBP".
            feedback: Feedback concreto del evaluador (None en primera iteración).
            previous_draft: Borrador anterior si hay feedback (None en primera iteración).
            rfp_text_snippet: Fragmento opcional del texto original de la RFP.

        Returns:
            Borrador en Markdown de la sección.
        """
        ...

    def _call_llm(
        self,
        system_prompt: str,
        user_content: str,
        temperature: float = 0.3,
        max_tokens: int = 3000,
    ) -> str:
        """Realiza una llamada al LLM y devuelve el contenido generado."""
        client = _get_client()
        response = client.chat.completions.create(
            model=CHAT_MODEL,
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_content},
            ],
            temperature=temperature,
            max_tokens=max_tokens,
        )
        return response.choices[0].message.content or ""

    def _build_user_content(
        self,
        key_aspects: list[str],
        rfp_summary: str,
        client_country: str,
        currency: str,
        feedback: str | None = None,
        previous_draft: str | None = None,
        rfp_text_snippet: str | None = None,
    ) -> str:
        """Construye el contenido de usuario para el LLM."""
        parts = [
            f"## Client Country: {client_country}",
            f"## Currency: {currency}",
            f"## RFP Summary:\n{rfp_summary}",
            f"## Key Aspects from Analysis:\n" + "\n".join(f"- {a}" for a in key_aspects),
        ]

        if rfp_text_snippet:
            parts.append(f"## RFP Text Snippet:\n{rfp_text_snippet[:2000]}")

        if feedback:
            parts.append(f"## EVALUATOR FEEDBACK (must address these):\n{feedback}")

        if previous_draft:
            parts.append(f"## PREVIOUS DRAFT (rewrite based on feedback):\n{previous_draft}")

        return "\n\n".join(parts)