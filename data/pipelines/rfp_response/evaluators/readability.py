"""
readability.py — Evaluador de legibilidad.

Calcula métricas de legibilidad (Flesch-Kincaid, Coleman-Liau, etc.)
sobre el borrador generado. Usa una implementación simplificada que no
depende de py-readability-metrics para evitar problemas de instalación.
"""

from __future__ import annotations

import math
import re
from typing import Any

from data.pipelines.rfp_response.models import ReadabilityResult


def _count_syllables(word: str) -> int:
    """Cuenta sílabas aproximadas en una palabra (inglés)."""
    word = word.lower().strip()
    if not word:
        return 1
    # Eliminar 'e' final silenciosa
    if word.endswith("e") and len(word) > 2:
        word = word[:-1]
    vowels = "aeiouy"
    count = 0
    prev_vowel = False
    for ch in word:
        is_vowel = ch in vowels
        if is_vowel and not prev_vowel:
            count += 1
        prev_vowel = is_vowel
    return max(count, 1)


def _flesch_reading_ease(text: str) -> float:
    """Calcula el índice Flesch Reading Ease."""
    sentences = re.split(r"[.!?]+", text)
    sentence_count = max(len([s for s in sentences if s.strip()]), 1)
    words = text.split()
    word_count = max(len(words), 1)
    syllables = sum(_count_syllables(w) for w in words)
    return 206.835 - 1.015 * (word_count / sentence_count) - 84.6 * (syllables / word_count)


def _coleman_liau_index(text: str) -> float:
    """Calcula el índice Coleman-Liau."""
    sentences = re.split(r"[.!?]+", text)
    sentence_count = max(len([s for s in sentences if s.strip()]), 1)
    words = text.split()
    word_count = max(len(words), 1)
    letters = sum(1 for ch in text if ch.isalpha())
    L = (letters / word_count) * 100  # noqa: N806
    S = (sentence_count / word_count) * 100  # noqa: N806
    return 0.0588 * L - 0.296 * S - 15.8


def evaluate_readability(draft: str) -> ReadabilityResult:
    """Evalúa la legibilidad de un borrador de propuesta.

    Returns:
        ReadabilityResult con score (Flesch, 0-100, más alto = más legible)
        y detalles adicionales.
    """
    words = draft.split()
    word_count = len(words)
    sentences = re.split(r"[.!?]+", draft)
    sentence_count = len([s for s in sentences if s.strip()])

    fres = _flesch_reading_ease(draft)
    cli = _coleman_liau_index(draft)

    details: dict[str, Any] = {
        "word_count": word_count,
        "sentence_count": sentence_count,
        "flesch_reading_ease": round(fres, 2),
        "coleman_liau_index": round(cli, 2),
    }

    # Umbral: Flesch >= 25 es aceptable para documentos comerciales formales
    passed = fres >= 25.0

    return ReadabilityResult(
        passed=passed,
        score=round(fres, 2),
        details=details,
    )