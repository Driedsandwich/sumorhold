"""Recover row ancestry and multi-level column labels from PDF geometry."""

from dataclasses import dataclass
from itertools import pairwise
from statistics import median
from typing import Protocol
import re

from pydantic import BaseModel, ConfigDict, ValidationError

from extract import BBox, ExtractionError, Grid, UNIT_LINE, Word, heading_anchor, text_of
from rules import DEFAULT_RULES, LayoutRules


TABLE_1_AMOUNTS = ("Receipts", "Outlays", "Deficit/Surplus (-)")
TABLE_4_AMOUNTS = ("Gross Receipts", "Refunds (Deduct)", "Receipts")
USD_MILLIONS = "millions of U.S. dollars"
MILLIONS_LABEL = re.compile(r"\[\s*\$\s*millions\s*\]", re.I)


@dataclass(frozen=True)
class HeaderEvidence:
    row_labels: tuple[str, ...]
    row_indents: tuple[float, ...]
    row_group_ids: tuple[int, ...]
    column_labels: tuple[str, ...]
    column_groups: tuple[str, ...]


class HeaderProposer(Protocol):
    def propose(self, evidence: HeaderEvidence) -> str:
        """Return JSON relating existing headers by zero-based index."""
        ...


class HeaderRelationships(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    row_parents: list[int | None]
    column_parents: list[int | None]


@dataclass(frozen=True)
class StructuredRow:
    index: int
    path: tuple[str, ...]
    ancestors: tuple[int, ...]
    has_cells: bool


@dataclass(frozen=True)
class StructuredTable:
    grid: Grid
    rows: tuple[StructuredRow, ...]
    columns: tuple[tuple[str, ...], ...]
    row_heading: str
    unit: str | None
    unit_evidence: str | None
    unit_bbox: BBox | None
    header_method: str


def by_x(words: list[Word], centers: tuple[float, ...]) -> tuple[str, ...]:
    groups: list[list[Word]] = [[] for _ in centers]
    for word in words:
        column = min(range(len(centers)), key=lambda i: abs(centers[i] - word.center))
        groups[column].append(word)
    return tuple(text_of(tuple(group)) for group in groups)


def column_labels(
    grid: Grid, rules: LayoutRules = DEFAULT_RULES,
) -> tuple[tuple[str, ...], tuple[str, ...], list[int | None], str]:
    heading_lines = [line for line in grid.headers if not UNIT_LINE.fullmatch(line.text)]
    match = heading_anchor(heading_lines, rules.headings(grid.number))
    if match is None:
        raise ExtractionError(f"Table {grid.number} has an unresolved row heading")
    anchor, heading = match
    row_heading = heading.text
    edges = grid.right_edges
    spacing = median(b - a for a, b in pairwise(edges))
    centers = tuple(edge - min(spacing / 2, 17) for edge in edges)
    group_lines = heading_lines[:anchor] if grid.number == 4 else []
    leaf_lines = heading_lines[anchor:] if grid.number == 4 else heading_lines
    left = (centers[0] + heading.center) / 2
    leaves = by_x([w for line in leaf_lines for w in line.words if w.center > left], centers)
    expected = TABLE_1_AMOUNTS if grid.number == 1 else TABLE_4_AMOUNTS * (len(edges) // 3)
    if tuple(label.lower() for label in leaves) != tuple(label.lower() for label in expected):
        raise ExtractionError(f"Table {grid.number} has an unresolved column heading")
    # Use the same names for arithmetic checks and for the public column paths.
    leaves = expected
    if grid.number == 1:
        return leaves, (), [None] * len(leaves), row_heading
    groups = by_x([w for line in group_lines for w in line.words if w.center > left], centers[1::3])
    if any(not label for label in groups):
        raise ExtractionError("Table 4 has an unresolved period heading")
    return leaves, groups, [i // 3 for i in range(len(leaves))], row_heading


def geometric_parents(grid: Grid) -> tuple[list[int | None], tuple[int, ...]]:
    parents: list[int | None] = []
    stack: list[int] = []
    groups: list[int] = []
    indents = [row.label_bbox[0] for row in grid.rows]
    for i, row in enumerate(grid.rows):
        indent = indents[i]
        while stack and indents[stack[-1]] >= indent - 1:
            stack.pop()
        parents.append(stack[-1] if stack else None)
        has_amounts = any(cell.raw for cell in row.cells)
        next_indented = i + 1 < len(indents) and indents[i + 1] > indent + 1
        if next_indented and (not has_amounts or row.label.startswith("Total --")):
            stack.append(i)
            groups.append(i)
    return parents, tuple(groups)


def validate_relationships(proposal: HeaderRelationships, evidence: HeaderEvidence) -> None:
    if len(proposal.row_parents) != len(evidence.row_labels) or len(proposal.column_parents) != len(evidence.column_labels):
        raise ValueError("Header arrays have incorrect lengths")
    for i, parent in enumerate(proposal.row_parents):
        if parent is not None and (parent not in evidence.row_group_ids or parent >= i):
            raise ValueError("Row parent is outside the preceding group headers")
    if evidence.column_groups:
        parents = proposal.column_parents
        if any(p is None or not 0 <= p < len(evidence.column_groups) for p in parents):
            raise ValueError("Column parent is outside the period headers")
        if sorted(set(parents)) != list(range(len(evidence.column_groups))) or parents != sorted(parents):
            raise ValueError("Column groups must be contiguous and follow printed period order")
    elif any(p is not None for p in proposal.column_parents):
        raise ValueError("This table has no column group headers")


def infer_structure(
    grid: Grid, proposer: HeaderProposer | None = None, *, rules: LayoutRules = DEFAULT_RULES,
) -> StructuredTable:
    leaves, groups, col_parents, row_heading = column_labels(grid, rules)
    row_parents, row_groups = geometric_parents(grid)
    method = "geometry"
    if proposer is not None:
        evidence = HeaderEvidence(
            tuple(row.label for row in grid.rows), tuple(row.label_bbox[0] for row in grid.rows),
            row_groups, leaves, groups,
        )
        try:
            proposal = HeaderRelationships.model_validate_json(proposer.propose(evidence))
            validate_relationships(proposal, evidence)
        except (ValidationError, ValueError, TypeError, RuntimeError):
            method = "geometry_after_rejected_proposal"
        else:
            row_parents, col_parents = proposal.row_parents, proposal.column_parents
            method = "schema_validated_proposal"
    rows: list[StructuredRow] = []
    for i, (row, parent) in enumerate(zip(grid.rows, row_parents, strict=True)):
        ancestry = (*rows[parent].ancestors, parent) if parent is not None else ()
        path = (*(grid.rows[j].label for j in ancestry), row.label)
        has_cells = i not in row_groups or any(cell.raw for cell in row.cells)
        rows.append(StructuredRow(i, path, ancestry, has_cells))
    columns = tuple((leaf,) if parent is None else (groups[parent], leaf) for leaf, parent in zip(leaves, col_parents, strict=True))
    unit_lines = [line for line in grid.headers if UNIT_LINE.fullmatch(line.text)]
    unit_line = unit_lines[0] if len(unit_lines) == 1 else None
    unit = USD_MILLIONS if unit_line and MILLIONS_LABEL.fullmatch(unit_line.text) else None
    return StructuredTable(
        grid, tuple(rows), columns, row_heading, unit,
        " / ".join(line.text for line in unit_lines) or None,
        unit_line.bbox if unit_line else None, method,
    )
