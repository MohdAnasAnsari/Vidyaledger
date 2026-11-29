"""HTML → PDF with WeasyPrint. Fonts (Noto Sans + Noto Sans Devanagari) are bundled in
app/fonts so Hindi names shape correctly on any host (brief §2)."""

from pathlib import Path
from typing import Any

from jinja2 import Environment, FileSystemLoader, select_autoescape

APP_DIR = Path(__file__).resolve().parents[2]
TEMPLATES_DIR = APP_DIR / "templates" / "pdf"
FONTS_DIR = APP_DIR / "fonts"

_env = Environment(
    loader=FileSystemLoader(TEMPLATES_DIR),
    autoescape=select_autoescape(["html"]),
    trim_blocks=True,
    lstrip_blocks=True,
)


def render_html(template: str, context: dict[str, Any]) -> str:
    return _env.get_template(template).render(**context)


def render_pdf(template: str, context: dict[str, Any]) -> bytes:
    # Imported lazily: WeasyPrint loads Pango at import time and is only needed here.
    from weasyprint import HTML
    from weasyprint.text.fonts import FontConfiguration

    font_config = FontConfiguration()
    document = HTML(string=render_html(template, context), base_url=f"{FONTS_DIR}/")
    pdf: bytes = document.write_pdf(font_config=font_config)
    return pdf
