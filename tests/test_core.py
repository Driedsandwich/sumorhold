from collections import Counter
from dataclasses import replace
from decimal import Decimal
import json
from pathlib import Path

import pymupdf
import pytest

from eval.run import compare, hold_disagreements, load_oracle, pipeline_rows
from extract import Line, TextSpan, Word, extract_grids, match_footnote, raised_footnotes
from pipeline import process_pdf
from render import document_html, table_json
from structure import USD_MILLIONS, infer_structure
from verify import parse_number, verify_table


DATA = Path(__file__).resolve().parents[1] / "data"
HELDOUT = DATA.parent / "heldout"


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
    assert fourth["bbox"][1] < y0 < y1 < fourth["bbox"][3]
    withheld = next(row for row in fourth["rows"] if row["row_header_path"][-1] == "Withheld")
    assert withheld["cells"][1]["bbox_kind"] == "inferred_slot"
    assert withheld["cells"][1]["kind"] == "blank"


def test_cell_status_tracks_successful_equations_and_table_counts(pdf):
    tables, trace = process_pdf(pdf)
    for table, step in zip(tables, (step for step in trace if step["step"] == "verify"), strict=True):
        payload = table_json(table)
        counts = Counter(cell["status"] for row in payload["rows"] for cell in row["cells"])
        assert set(payload["status_counts"]) == {"arithmetic_checked", "read_unchecked", "held"}
        assert payload["status_counts"] == step["status_counts"] == {status: counts[status] for status in payload["status_counts"]}
        for row in payload["rows"]:
            for cell in row["cells"]:
                assert bool(cell["arithmetic_checks"]) == (cell["status"] == "arithmetic_checked")
                for check in cell["arithmetic_checks"]:
                    total = payload["rows"][check["total_row_index"]]["cells"][check["total_column_index"]]
                    assert check["total_row_header_path"] == total["row_header_path"]
                    assert check["total_column_header_path"] == total["column_header_path"]
                    assert check["role"] == ("total" if cell is total else "component")
                    assert any(ref["role"] == "total" and ref["description"] == check["description"]
                               for ref in total["arithmetic_checks"])
    first = table_json(tables[0])
    october = next(row for row in first["rows"] if row["row_header_path"] == ["FY 2024", "October"])["cells"][0]
    assert {tuple(ref["total_row_header_path"]) for ref in october["arithmetic_checks"]} == {
        ("FY 2024", "October"), ("FY 2024", "Year-to-Date"),
    }
    fourth = table_json(tables[1])
    withheld = next(row for row in fourth["rows"] if row["row_header_path"][-1] == "Withheld")
    assert withheld["cells"][1]["status"] == "read_unchecked"


@pytest.mark.parametrize("month,raw,value,kind", [
    ("202606", "1169,738", 169738, "number"),
    ("202606", "1-5,601", -5601, "number"),
    ("202503", "11,479", 1479, "number"),
    ("202503", "1(**)", None, "below_threshold"),
])
def test_raised_numeric_footnote_on_original_pdf(month, raw, value, kind):
    pdf = (HELDOUT / f"mts_{month}.pdf").read_bytes()
    fourth = table_json(process_pdf(pdf)[0][1])
    cells = [cell for row in fourth["rows"] for cell in row["cells"]
             if cell["source_text"] == raw and cell["footnote_evidence"]]
    assert cells
    for cell in cells:
        assert (cell["value"], cell["kind"], cell["footnote"]) == (value, kind, "1")
        assert cell["status"] != "held"
        assert cell["bbox_kind"] == "text"
        evidence = cell["footnote_evidence"]
        assert evidence["marker"]["size"] < evidence["amount"]["size"]
        assert evidence["marker"]["baseline"] < evidence["amount"]["baseline"]
    assert fourth["rows"][-1]["row_header_path"][-1] == "Total -- Off-Budget"


@pytest.mark.parametrize("size,baseline,offset", [(7, 98, 0), (4, 100, 0), (4, 98, 3)])
def test_numeric_prefix_with_incomplete_span_evidence_is_held(pdf, size, baseline, offset):
    marker = TextSpan("1", (200, 93, 202, 101), size, baseline)
    amount = TextSpan("169,738", (202 + offset, 93, 229, 103), 7, 100)
    bbox = (200, 93, 229, 103)
    evidence = match_footnote("1169,738", bbox, raised_footnotes([(marker, amount)]))
    assert evidence is None
    grid = extract_grids(pdf)[0]
    row = grid.rows[1]
    candidate = replace(row.cells[0], raw="1169,738", bbox=bbox, raised_footnote=evidence)
    row = replace(row, cells=(candidate, *row.cells[1:]))
    table = verify_table(infer_structure(replace(grid, rows=(grid.rows[0], row, *grid.rows[2:]))))
    cell = table_json(table)["rows"][1]["cells"][0]
    assert cell["status"] == "held"
    assert cell["footnote"] is None and cell["footnote_evidence"] is None
    assert cell["source_text"] == "1169,738" and cell["value"] is None
    assert parse_number("11,479").value == Decimal(11479)


def test_wrong_unit_holds_cells(pdf):
    grid = extract_grids(pdf)[0]
    unit = Line((Word("[$ thousands]", grid.headers[0].bbox),))
    table = verify_table(infer_structure(replace(grid, headers=(unit, *grid.headers[1:]))))
    assert table.structured.unit is None
    assert all(cell.status == "held" and any("unit" in reason for reason in cell.reasons) for cell in table.cells.values())
    html = document_html([table])
    assert 'class="held"' in html
    assert '<span class="cell-status">Held for review</span>' in html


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
    october = next(row for row in table["rows"] if row["row_header_path"] == ["FY 2024", "October"])["cells"][0]
    for cell in (target, october):
        assert all(check["total_row_header_path"] != ["FY 2024", "Year-to-Date"]
                   or check["total_column_header_path"] != ["Receipts"] for check in cell["arithmetic_checks"])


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
    assert incorrect[0].observed.cell.arithmetic_checks
    assert table_json(table)["rows"][1]["cells"][0]["page"] == 5
