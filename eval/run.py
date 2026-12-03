"""Offline comparison against the supplied Fiscal Data snapshots."""

import argparse
from collections import Counter, defaultdict
from contextlib import redirect_stdout
from dataclasses import dataclass
from decimal import Decimal
import json
from pathlib import Path
import sys

import pymupdf

# Support both `python eval/run.py` and `python -m eval.run` from a checkout.
ROOT = Path(__file__).resolve().parents[1]
if __package__ in (None, ""):
    sys.path.insert(0, str(ROOT))

from pipeline import process_pdf
from verify import Cell, Parsed, VerifiedTable, normalize_label, parse_number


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


@dataclass(frozen=True)
class OracleRow:
    path: tuple[str, ...]
    amounts: tuple[Decimal | None, ...]


@dataclass
class Observed:
    raw: str
    parsed: Parsed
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


def load_oracle(path: Path, number: int) -> list[OracleRow]:
    records = json.loads(path.read_text(encoding="utf-8"))["data"]
    by_id = {record["classification_id"]: record for record in records}

    def path_for(record: dict) -> tuple[str, ...]:
        parts = []
        while True:
            parts.append(record["classification_desc"])
            if record["parent_id"] in (None, "null"):
                return tuple(reversed(parts))
            record = by_id[record["parent_id"]]

    def amount_of(value: str | None) -> Decimal | None:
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


def baseline_rows(document: pymupdf.Document, table: VerifiedTable) -> list[OutputRow]:
    grid = table.structured.grid
    page = document[grid.page - 1]
    with redirect_stdout(sys.stderr):
        fragments = page.find_tables().tables
    # Use the same target region to select default raw output from the whole page.
    fragments = [fragment for fragment in fragments if grid.bbox[1] <= fragment.bbox[1] <= grid.bbox[3]]
    if not fragments:
        return []
    body = max(fragments, key=lambda fragment: fragment.row_count)
    leading = sorted((fragment for fragment in fragments if fragment.bbox[3] < body.bbox[1]), key=lambda fragment: fragment.bbox[1])
    heading_rows = [row for fragment in leading for row in fragment.extract()]
    if not heading_rows and body.header.external:
        heading_rows = [body.header.names]
    rows = []
    for label, *values in body.extract():
        if not label:
            continue
        cells = tuple(Observed(raw or "", parse_number(raw or ""), tuple(
            " ".join(headers[j + 1].split()) for headers in heading_rows
            if len(headers) > j + 1 and headers[j + 1] and headers[j + 1].strip()
        )) for j, raw in enumerate(values))
        rows.append(OutputRow((" ".join(label.split()),), cells))
    return rows


def compatible(parsed: Parsed, expected: Decimal | None, rounding: bool, threshold: Decimal | None) -> bool:
    if expected is None:
        return parsed.kind in {"blank", "dash", "no_transactions"}
    if parsed.kind == "below_threshold":
        return threshold is not None and abs(expected) < threshold
    if parsed.value is None:
        return False
    quantum = Decimal(1).scaleb(parsed.value.as_tuple().exponent)
    return abs(parsed.value - expected) <= (quantum / 2 if rounding else 0)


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
                row_ok, bool(observed and tuple(map(normalize_label, observed.column_path)) == tuple(map(normalize_label, path))),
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
    number: int, ours: list[Comparison], baseline: list[Comparison],
    extras: tuple[list[Observed], list[Observed]], table: VerifiedTable,
) -> None:
    print(f"\n## Table {number}\n")
    print("| Method | Value | Full header path | Row path | Column path | Unaligned non-null slots | Compatible API-null slots | Extra printed tokens |")
    print("| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |")
    for method, comparisons, extra in zip(("Pipeline", "PyMuPDF raw"), (ours, baseline), extras, strict=True):
        amounts = [check for check in comparisons if check.expected is not None]
        nulls = [check for check in comparisons if check.expected is None]
        scores = [score(amounts, name) for name in ("value_ok", "headers_ok", "row_ok", "column_ok")]
        missing = sum(check.observed is None for check in amounts)
        print(f"| {method} | {' | '.join(scores)} | {missing} | {score(nulls, 'value_ok')} | {len(extra)} |")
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
    hold_disagreements(ours, extras[0])
    print(f"- Held after offline API checks {sum(bool(cell.reasons) for cell in table.cells.values())}.")
    differences = [check for check in ours if not check.value_ok or not check.headers_ok]
    if differences:
        print("\nPipeline disagreements with the API snapshot\n")
        for item in differences:
            label = " › ".join((*item.row.path, *item.column))
            if item.observed is None:
                print(f"- {label} — no aligned output, API `{item.expected}` in USD millions.")
                continue
            cell = item.observed.cell
            bbox = ", ".join(f"{point:.1f}" for point in cell.candidate.bbox)
            print(f"- {label} — PDF `{item.observed.raw or '(blank)'}`, API `{item.expected}` in USD millions, "
                  f"page {table.structured.grid.page} bbox `[{bbox}]`. {' '.join(cell.reasons)}")
    for item in extras[0]:
        bbox = ", ".join(f"{point:.1f}" for point in item.cell.candidate.bbox)
        print(f"\n- PDF `{item.raw}`, page {table.structured.grid.page} bbox `[{bbox}]`. No unique API slot.")


def run(data_dir: Path) -> None:
    pdf = (data_dir / "mts_202411.pdf").read_bytes()
    tables, _ = process_pdf(pdf)
    print("# Offline evaluation\n")
    print(f"Inputs are the supplied November 2024 MTS PDF and API snapshots. Baseline uses "
          f"PyMuPDF {pymupdf.VersionBind} `find_tables()` with its default raw output.")
    print("\nValue and header scores use non-null API amounts. Amounts are scaled from dollars "
          "to the PDF-declared millions. Printed values allow half a displayed unit of rounding when "
          "the PDF states rounding. The PDF footnote defines the strict magnitude bound for `(**)`.")
    print("\nRows align by normalized leaf label and printed occurrence when both sides have equal "
          "label multiplicity. Columns align by left-to-right position. Unaligned slots score as misses. "
          "Header scoring independently requires the full row and column paths from the API hierarchy "
          "and field mappings. The raw baseline retains printed header fragment values in their own slots.")
    print("\nAPI-null slots on data rows are counted separately. Blank, dash and no-transaction tokens "
          "can agree with API null. Additional observed nonblank tokens with no API position are counted as extras. "
          "PDF-local holds are measured before API disagreements are applied in this process.")
    with pymupdf.open(stream=pdf, filetype="pdf") as document:
        for table in tables:
            number = table.structured.grid.number
            oracle = load_oracle(data_dir / f"api_mts_table_{number}_202411.json", number)
            ours, ours_extra = compare(pipeline_rows(table), oracle, number, table.rounding, table.threshold)
            baseline, base_extra = compare(baseline_rows(document, table), oracle, number, table.rounding, table.threshold)
            show_table(number, ours, baseline, (ours_extra, base_extra), table)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", type=Path, default=ROOT / "data")
    run(parser.parse_args().data_dir)
