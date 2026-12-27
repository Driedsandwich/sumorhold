"""Offline comparison against the supplied Fiscal Data snapshots."""

from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from contextlib import redirect_stdout
from dataclasses import dataclass
from decimal import Decimal, ROUND_HALF_UP
from itertools import takewhile
import json
from pathlib import Path
import re
from statistics import median
import sys
from typing import TYPE_CHECKING

import pymupdf

# Support both `python eval/run.py` and `python -m eval.run` from a checkout.
ROOT = Path(__file__).resolve().parents[1]
if __package__ in (None, ""):
    sys.path.insert(0, str(ROOT))

if TYPE_CHECKING:
    from verify import Cell, Parsed, VerifiedTable


T1_FIELDS = tuple(zip(
    ("current_month_gross_rcpt_amt", "current_month_gross_outly_amt", "current_month_dfct_sur_amt"),
    (("Receipts",), ("Outlays",), ("Deficit/Surplus (-)",)), strict=True,
))
T4_FIELDS = tuple(
    (f"{prefix}_{amount}", (period, leaf))
    for prefix, period in (("current_month", "This Month"), ("current_fytd", "Current Fiscal Year to Date"),
                           ("prior_fytd", "Prior Fiscal Year to Date"))
    for amount, leaf in (("gross_rcpt_amt", "Gross Receipts"), ("refund_amt", "Refunds (Deduct)"),
                         ("net_rcpt_amt", "Receipts"))
)
FIELDS = {1: T1_FIELDS, 4: T4_FIELDS}
MONTHS = {"202411": "data", "202503": "heldout", "202606": "heldout", "202609": "heldout", "202508": "heldout", "202407": "heldout"}
METHODS = ("Pipeline", "PyMuPDF raw", "PyMuPDF find_tables")


@dataclass(frozen=True)
class OracleRow:
    path: tuple[str, ...]
    amounts: tuple[Decimal | None, ...]


@dataclass(frozen=True)
class BaselineAmount:
    kind: str
    value: Decimal | None = None


@dataclass
class Observed:
    raw: str
    parsed: Parsed | BaselineAmount
    column_path: tuple[str, ...]
    cell: Cell | None = None


@dataclass(frozen=True)
class OutputRow:
    path: tuple[str, ...]
    cells: tuple[Observed, ...]


@dataclass(frozen=True)
class Comparison:
    row: OracleRow
    column: tuple[str, ...]
    expected: Decimal | None
    observed: Observed | None
    value_ok: bool
    row_ok: bool
    column_ok: bool
    held_before_oracle: bool

    @property
    def headers_ok(self) -> bool:
        return self.row_ok and self.column_ok

    @property
    def value_and_headers_ok(self) -> bool:
        return self.value_ok and self.headers_ok


def load_oracle(path: Path, number: int) -> list[OracleRow]:
    records = json.loads(path.read_text(encoding="utf-8"), parse_float=Decimal)["data"]
    by_id = {record["classification_id"]: record for record in records}

    def path_for(record: dict) -> tuple[str, ...]:
        parts = []
        while True:
            parts.append(record["classification_desc"])
            if record["parent_id"] in (None, "null"):
                return tuple(reversed(parts))
            record = by_id[record["parent_id"]]

    def amount_of(value: str | int | Decimal | None) -> Decimal | None:
        return None if value in (None, "null") else Decimal(value) / 1_000_000

    return [OracleRow(path_for(row), tuple(amount_of(row[field]) for field, _ in FIELDS[number]))
            for row in sorted(records, key=lambda row: int(row["print_order_nbr"]))]


def pipeline_rows(table: VerifiedTable) -> list[OutputRow]:
    structure = table.structured
    rows = []
    for row in structure.rows:
        cells = ()
        if row.has_cells:
            cells = tuple(Observed(cell.candidate.raw, cell.parsed, path, cell)
                          for col, path in enumerate(structure.columns) if (cell := table.cells.get((row.index, col))))
        rows.append(OutputRow(row.path, cells))
    return rows


def target_regions(document: pymupdf.Document) -> dict[int, tuple[int, float, float]]:
    regions = {}
    for page in document:
        titles = sorted((block[1], int(match[1])) for block in page.get_text("blocks")
                        if (match := re.match(r"Table\s+(\d+)\.\s", block[4].lstrip())))
        for index, (top, number) in enumerate(titles):
            if number in FIELDS:
                bottom = titles[index + 1][0] if index + 1 < len(titles) else page.rect.y1
                regions[number] = (page.number, top, bottom)
    return regions


def table_fragments(page: pymupdf.Page, top: float, bottom: float) -> list[pymupdf.table.Table]:
    with redirect_stdout(sys.stderr):
        fragments = page.find_tables().tables
    return sorted((fragment for fragment in fragments if top <= fragment.bbox[1] < bottom),
                  key=lambda fragment: fragment.bbox[1])


def split_fragments(fragments: list[pymupdf.table.Table]) -> tuple[list[pymupdf.table.Table], pymupdf.table.Table]:
    body = max(fragments, key=lambda fragment: fragment.row_count)
    return [fragment for fragment in fragments if fragment.bbox[3] <= body.bbox[1]], body


def parse_baseline_amount(raw: str) -> BaselineAmount:
    text = raw.strip()
    if not text:
        return BaselineAmount("blank")
    if text in {"-", "–", "—", "−"}:
        return BaselineAmount("dash")
    if re.fullmatch(r"\.{3,}|…+", text):
        return BaselineAmount("no_transactions")
    if re.fullmatch(r"\(\s*\*\*\s*\)", text):
        return BaselineAmount("below_threshold")
    suffix = re.search(r"\s*(?:\*+|[†‡¹²³⁰⁴⁵⁶⁷⁸⁹]+|\[\d+\]|\(\d+\))$", text)
    if suffix and suffix.start() > 0:
        text = text[:suffix.start()]
    text = re.sub(r"\s+", "", text).replace("−", "-")
    negative = text.startswith("(") and text.endswith(")")
    if negative:
        text = text[1:-1]
    text = re.sub(r"^([+-]?)\$", r"\1", text)
    if not re.fullmatch(r"[+-]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?", text, re.ASCII):
        return BaselineAmount("invalid")
    if negative and text.startswith(("+", "-")):
        return BaselineAmount("invalid")
    value = Decimal(text.replace(",", ""))
    return BaselineAmount("number", -value if negative else value)


def extracted_rows(matrix: list[list[str | None]], paths: list[tuple[str, ...]]) -> list[OutputRow]:
    rows = []
    for label, *values in matrix:
        if label and label.strip():
            cells = []
            for value, path in zip(values, paths, strict=True):
                raw = value or ""
                cells.append(Observed(raw, parse_baseline_amount(raw), path))
            rows.append(OutputRow((" ".join(label.split()),), tuple(cells)))
    return rows


def raw_rows(fragments: list[pymupdf.table.Table]) -> list[OutputRow]:
    if not fragments:
        return []
    leading, body = split_fragments(fragments)
    heading_rows = [row for fragment in leading for row in fragment.extract()]
    if not heading_rows and body.header.external:
        heading_rows = [body.header.names]
    paths = [tuple(" ".join(row[col].split()) for row in heading_rows
                   if col < len(row) and row[col] and row[col].strip()) for col in range(1, body.col_count)]
    return extracted_rows(body.extract(), paths)


def find_tables_rows(fragments: list[pymupdf.table.Table]) -> list[OutputRow]:
    if not fragments:
        return []
    leading, body = split_fragments(fragments)
    matrix = body.extract()
    headers = [(row.cells, texts) for fragment in leading
               for row, texts in zip(fragment.rows, fragment.extract(), strict=True)]
    if not headers and body.header.external:
        headers.append((body.header.cells, body.header.names))

    # Some PDFs keep the heading rows inside the same detected fragment as the data.
    leading_text = takewhile(lambda row: all(parse_baseline_amount(value or "").kind in {"blank", "invalid"}
                                            for value in row[1:]), matrix)
    inline = {index for index, row in enumerate(leading_text) if any(value and value.strip() for value in row[1:])}
    headers.extend((body.rows[index].cells, matrix[index]) for index in sorted(inline))
    data_rows = [row for index, row in enumerate(body.rows) if index not in inline]

    # PyMuPDF gives merged headings a wide bbox and leaves spanned positions empty.
    # Use the printed bounds to assign each such heading to the columns it spans.
    paths = []
    for col in range(1, body.col_count):
        centers = [(box[0] + box[2]) / 2 for row in data_rows if (box := row.cells[col]) is not None]
        if not centers:
            paths.append(())
            continue
        x = median(centers)
        paths.append(tuple(" ".join(text.split()) for boxes, texts in headers
                           for box, text in zip(boxes, texts, strict=True)
                           if box is not None and text and text.strip() and box[0] <= x < box[2]))
    return extracted_rows([row for index, row in enumerate(matrix) if index not in inline], paths)


def normalize_label(label: str) -> str:
    return "".join(label.casefold().rstrip(":").split()).replace("’", "'")


def compatible(parsed: Parsed | BaselineAmount, expected: Decimal | None, rounding: bool, threshold: Decimal | None) -> bool:
    if expected is None:
        return parsed.kind in {"blank", "dash", "no_transactions"}
    if parsed.kind == "below_threshold":
        return threshold is not None and abs(expected) < threshold
    printed_amount = expected.quantize(Decimal(1), rounding=ROUND_HALF_UP) if rounding else expected
    return parsed.value == printed_amount


def compare(
    rows: list[OutputRow], oracle: list[OracleRow], number: int, rounding: bool, threshold: Decimal | None,
) -> tuple[list[Comparison], list[Observed]]:
    indexed: dict[str, list[OutputRow]] = defaultdict(list)
    for row in rows:
        indexed[normalize_label(row.path[-1])].append(row)
    occurrences = Counter(normalize_label(row.path[-1]) for row in oracle)
    paired = Counter()
    comparisons = []
    extras = []
    for expected_row in oracle:
        leaf = normalize_label(expected_row.path[-1])
        aligned_row = None
        if len(indexed[leaf]) == occurrences[leaf]:
            aligned_row = indexed[leaf][paired[leaf]]
            paired[leaf] += 1
        if not any(amount is not None for amount in expected_row.amounts):
            if aligned_row:
                extras.extend(cell for cell in aligned_row.cells if cell.raw.strip())
            continue
        if aligned_row:
            extras.extend(cell for cell in aligned_row.cells[len(FIELDS[number]):] if cell.raw.strip())
        row_ok = bool(aligned_row and tuple(map(normalize_label, aligned_row.path)) == tuple(map(normalize_label, expected_row.path)))
        for j, ((_, path), amount) in enumerate(zip(FIELDS[number], expected_row.amounts, strict=True)):
            observed = aligned_row.cells[j] if aligned_row and j < len(aligned_row.cells) else None
            comparisons.append(Comparison(
                expected_row, path, amount, observed, bool(observed and compatible(observed.parsed, amount, rounding, threshold)),
                bool(observed and row_ok), bool(observed and tuple(map(normalize_label, observed.column_path)) == tuple(map(normalize_label, path))),
                bool(observed and observed.cell and observed.cell.reasons),
            ))
    for leaf, group in indexed.items():
        extras.extend(cell for row in group[paired[leaf]:] for cell in row.cells if cell.raw.strip())
    return comparisons, extras


def hold_disagreements(comparisons: list[Comparison], extras: tuple[Observed, ...] | list[Observed] = ()) -> None:
    for check in comparisons:
        if check.observed is None or check.observed.cell is None:
            continue
        cell = check.observed.cell
        if not check.value_ok:
            cell.reasons.append("Offline API amount disagrees with the PDF token")
        if not check.headers_ok:
            cell.reasons.append("Offline API header path disagrees with the PDF association")
    for observed in extras:
        if observed.cell is not None:
            observed.cell.reasons.append("No unique offline API slot for this printed token")


def score(checks: list[Comparison], attr: str) -> str:
    count = sum(getattr(check, attr) for check in checks)
    return f"{count}/{len(checks)} ({count / len(checks):.1%})" if checks else "unconfirmed (0 eligible)"


def show_table(
    number: int, results: dict[str, tuple[list[Comparison], list[Observed]]], table: VerifiedTable,
) -> None:
    print(f"\n### Table {number}\n")
    print("| Method | Value | Full header path | Row path | Column path | Unaligned non-null slots | Compatible API-null slots | Extra printed tokens |")
    print("| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |")
    for method, (comparisons, extra) in results.items():
        amounts = [check for check in comparisons if check.expected is not None]
        nulls = [check for check in comparisons if check.expected is None]
        scores = [score(amounts, name) for name in ("value_ok", "headers_ok", "row_ok", "column_ok")]
        missing = sum(check.observed is None for check in amounts)
        print(f"| {method} | {' | '.join(scores)} | {missing} | {score(nulls, 'value_ok')} | {len(extra)} |")
    ours, extras = results["Pipeline"]
    checked_holds = [check for check in ours if check.held_before_oracle]
    matched_holds = [check for check in checked_holds if check.expected is not None]
    count_held = sum(bool(cell.reasons) for cell in table.cells.values())
    arithmetic = table.arithmetic
    print(f"\n- PDF-local arithmetic checks passed {arithmetic.passed}, failed {arithmetic.failed}, skipped {arithmetic.skipped}.")
    print(f"- PDF-local held cells {count_held}. Of {len(matched_holds)} held cells with non-null API amounts, "
          f"{sum(not check.value_ok for check in matched_holds)} were value-wrong and "
          f"{sum(not check.headers_ok for check in matched_holds)} had a wrong header path. "
          f"Held cells aligned to API-null slots {len(checked_holds) - len(matched_holds)}. "
          f"Held cells without an API-aligned slot {count_held - len(checked_holds)}.")
    hold_disagreements(ours, extras)
    print(f"- Held after offline API checks {sum(bool(cell.reasons) for cell in table.cells.values())}.")
    differences = [check for check in ours if not check.value_ok or not check.headers_ok]
    if differences or extras:
        print("\n<details>\n<summary>Pipeline disagreements with the API snapshot</summary>\n")
        for item in differences:
            label = " › ".join((*item.row.path, *item.column))
            if item.observed is None:
                print(f"- {label} — no aligned output, API `{item.expected}` in USD millions.")
                continue
            cell = item.observed.cell
            bbox = ", ".join(f"{point:.1f}" for point in cell.candidate.bbox)
            print(f"- {label} — PDF `{item.observed.raw or '(blank)'}`, API `{item.expected}` in USD millions, "
                  f"page {table.structured.grid.page} bbox `[{bbox}]`. {' '.join(cell.reasons)}")
        for item in extras:
            bbox = ", ".join(f"{point:.1f}" for point in item.cell.candidate.bbox)
            print(f"- PDF `{item.raw}`, page {table.structured.grid.page} bbox `[{bbox}]`. No unique API slot.")
        print("\n</details>")


def show_month_summary(monthly: dict[str, list[Comparison]], held_before: int, held_after: int) -> None:
    print("\n### Monthly totals for Tables 1 and 4\n")
    print("| Method | Value and full header path both match / Non-null API amounts |")
    print("| --- | ---: |")
    for method, comparisons in monthly.items():
        amounts = [check for check in comparisons if check.expected is not None]
        print(f"| {method} | {score(amounts, 'value_and_headers_ok')} |")
    pipeline = monthly["Pipeline"]
    before = [check for check in pipeline if check.held_before_oracle]
    after = [check for check in pipeline if check.observed and check.observed.cell and check.observed.cell.reasons]
    print("\n| Pipeline hold stage | Held cells | Held with non-null API amount | Held with non-null API value mismatch | Held at API-null slot | Held without API alignment |")
    print("| --- | ---: | ---: | ---: | ---: | ---: |")
    for stage, count, checks in (("PDF-local", held_before, before), ("After offline API checks", held_after, after)):
        matched = [check for check in checks if check.expected is not None]
        print(f"| {stage} | {count} | {len(matched)} | {sum(not check.value_ok for check in matched)} | "
              f"{len(checks) - len(matched)} | {count - len(checks)} |")


def printed_threshold(page: pymupdf.Page, top: float, bottom: float) -> Decimal | None:
    text = page.get_text(clip=(page.rect.x0, top, page.rect.x1, bottom))
    bound = re.search(r"\(\*\*\)\s*Less than absolute value of \$([\d,]+)", text)
    return Decimal(bound[1].replace(",", "")) / 1_000_000 if bound else None


def run(data_dir: Path | None = None, month: str = "202411") -> None:
    from pipeline import process_pdf

    data_dir = data_dir if data_dir is not None else ROOT / MONTHS[month]
    pdf = (data_dir / f"mts_{month}.pdf").read_bytes()
    tables, _ = process_pdf(pdf)
    pipeline_tables = {table.structured.grid.number: table for table in tables}
    print(f"## {month[:4]}-{month[4:]}\n")
    print(f"Input `{data_dir.name}/mts_{month}.pdf` and matching API snapshots. PyMuPDF {pymupdf.VersionBind}.")
    monthly = {method: [] for method in METHODS}
    held_before = held_after = 0
    with pymupdf.open(stream=pdf, filetype="pdf") as document:
        regions = target_regions(document)
        for number in FIELDS:
            table = pipeline_tables[number]
            page_index, top, bottom = regions[number]
            page = document[page_index]
            fragments = table_fragments(page, top, bottom)
            threshold = printed_threshold(page, top, bottom)
            oracle = load_oracle(data_dir / f"api_mts_table_{number}_{month}.json", number)
            outputs = (pipeline_rows(table), raw_rows(fragments), find_tables_rows(fragments))
            results = {method: compare(rows, oracle, number, rounding=True, threshold=threshold)
                       for method, rows in zip(METHODS, outputs, strict=True)}
            for method, (checks, _) in results.items():
                monthly[method].extend(checks)
            held_before += sum(bool(cell.reasons) for cell in table.cells.values())
            show_table(number, results, table)
            held_after += sum(bool(cell.reasons) for cell in table.cells.values())
    show_month_summary(monthly, held_before, held_after)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--month", choices=MONTHS, default="202411", help="Statement month (default: %(default)s)")
    parser.add_argument("--data-dir", type=Path, help="Override the selected month's input directory")
    args = parser.parse_args()
    run(args.data_dir, args.month)
