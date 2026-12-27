"""Local statement inputs and the two reproducible starting conditions."""

from dataclasses import dataclass
from pathlib import Path
from typing import Literal, get_args

import pymupdf

from extract import ExtractionError, page_lines, table_titles
from pipeline import PDF_LOCK
from rules import DEFAULT_RULES, LayoutRules, RulePatch


ROOT = Path(__file__).resolve().parents[1]
MONTHS = ("202407", "202411", "202503", "202508", "202606", "202609")
ScenarioName = Literal["footnote_drift", "heading_rename"]
SCENARIOS = get_args(ScenarioName)
RENAMED_HEADING = "Interval"
NO_FOOTNOTE_RULES = LayoutRules(footnote=None)


@dataclass(frozen=True)
class Statement:
    month: str
    name: str
    pdf: bytes


@dataclass(frozen=True)
class Scenario:
    name: ScenarioName
    target: Statement
    references: tuple[Statement, ...]
    origin: Literal["saved", "injected_fault"]
    description: str


def pdf_path(month: str) -> Path:
    return ROOT / ("data" if month == "202411" else "heldout") / f"mts_{month}.pdf"


def load_statement(month: str) -> Statement:
    path = pdf_path(month)
    return Statement(month, path.name, path.read_bytes())


def initial_rules(name: ScenarioName) -> LayoutRules:
    return NO_FOOTNOTE_RULES if name == "footnote_drift" else DEFAULT_RULES


def load_scenario(name: ScenarioName) -> Scenario:
    if name == "footnote_drift":
        return Scenario(
            name, load_statement("202503"), (load_statement("202411"),), "saved",
            "Original Treasury PDFs. The experiment starts with superscript footnote recognition deliberately disabled.",
        )
    original = load_statement("202508")
    altered = Statement(original.month, "mts_202508.heading_rename.pdf", make_heading_copy(original.pdf))
    return Scenario(
        name, altered, tuple(load_statement(month) for month in MONTHS if month != original.month), "injected_fault",
        "In-memory copy of the August 2025 PDF. Its Table 1 Period heading was replaced with Interval.",
    )


def make_heading_copy(pdf: bytes) -> bytes:
    """Redact the isolated heading and insert replacement text at its original baseline."""
    with PDF_LOCK, pymupdf.open(stream=pdf, filetype="pdf") as document:
        for page in document:
            lines = page_lines(page)
            titles = table_titles(lines)
            for position, (start, number) in enumerate(titles):
                if number != 1:
                    continue
                end = titles[position + 1][0] if position + 1 < len(titles) else len(lines)
                matches = [word for line in lines[start + 1:end] for word in line.words if word.text == "Period"]
                if len(matches) != 1:
                    break
                box = pymupdf.Rect(matches[0].bbox)
                spans = [span for block in page.get_text("dict", clip=box)["blocks"]
                         for line in block.get("lines", ()) for span in line["spans"]]
                if len(spans) != 1 or spans[0]["text"].strip() != "Period":
                    break
                span = spans[0]
                page.add_redact_annot(box)
                page.apply_redactions(images=0, graphics=0)
                page.insert_text(span["origin"], RENAMED_HEADING, fontsize=span["size"], fontname="hebo")
                return document.tobytes()
    raise ExtractionError("The expected August 2025 Table 1 heading could not be isolated")


def control_patch(rules: LayoutRules) -> RulePatch:
    return RulePatch(base_sha256=rules.digest, table_1_headings=(RENAMED_HEADING,))
