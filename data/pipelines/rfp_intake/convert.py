"""
convert.py — Conversor PDF → Markdown usando MarkItDown.

Parte del pipeline rfp_intake. Todo PDF debe convertirse a Markdown
antes de ser procesado por agentes. Nunca se envía un PDF raw a un LLM.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Optional

from markitdown import MarkItDown


def pdf_to_markdown(
    pdf_path: str | Path,
    output_dir: str | Path | None = None,
) -> str:
    """
    Convierte un PDF a Markdown usando MarkItDown.

    Args:
        pdf_path: Ruta al archivo PDF.
        output_dir: Directorio opcional donde guardar el .md resultante.
                   Si no se provee, se guarda junto al PDF con extensión .md.

    Returns:
        Ruta absoluta al archivo .md generado.

    Raises:
        FileNotFoundError: Si el PDF no existe.
        ValueError: Si la conversión falla.
    """
    pdf_path = Path(pdf_path)
    if not pdf_path.exists():
        raise FileNotFoundError(f"PDF no encontrado: {pdf_path}")

    md = MarkItDown()
    result = md.convert(str(pdf_path))
    markdown_content = result.text_content

    if not markdown_content or not markdown_content.strip():
        raise ValueError(f"La conversión de {pdf_path} produjo contenido vacío")

    # Determinar ruta de salida
    if output_dir:
        output_dir = Path(output_dir)
        output_dir.mkdir(parents=True, exist_ok=True)
        md_path = output_dir / f"{pdf_path.stem}.md"
    else:
        md_path = pdf_path.with_suffix(".md")

    with open(md_path, "w", encoding="utf-8") as f:
        f.write(markdown_content)

    return str(md_path.resolve())


def get_markdown_path(pdf_path: str | Path) -> str:
    """Devuelve la ruta del .md asociado a un PDF."""
    return str(Path(pdf_path).with_suffix(".md"))