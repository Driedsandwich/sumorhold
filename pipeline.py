"""Shared processing pipeline for HTTP, MCP, and offline evaluation."""

from dataclasses import asdict
from threading import Lock

from extract import ExtractionError, extract_grids
from rules import DEFAULT_RULES, LayoutRules
from structure import HeaderProposer, infer_structure
from verify import VerifiedTable, verify_table


MAX_PDF_BYTES = 10 * 1024 * 1024
PDF_LOCK = Lock()  # PyMuPDF calls share process state even across separate documents.


def process_pdf(
    pdf: bytes, proposer: HeaderProposer | None = None, *, rules: LayoutRules = DEFAULT_RULES,
) -> tuple[list[VerifiedTable], list[dict]]:
    if len(pdf) > MAX_PDF_BYTES:
        raise ExtractionError("The PDF exceeds the 10 MiB limit", code="pdf_too_large")
    with PDF_LOCK:
        grids = extract_grids(pdf, rules)
    tables = []
    trace = []
    for grid in grids:
        trace.append({"step": "extract", "table": grid.number, "page": grid.page, "bbox": grid.bbox,
                      "candidate_rows": len(grid.rows), "amount_columns": len(grid.right_edges)})
        structured = infer_structure(grid, proposer, rules=rules)
        trace.append({"step": "structure", "table": grid.number, "method": structured.header_method,
                      "unit": structured.unit, "unit_evidence": structured.unit_evidence})
        verified = verify_table(structured)
        counts = verified.status_counts
        trace.append({"step": "verify", "table": grid.number, "arithmetic": asdict(verified.arithmetic),
                      "cells": len(verified.cells), "held": counts["held"], "status_counts": counts})
        tables.append(verified)
    return tables, trace
