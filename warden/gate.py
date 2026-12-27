"""Watch and gate decisions use the deterministic PDF pipeline."""

from dataclasses import dataclass

from extract import ExtractionError
from pipeline import process_pdf
from rules import LayoutRules, RulePatch
from verify import VerifiedTable
from warden.scenarios import Statement


@dataclass(frozen=True)
class Reading:
    tables: tuple[VerifiedTable, ...] = ()
    rejection: str | None = None

    @property
    def held(self) -> int:
        return sum(table.status_counts["held"] for table in self.tables)

    def counts(self) -> dict:
        return {
            "rejection": self.rejection, "held": self.held,
            "rows": sum(len(table.structured.rows) for table in self.tables),
            "cells": sum(len(table.cells) for table in self.tables),
            "passed": sum(table.arithmetic.passed for table in self.tables),
            "failed": sum(table.arithmetic.failed for table in self.tables),
        }


def read(statement: Statement, rules: LayoutRules) -> Reading:
    try:
        tables, _ = process_pdf(statement.pdf, rules=rules)
    except ExtractionError as exc:
        return Reading(rejection=str(exc))
    return Reading(tuple(tables))


@dataclass(frozen=True)
class Incident:
    target: Statement
    rules: LayoutRules
    before: Reading


def watch(target: Statement, rules: LayoutRules) -> tuple[Reading, Incident | None]:
    reading = read(target, rules)
    incident = Incident(target, rules, reading) if reading.rejection or reading.held else None
    return reading, incident


@dataclass(frozen=True)
class Baseline:
    statement: Statement
    reading: Reading


@dataclass(frozen=True)
class GateResult:
    rules: LayoutRules | None
    reasons: tuple[str, ...]
    months: tuple[tuple[str, Reading], ...] = ()


def cell_signature(reading: Reading) -> dict:
    return {
        (t.structured.grid.number, row, col): (
            cell.parsed.value, cell.parsed.kind, t.structured.rows[row].path, t.structured.columns[col], cell.status,
            cell.candidate.raw, t.structured.grid.page, cell.candidate.bbox, cell.candidate.bbox_kind,
        )
        for t in reading.tables for (row, col), cell in t.cells.items()
    }


def target_failures(before: Reading, after: Reading) -> list[str]:
    if after.rejection:
        return [f"Target refused: {after.rejection}"]
    reasons = []
    if held := after.held:
        reasons.append(f"Target still has {held} held cells")
    if failed := sum(table.arithmetic.failed for table in after.tables):
        reasons.append(f"Target has {failed} failed arithmetic checks")
    by_number = {table.structured.grid.number: table for table in after.tables}
    for old in before.tables:
        number = old.structured.grid.number
        new = by_number.get(number)
        if new is None:
            reasons.append(f"Target lost Table {number}")
            continue
        for name, old_count, new_count in (
            ("rows", len(old.structured.rows), len(new.structured.rows)),
            ("cells", len(old.cells), len(new.cells)),
            ("passing arithmetic checks", old.arithmetic.passed, new.arithmetic.passed),
        ):
            if new_count < old_count:
                reasons.append(f"Target Table {number} lost {name}: {old_count} to {new_count}")

        # A source box identifies the same printed cell when new rows shift indices.
        old_values = {(old.structured.grid.page, cell.candidate.bbox): cell.parsed.value
                      for cell in old.cells.values()}
        unchecked = []
        for key, cell in new.cells.items():
            old_cell = old.cells.get(key)
            previous = old_values.get((new.structured.grid.page, cell.candidate.bbox),
                                      old_cell.parsed.value if old_cell is not None else None)
            if cell.parsed.value != previous and not cell.arithmetic_checks:
                unchecked.append(f"{key[0]}:{key[1]}")
        if unchecked:
            reasons.append(f"Target Table {number} changed values without passing checks: {', '.join(unchecked[:8])}")

    # After a refusal there is no earlier reading to compare, so every new value needs a passing check.
    known = {table.structured.grid.number for table in before.tables}
    for number, new in by_number.items():
        if number in known:
            continue
        if not new.arithmetic.passed:
            reasons.append(f"Target Table {number} has no passing arithmetic checks")
        elif unchecked := [f"{row}:{col}" for (row, col), cell in new.cells.items()
                           if cell.parsed.value is not None and not cell.arithmetic_checks]:
            reasons.append(f"Target Table {number} has values without passing checks: {', '.join(unchecked[:8])}")
    return reasons


def gate(incident: Incident, baselines: tuple[Baseline, ...], patch: RulePatch) -> GateResult:
    try:
        rules = patch.apply(incident.rules)
    except ValueError as exc:
        return GateResult(None, (str(exc),))
    target = read(incident.target, rules)
    months = [(incident.target.month, target)]
    reasons = target_failures(incident.before, target)
    for baseline in baselines:
        month = baseline.statement.month
        after = read(baseline.statement, rules)
        months.append((month, after))
        if after.rejection:
            reasons.append(f"Baseline {month} refused: {after.rejection}")
        elif cell_signature(after) != cell_signature(baseline.reading):
            reasons.append(f"Baseline {month} cell output changed")
    return GateResult(None if reasons else rules, tuple(reasons), tuple(months))
