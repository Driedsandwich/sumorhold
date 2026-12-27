"""Render the self-contained browser workspace and its offline sample."""

from html import escape
import json
from pathlib import Path

import pymupdf

from app_info import MCP_KEY, REPO_URL, TOOL_NAME


WEB = Path(__file__).resolve().parent


def home_html(max_results: int, sample: dict | None = None) -> str:
    palettes = []
    for number in (1, 2, 3):
        stylesheet = (WEB / "palettes" / f"palette_{number}.css").read_text(encoding="utf-8")
        palettes.append(stylesheet.replace(":root {", f"body.palette-{number} {{", 1))
    html = (WEB / "index.html").read_text(encoding="utf-8")
    return (html.replace("/* PALETTES */", "\n".join(palettes))
            .replace("{{MCP_KEY}}", escape(MCP_KEY))
            .replace("{{REPO_URL}}", escape(REPO_URL))
            .replace("{{TOOL_NAME}}", escape(TOOL_NAME))
            .replace("{{MAX_RESULTS}}", str(max_results))
            .replace("{{SAMPLE_JSON}}", json.dumps(sample, separators=(",", ":")).replace("<", "\\u003c")))


def page_geometry(pdf: bytes, pages: list[int]) -> str:
    """Describe how unrotated PDF points map to rendered pixels. Caller holds PDF_LOCK."""
    geometry = {}
    with pymupdf.open(stream=pdf, filetype="pdf") as document:
        for number in pages:
            page = document[number - 1]
            geometry[number] = [page.rect.width, page.rect.height, page.rotation]
    return json.dumps(geometry, separators=(",", ":"))
