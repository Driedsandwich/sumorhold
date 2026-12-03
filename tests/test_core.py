from dataclasses import replace
from decimal import Decimal
import json
from pathlib import Path

import pymupdf
import pytest

from eval.run import compare, hold_disagreements, load_oracle, pipeline_rows
from extract import Line, Word, extract_grids
from pipeline import process_pdf
from render import table_json
from structure import USD_MILLIONS, infer_structure
from verify import parse_number, verify_table


DATA = Path(__file__).resolve().parents[1] / "data"


@pytest.fixture(scope="module")
def pdf():
    return (DATA / "mts_202411.pdf").read_bytes()


@pytest.mark.parametrize("raw, kind, value, marker", [
    ("−1,234", "number", Decimal(-1234), None),
    ("($1,234.50)†", "number", Decimal("-1234.50"), "†"),
    ("35 (1)", "number", Decimal(35), "(1)"),
    ("", "blank", None, None),
    ("—", "dash", None, None),
    ("......", "no_transactions", None, None),
    ("(**)", "below_threshold", None, "(**)"),
    ("12,34", "invalid", None, None),
])
def test_amount_tokens(raw, kind, value, marker):
    parsed = parse_number(raw)
    assert (parsed.kind, parsed.value, parsed.footnote) == (kind, value, marker)


def test_fixture_has_multilevel_paths_and_provenance(pdf):
    tables, _ = process_pdf(pdf)
    first, fourth = map(table_json, tables)
    assert [first["number"], fourth["number"]] == [1, 4]
    assert first["unit_evidence"]["text"] == "[$ millions]"
    octobers = [row["cells"][0] for row in first["rows"] if row["row_header_path"][-1] == "October"]
    assert [cell["row_header_path"] for cell in octobers] == [["FY 2024", "October"], ["FY 2025", "October"]]
    assert [cell["value"] for cell in octobers] == [403434, 326770]
    hospital = next(row for row in fourth["rows"] if row["row_header_path"][-2:] == [
        "Federal Hospital Insurance Trust Fund:", "Federal Insurance Contributions Act Taxes",
    ])
    prior_refunds = hospital["cells"][7]
    assert prior_refunds["column_header_path"] == ["Prior Fiscal Year to Date", "Refunds (Deduct)"]
    assert prior_refunds["unit"] == USD_MILLIONS
    assert prior_refunds["source_text"] == "......"
    assert prior_refunds["page"] == 10 and prior_refunds["bbox_kind"] == "text"
    x0, y0, x1, y1 = prior_refunds["bbox"]
    assert x0 < x1 and y0 < y1
    withheld = next(row for row in fourth["rows"] if row["row_header_path"][-1] == "Withheld")
    assert withheld["cells"][1]["bbox_kind"] == "inferred_slot"
    assert withheld["cells"][1]["kind"] == "blank"


def test_wrong_unit_holds_cells(pdf):
    grid = extract_grids(pdf)[0]
    unit = Line((Word("[$ thousands]", grid.headers[0].bbox),))
    table = verify_table(infer_structure(replace(grid, headers=(unit, *grid.headers[1:]))))
    assert table.structured.unit is None
    assert all(cell.status == "held" and any("unit" in reason for reason in cell.reasons) for cell in table.cells.values())


def test_bad_proposal_falls_back_and_valid_proposal_can_supply_relationships(pdf):
    grid = extract_grids(pdf)[0]
    reference = infer_structure(grid)

    class Proposer:
        def __init__(self, payload):
            self.payload = payload

        def propose(self, evidence):
            assert not hasattr(evidence, "cells")
            return json.dumps(self.payload)

    payload = {"row_parents": [row.ancestors[-1] if row.ancestors else None for row in reference.rows],
               "column_parents": [None] * 3}
    assert infer_structure(grid, Proposer(payload)).header_method == "schema_validated_proposal"
    for invalid in ({**payload, "value": 0}, {**payload, "row_parents": [0] * len(reference.rows)}):
        inferred = infer_structure(grid, Proposer(invalid))
        assert inferred.header_method == "geometry_after_rejected_proposal"
        assert inferred.rows == reference.rows


def test_mutated_total_is_held(pdf):
    with pymupdf.open(stream=pdf, filetype="pdf") as document:
        page = document[4]
        original = next(word for word in page.get_text("words") if word[4] == "4,918,104")
        box = pymupdf.Rect(original[:4])
        page.add_redact_annot(box)
        page.apply_redactions(images=0, graphics=0)
        font = pymupdf.Font("tiro")
        changed = "4,919,104"
        x = box.x1 - font.text_length(changed, fontsize=7)
        page.insert_text((x, box.y0 + font.ascender * 7), changed, fontsize=7, fontname="tiro")
        tampered = document.tobytes()
    tables, _ = process_pdf(tampered)
    table = table_json(tables[0])
    target = next(row for row in table["rows"] if row["row_header_path"] == ["FY 2024", "Year-to-Date"])["cells"][0]
    assert target["source_text"] == changed
    assert target["page"] == 5 and target["bbox_kind"] == "text"
    assert target["status"] == "held"
    assert any("component sum" in reason for reason in target["reasons"])


def test_offline_disagreement_adds_hold_after_local_checks(pdf):
    table = process_pdf(pdf)[0][0]
    oracle = load_oracle(DATA / "api_mts_table_1_202411.json", 1)
    expected = oracle[1]
    oracle[1] = replace(expected, amounts=(expected.amounts[0] + 2, *expected.amounts[1:]))
    comparisons, _ = compare(pipeline_rows(table), oracle, 1, table.rounding, table.threshold)
    incorrect = [comparison for comparison in comparisons if not comparison.value_ok]
    assert len(incorrect) == 1
    assert not incorrect[0].held_before_oracle
    hold_disagreements(comparisons)
    assert incorrect[0].observed.cell.status == "held"
    assert table_json(table)["rows"][1]["cells"][0]["page"] == 5
