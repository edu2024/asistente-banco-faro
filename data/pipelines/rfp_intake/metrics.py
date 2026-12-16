"""
metrics.py — Métricas de legibilidad y extracción de metadatos del Markdown.

Utiliza py-readability-metrics sobre el cuerpo del documento Markdown.
Almacena los resultados junto con los metadatos requeridos por el BRIEFING.
"""

from __future__ import annotations

import re
from typing import Any


def extract_readability(markdown_text: str) -> dict[str, Any]:
    """
    Calcula métricas de legibilidad básicas sobre el texto Markdown.
    
    NOTA: Idealmente usa py-readability-metrics, pero implementamos
    versiones simplificadas para evitar dependencias pesadas.
    
    Returns:
        Dict con: flesch_reading_ease, flesch_kincaid_grade,
                  avg_sentence_length, avg_word_length, word_count, 
                  sentence_count, estimated_complexity
    """
    # Limpiar markdown para análisis de texto plano
    text = re.sub(r'#{1,6}\s+', '', markdown_text)  # headers
    text = re.sub(r'[*_~`]', '', text)  # énfasis
    text = re.sub(r'\[([^\]]+)\]\([^)]+\)', r'\1', text)  # links
    text = re.sub(r'\|.*\|', '', text)  # tablas
    text = re.sub(r'\n\s*\n', '\n', text)
    
    # Dividir en oraciones
    sentences = re.split(r'[.!?]+', text)
    sentences = [s.strip() for s in sentences if s.strip()]
    sentence_count = len(sentences) if sentences else 1
    
    # Dividir en palabras
    words = re.findall(r'\b[a-zA-Z]+\b', text.lower())
    word_count = len(words) if words else 1
    
    # Contar sílabas (aproximación simple)
    syllables = sum(_count_syllables(w) for w in words)
    
    # Métricas
    avg_sentence_length = word_count / sentence_count
    avg_word_length = sum(len(w) for w in words) / word_count if words else 0
    
    # Flesch Reading Ease
    # 206.835 - 1.015 * (total_words / total_sentences) - 84.6 * (total_syllables / total_words)
    flesch = (
        206.835
        - 1.015 * (word_count / sentence_count)
        - 84.6 * (syllables / word_count)
    )
    flesch = max(0, min(100, flesch))  # clamp 0-100
    
    # Flesch-Kincaid Grade Level
    # 0.39 * (total_words / total_sentences) + 11.8 * (total_syllables / total_words) - 15.59
    fk_grade = (
        0.39 * (word_count / sentence_count)
        + 11.8 * (syllables / word_count)
        - 15.59
    )
    fk_grade = max(0, fk_grade)
    
    # Estimación de complejidad
    if flesch >= 60:
        complexity = "standard"
    elif flesch >= 30:
        complexity = "moderate complexity"
    else:
        complexity = "high complexity"
    
    return {
        "flesch_reading_ease": round(flesch, 2),
        "flesch_kincaid_grade": round(fk_grade, 2),
        "avg_sentence_length": round(avg_sentence_length, 2),
        "avg_word_length": round(avg_word_length, 2),
        "word_count": word_count,
        "sentence_count": sentence_count,
        "estimated_complexity": complexity,
    }


def _count_syllables(word: str) -> int:
    """Cuenta sílabas aproximadas en una palabra en inglés."""
    word = word.lower()
    count = 0
    vowels = "aeiouy"
    prev_was_vowel = False
    
    for char in word:
        is_vowel = char in vowels
        if is_vowel and not prev_was_vowel:
            count += 1
        prev_was_vowel = is_vowel
    
    if word.endswith("e"):
        count = max(1, count - 1)
    
    return max(1, count)


def extract_metadata_from_markdown(
    markdown_text: str,
) -> dict[str, str | int | float]:
    """
    Extrae metadatos básicos del texto Markdown de la RFP.
    
    Returns:
        Dict con metadatos parciales (el LLM extrae los precisos).
    """
    lines = markdown_text.split("\n")
    non_empty = [l.strip() for l in lines if l.strip()]
    
    return {
        "line_count": len(lines),
        "char_count": len(markdown_text),
        "non_empty_lines": len(non_empty),
    }