"""Deterministic PDF-local checks. Ground truth is loaded only by eval/run.py."""

from collections import Counter, defaultdict
from dataclasses import dataclass, field, replace
from decimal import Decimal, localcontext
import re

from extract import CandidateCell
from structure import TABLE_1_AMOUNTS, TABLE_4_AMOUNTS, StructuredTable


NUMBER = re.compile(r"[+-]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?", re.ASCII)
SUFFIX = re.compile(r"\s*(\*+|[†‡¹²³⁰⁴⁵⁶⁷⁸⁹]+|\[\d+\]|\(\d+\))$")
DASHES = {"-", "–", "—", "−"}
CELL_STATUSES = ("arithmetic_checked", "read_unchecked", "held")


@dataclass(frozen=True)
class Parsed:
    kind: str
    value: Decimal | None = None
    footnote: str | None = None


def parse_number(raw: str) -> Parsed:
    text = raw.strip()
    if not text:
        return Parsed("blank")
    if text in DASHES:
        return Parsed("dash")
    if re.fullmatch(r"\.{3,}|…+", text):
        return Parsed("no_transactions")
    if re.fullmatch(r"\(\s*\*\*\s*\)", text):
        return Parsed("below_threshold", footnote="(**)")
    footnote = None
    if (match := SUFFIX.search(text)) and match.start() != 0:
        text, footnote = text[:match.start()].strip(), match[1]
    if re.search(r"[0-9]\s+[0-9]", text):
        return Parsed("invalid")
    text = re.sub(r"\s+", "", text).replace("−", "-")
    negative = text.startswith("(") and text.endswith(")")
    if negative:
        text = text[1:-1]
    text = re.sub(r"^([+-]?)\$", r"\1", text)
    if not NUMBER.fullmatch(text) or (negative and text.startswith(("+", "-"))):
        return Parsed("invalid")
    value = Decimal(text.replace(",", ""))
    return Parsed("number", value.copy_negate() if negative else value, footnote)


@dataclass(frozen=True)
class ArithmeticCheck:
    target: tuple[int, int]
    description: str


@dataclass
class Cell:
    candidate: CandidateCell
    parsed: Parsed
    reasons: list[str] = field(default_factory=list)
    arithmetic_checks: list[ArithmeticCheck] = field(default_factory=list)

    @property
    def status(self) -> str:
        if self.reasons:
            return "held"
        return "arithmetic_checked" if self.arithmetic_checks else "read_unchecked"


@dataclass
class Audit:
    passed: int = 0
    failed: int = 0
    skipped: int = 0


@dataclass
class VerifiedTable:
    structured: StructuredTable
    cells: dict[tuple[int, int], Cell]
    arithmetic: Audit
    threshold: Decimal | None
    rounding: bool

    @property
    def status_counts(self) -> dict[str, int]:
        counts = Counter(cell.status for cell in self.cells.values())
        return {status: counts[status] for status in CELL_STATUSES}


def normalize_label(label: str) -> str:
    return re.sub(r"\s+", "", label.casefold().rstrip(":")).replace("’", "'")


def subtotal_terms(table: StructuredTable) -> list[tuple[int, list[int]]]:
    children: dict[int | None, list[int]] = defaultdict(list)
    for row in table.rows:
        children[row.ancestors[-1] if row.ancestors else None].append(row.index)
    labels = [normalize_label(row.path[-1]) for row in table.rows]
    summaries: dict[int, int] = {}
    relationships = []

    def terms(index: int) -> list[int]:
        if index in summaries:
            return [summaries[index]]
        if table.rows[index].has_cells:
            return [index]
        return [term for child in children.get(index, []) for term in terms(child)]

    for row in reversed(table.rows):
        direct = children.get(row.index, [])
        expected = "year-to-date" if table.grid.number == 1 else "total--" + labels[row.index]
        matches = [i for i in direct if labels[i] == expected and table.rows[i].has_cells]
        if len(matches) == 1:
            summary = matches[0]
            summaries[row.index] = summary
            relationships.append((summary, [term for child in direct if child != summary for term in terms(child)]))
        if labels[row.index] == "total--receipts" and [labels[i] for i in direct] == ["total--on-budget", "total--off-budget"]:
            relationships.append((row.index, direct))
    if table.grid.number == 4:
        root = children[None]
        totals = [i for i in root if labels[i] == "total--receipts"]
        if len(totals) == 1:
            grand = totals[0]
            relationships.append((grand, [term for i in root if i < grand for term in terms(i)]))
    return relationships


def amount_and_error(cell: Cell, table: VerifiedTable) -> tuple[Decimal, Decimal] | None:
    parsed = cell.parsed
    if parsed.value is not None:
        quantum = Decimal(1).scaleb(parsed.value.as_tuple().exponent)
        return parsed.value, quantum / 2 if table.rounding else Decimal(0)
    if parsed.kind == "below_threshold" and table.threshold is not None:
        return Decimal(0), table.threshold
    if parsed.kind == "no_transactions" and not cell.reasons:
        return Decimal(0), Decimal(0)
    return None


def check_equation(
    table: VerifiedTable, target: tuple[int, int], terms: list[tuple[tuple[int, int], int]], description: str,
) -> None:
    target_cell = table.cells[target]
    value = amount_and_error(target_cell, table)
    inputs = [(amount_and_error(table.cells[key], table), sign) for key, sign in terms]
    if not terms or value is None or any(part is None for part, _ in inputs):
        table.arithmetic.skipped += 1
        return
    parts = [(part, sign) for part, sign in inputs if part is not None]
    decimals = [*value, *(number for part, _ in parts for number in part)]
    # Allow for the full range of decimal positions and carries from the sum.
    places = max(number.adjusted() for number in decimals) - min(number.as_tuple().exponent for number in decimals)
    with localcontext() as context:
        context.prec = max(context.prec, places + len(str(len(decimals))) + 1)
        estimate = sum(sign * part[0] for part, sign in parts)
        tolerance = value[1] + sum(part[1] for part, _ in parts)
        difference = abs(value[0] - estimate)
    if difference > tolerance:
        table.arithmetic.failed += 1
        target_cell.reasons.append(
            f"{description} failed. Printed estimate {value[0]}, calculated {estimate}, tolerance {tolerance}"
        )
    else:
        table.arithmetic.passed += 1
        check = ArithmeticCheck(target, description)
        for key in dict.fromkeys((target, *(key for key, _ in terms))):
            table.cells[key].arithmetic_checks.append(check)


def parse_candidate(candidate: CandidateCell) -> Parsed:
    if candidate.overlapping:
        return Parsed("invalid")
    if evidence := candidate.raised_footnote:
        parsed = parse_number(evidence.amount.text)
        if parsed.kind != "invalid":
            return replace(parsed, footnote=evidence.marker.text.strip())
    return parse_number(candidate.raw)


def verify_table(structured: StructuredTable) -> VerifiedTable:
    notes = " ".join(structured.grid.notes)
    rounding = "due to rounding" in notes.casefold()
    threshold_match = re.search(r"\(\*\*\)\s*Less than absolute value of \$([\d,]+)", notes, re.I)
    threshold = Decimal(threshold_match[1].replace(",", "")) / 1_000_000 if threshold_match and structured.unit else None
    cells: dict[tuple[int, int], Cell] = {}
    for row in structured.rows:
        if not row.has_cells:
            continue
        for col, candidate in enumerate(structured.grid.rows[row.index].cells):
            parsed = parse_candidate(candidate)
            cell = cells[row.index, col] = Cell(candidate, parsed)
            if structured.unit is None:
                cell.reasons.append("Missing, conflicting, or unsupported unit declaration")
            if parsed.kind == "invalid":
                cell.reasons.append("Unrecognized numeric token")
            if parsed.kind == "below_threshold" and threshold is None:
                cell.reasons.append("Missing threshold footnote")
            if parsed.kind == "no_transactions" and "no transactions" not in notes.casefold():
                cell.reasons.append("Missing no-transactions footnote")
    table = VerifiedTable(structured, cells, Audit(), threshold, rounding)
    if structured.unit is None:
        return table
    for total, detail in subtotal_terms(structured):
        for col in range(len(structured.columns)):
            check_equation(table, (total, col), [((row, col), 1) for row in detail], "Stated total vs component sum")
    for row in structured.rows:
        if not row.has_cells:
            continue
        if structured.grid.number == 1 and structured.columns == tuple((label,) for label in TABLE_1_AMOUNTS):
            check_equation(table, (row.index, 2), [((row.index, 1), 1), ((row.index, 0), -1)], "Deficit/surplus vs outlays less receipts")
        if structured.grid.number == 4:
            for col in range(0, len(structured.columns), 3):
                group = structured.columns[col:col + 3]
                if len({path[:-1] for path in group}) == 1 and tuple(path[-1] for path in group) == TABLE_4_AMOUNTS:
                    check_equation(table, (row.index, col + 2), [((row.index, col), 1), ((row.index, col + 1), -1)], "Receipts vs gross less refunds")
    return table
