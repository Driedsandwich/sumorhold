"""Accessible HTML and provenance-preserving JSON."""

from decimal import Decimal
from html import escape
from itertools import groupby

from verify import Cell, VerifiedTable


def json_amount(value: Decimal | None) -> int | str | None:
    if value is None:
        return None
    return int(value) if value == value.to_integral_value() else format(value, "f")


def table_json(table: VerifiedTable) -> dict:
    structure = table.structured
    grid = structure.grid
    rows = []
    for row in structure.rows:
        cells = []
        for j, column in enumerate(structure.columns):
            cell = table.cells.get((row.index, j))
            if cell is None:
                continue
            cells.append({
                "value": json_amount(cell.parsed.value), "kind": cell.parsed.kind,
                "source_text": cell.candidate.raw, "footnote": cell.parsed.footnote,
                "row_header_path": list(row.path), "column_header_path": list(column),
                "unit": structure.unit, "page": grid.page, "bbox": cell.candidate.bbox,
                "bbox_kind": cell.candidate.bbox_kind, "status": cell.status, "reasons": cell.reasons,
            })
        rows.append({"row_header_path": list(row.path), "page": grid.page,
                     "bbox": grid.rows[row.index].label_bbox, "cells": cells})
    return {
        "number": grid.number, "caption": grid.title, "unit": structure.unit,
        "unit_evidence": {"text": structure.unit_evidence, "page": grid.page, "bbox": structure.unit_bbox},
        "threshold": json_amount(table.threshold), "coordinates": "PDF points from unrotated top left, one-based page",
        "page": grid.page, "bbox": grid.bbox, "column_header_paths": [list(path) for path in structure.columns],
        "rows": rows,
    }


def display(cell: Cell, threshold: Decimal | None) -> str:
    if cell.reasons:
        message = escape(". ".join(cell.reasons))
        return f'<strong>Held for review.</strong> {message}'
    if cell.parsed.kind == "no_transactions":
        return "No transactions"
    if cell.parsed.kind == "below_threshold":
        return f"Magnitude below {threshold}"
    if cell.parsed.kind in {"blank", "dash"}:
        return "Blank" if cell.parsed.kind == "blank" else "Dash in source"
    return escape(cell.candidate.raw)


def table_html(table: VerifiedTable) -> str:
    structure = table.structured
    prefix = f"t{structure.grid.number}"
    unit_id = f"{prefix}-unit"
    unit = f"Amounts in {structure.unit}." if structure.unit else "Unit unconfirmed."
    columns = structure.columns
    grouped = len(columns[0]) > 1
    groups = [(name, list(items)) for name, items in groupby(columns, key=lambda path: path[0])] if grouped else []
    output = [
        "<table>", f'<caption>{escape(structure.grid.title)} '
        f'<span id="{unit_id}">{escape(unit)}</span></caption>',
    ]
    if grouped:
        output.append("<colgroup></colgroup>")
        output.extend(f'<colgroup span="{len(paths)}"></colgroup>' for _, paths in groups)
    span = ' rowspan="2"' if grouped else ''
    output.append(f'<thead><tr><th scope="col"{span}>{escape(structure.row_heading)}</th>')
    period_ids = {}
    if grouped:
        for i, (name, group) in enumerate(groups):
            period_ids[name] = f"{prefix}-g{i}"
            output.append(f'<th scope="colgroup" id="{period_ids[name]}" colspan="{len(group)}">{escape(name)}</th>')
        output.append("</tr><tr>")
    for j, path in enumerate(columns):
        parent = f' headers="{period_ids[path[0]]}"' if grouped else ""
        output.append(f'<th scope="col" id="{prefix}-c{j}"{parent}>{escape(path[-1])}</th>')
    output.append("</tr></thead>")
    for _, rows in groupby(structure.rows, key=lambda row: row.ancestors[0] if row.ancestors else row.index):
        section = list(rows)
        output.append("<tbody>")
        for row in section:
            ancestors = [f"{prefix}-r{i}" for i in row.ancestors]
            row_id = f"{prefix}-r{row.index}"
            scope = "rowgroup" if len(section) > 1 and not row.ancestors and not row.has_cells else "row"
            parent = f' headers="{" ".join(ancestors)}"' if ancestors else ""
            colspan = "" if row.has_cells else f' colspan="{len(columns) + 1}"'
            indent = f' style="--depth:{len(ancestors)}"'
            output.append(f'<tr><th scope="{scope}" id="{row_id}"{parent}{colspan}{indent}>{escape(row.path[-1])}</th>')
            if row.has_cells:
                for j, path in enumerate(columns):
                    period = [period_ids[path[0]]] if grouped else []
                    headers = " ".join([*ancestors, row_id, *period, f"{prefix}-c{j}"])
                    cell = table.cells[row.index, j]
                    output.append(f'<td headers="{headers}" aria-describedby="{unit_id}">{display(cell, table.threshold)}</td>')
            output.append("</tr>")
        output.append("</tbody>")
    output.append("</table>")
    return "\n".join(output)


def document_html(tables: list[VerifiedTable]) -> str:
    contents = "\n".join(f'<div class="table-wrap" tabindex="0" role="region" aria-label="Table {t.structured.grid.number}">\n{table_html(t)}\n</div>' for t in tables)
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Monthly Treasury Statement tables</title>
<style>
body {{ font: 1rem/1.5 system-ui, sans-serif; max-width: 90rem; margin: 2rem auto; padding: 0 1rem; }}
.table-wrap {{ overflow-x: auto; margin: 1.5rem 0; }}
.table-wrap:focus-visible {{ outline: 3px solid #124083; }}
table {{ border-collapse: collapse; min-width: 100%; }}
caption {{ text-align: left; font-weight: 700; padding: .5rem 0; }}
caption span {{ display: block; font-weight: 400; }}
th, td {{ border: 1px solid #a3acb9; padding: .4rem .6rem; }}
th {{ text-align: left; background: #eef3f9; }}
tbody th {{ padding-inline-start: calc(.6rem + var(--depth) * .9rem); }}
td {{ text-align: right; font-variant-numeric: tabular-nums; }}
</style>
</head>
<body>
<main><h1>Monthly Treasury Statement tables</h1>
{contents}
</main>
</body>
</html>"""
