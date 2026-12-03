"""Small, deterministic views of verified tables for agents."""

import re
from collections.abc import Iterable, Iterator, Sequence
from itertools import islice
from typing import Literal, TypedDict

from extract import BBox
from render import json_amount
from verify import VerifiedTable


class TableSummary(TypedDict):
    number: int
    caption: str
    unit: str | None
    page: int
    status_counts: dict[str, int]
    row_paths: list[list[str]]
    column_paths: list[list[str]]


class CellPaths(TypedDict):
    row_path: list[str]
    column_path: list[str]


class CellMatch(CellPaths):
    table: int
    value: int | str | None
    unit: str | None
    page: int
    status: str


class EquationPeer(CellPaths):
    role: Literal["total", "component"]


class Equation(TypedDict):
    description: str
    role: Literal["total", "component"]
    peers: list[EquationPeer]


class CellDetail(CellMatch):
    source_text: str
    bbox: BBox
    reasons: list[str]
    arithmetic_checks: list[Equation]


class NoExactMatch(TypedDict):
    code: Literal["no_exact_match"]
    message: str
    candidates: list[CellPaths]


def summary(tables: Iterable[VerifiedTable]) -> list[TableSummary]:
    """Return the table metadata and available header paths in source order."""
    summaries: list[TableSummary] = []
    for table in tables:
        structure = table.structured
        summaries.append({
            "number": structure.grid.number,
            "caption": structure.grid.title,
            "unit": structure.unit,
            "page": structure.grid.page,
            "status_counts": table.status_counts,
            "row_paths": [list(row.path) for row in structure.rows],
            "column_paths": [list(path) for path in structure.columns],
        })
    return summaries


def _paths(table: VerifiedTable, key: tuple[int, int]) -> CellPaths:
    row, column = key
    return {
        "row_path": list(table.structured.rows[row].path),
        "column_path": list(table.structured.columns[column]),
    }


def _match(table: VerifiedTable, key: tuple[int, int]) -> CellMatch:
    cell = table.cells[key]
    return {
        **_paths(table, key),
        "table": table.structured.grid.number,
        "value": json_amount(cell.parsed.value),
        "unit": table.structured.unit,
        "page": table.structured.grid.page,
        "status": cell.status,
    }


def _words(labels: Iterable[str]) -> set[str]:
    return set(re.findall(r"[^\W_]+", " ".join(labels).casefold()))


def _detail(table: VerifiedTable, key: tuple[int, int]) -> CellDetail:
    cell = table.cells[key]
    checks: list[Equation] = []
    for check in cell.arithmetic_checks:
        peers: list[EquationPeer] = []
        for peer_key, peer in table.cells.items():
            # The verifier attaches the same check object to every participant.
            if peer_key != key and any(logged is check for logged in peer.arithmetic_checks):
                peers.append({
                    **_paths(table, peer_key),
                    "role": "total" if peer_key == check.target else "component",
                })
        checks.append({
            "description": check.description,
            "role": "total" if key == check.target else "component",
            "peers": peers,
        })
    return {
        **_match(table, key),
        "source_text": cell.candidate.raw,
        "bbox": cell.candidate.bbox,
        "reasons": list(cell.reasons),
        "arithmetic_checks": checks,
    }


def get_cell(
    tables: Iterable[VerifiedTable], table_number: int, row_path: Sequence[str], column_path: Sequence[str],
) -> CellDetail | NoExactMatch:
    """Return the unique exact match, or possible paths in the requested table."""
    requested_row, requested_column = list(row_path), list(column_path)
    exact = []
    candidates = []
    for table in tables:
        if table.structured.grid.number != table_number:
            continue
        for key in table.cells:
            paths = _paths(table, key)
            if paths["row_path"] == requested_row and paths["column_path"] == requested_column:
                exact.append((table, key))
            candidates.append(paths)
    if len(exact) == 1:
        return _detail(*exact[0])
    requested_words = _words([*requested_row, *requested_column])
    ranked = [
        (overlap, paths)
        for paths in candidates
        if (overlap := len(requested_words & _words([*paths["row_path"], *paths["column_path"]])))
    ]
    ranked.sort(key=lambda item: item[0], reverse=True)
    return {
        "code": "no_exact_match",
        "message": "The given table and header paths do not identify a unique cell.",
        "candidates": [paths for _, paths in ranked[:5]],
    }


def find_cells(tables: Iterable[VerifiedTable], query: str, limit: int = 10) -> list[CellMatch]:
    """Return up to limit matches, requiring every query word in the header paths."""
    words = _words((query,))
    if not words or limit <= 0:
        return []

    def matches() -> Iterator[CellMatch]:
        for table in tables:
            for key in table.cells:
                paths = _paths(table, key)
                if words <= _words([*paths["row_path"], *paths["column_path"]]):
                    yield _match(table, key)

    return list(islice(matches(), limit))
