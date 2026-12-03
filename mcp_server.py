"""MCP stdio entry point."""

from base64 import b64decode
from binascii import Error
from collections import OrderedDict
from dataclasses import dataclass
from pathlib import Path
from threading import Lock
from typing import Annotated, Any
from uuid import uuid4

from mcp.server.fastmcp import FastMCP, Image
from mcp.types import CallToolResult
from pydantic import BaseModel, Field

from agent import find_cells as search_cells, get_cell as lookup_cell, summary
from app_info import TOOL_NAME
from extract import ExtractionError
from pipeline import MAX_PDF_BYTES, PDF_LOCK, process_pdf
from render import render_result
from source import render_cell_png
from verify import VerifiedTable


mcp = FastMCP(TOOL_NAME)
MAX_BASE64_LENGTH = 4 * ((MAX_PDF_BYTES + 2) // 3)
MAX_STATEMENTS = 8


@dataclass(frozen=True)
class LoadedStatement:
    pdf: bytes
    tables: list[VerifiedTable]


statements: OrderedDict[str, LoadedStatement] = OrderedDict()
statements_lock = Lock()


class VerifiedTableResponse(BaseModel):
    tables: list[dict[str, Any]]
    html: str
    trace: list[dict[str, Any]]


@mcp.tool()
def verified_table(pdf_base64: Annotated[str, Field(max_length=MAX_BASE64_LENGTH)]) -> VerifiedTableResponse:
    """Extract Tables 1 and 4 from a base64-encoded Monthly Treasury Statement PDF."""
    try:
        pdf = b64decode(pdf_base64, validate=True)
    except (ValueError, Error) as exc:
        raise ValueError("Expected a base64-encoded PDF") from exc
    tables, trace = process_pdf(pdf)
    return VerifiedTableResponse(**render_result(tables, trace))


@mcp.tool(structured_output=True)
def load_statement_file(path: str) -> dict[str, Any]:
    """Load a local .pdf file and return a statement_id and the table header paths."""
    file = Path(path)
    if file.suffix.lower() != ".pdf":
        return {"error": {"code": "invalid_file_path", "message": "Expected a local .pdf file path."}}
    try:
        if not file.is_file():
            raise OSError("Expected a regular file")
        with file.open("rb") as stream:
            pdf = stream.read(MAX_PDF_BYTES + 1)
    except (OSError, ValueError):
        return {"error": {"code": "file_unreadable", "message": "Could not read the local PDF file."}}
    try:
        tables, _ = process_pdf(pdf)
    except ExtractionError as exc:
        return {"error": exc.detail()}
    statement_id = str(uuid4())
    with statements_lock:
        statements[statement_id] = LoadedStatement(pdf, tables)
        if len(statements) > MAX_STATEMENTS:
            statements.popitem(last=False)
    return {"statement_id": statement_id, "summary": summary(tables)}


def _statement(statement_id: str) -> LoadedStatement | None:
    with statements_lock:
        return statements.get(statement_id)


def _missing_statement() -> dict:
    return {"error": {"code": "unknown_statement_id", "message": "Statement ID was not found or has expired."}}


@mcp.tool(structured_output=True)
def get_cell(statement_id: str, table: int, row_path: list[str], column_path: list[str]) -> dict[str, Any]:
    """Read one cell by its exact row and column header paths from the statement summary."""
    statement = _statement(statement_id)
    if statement is None:
        return _missing_statement()
    result = lookup_cell(statement.tables, table, row_path, column_path)
    return {"error": result} if "code" in result else result


@mcp.tool(structured_output=True)
def find_cells(statement_id: str, query: str) -> dict[str, Any]:
    """Find up to ten cells whose combined heading paths contain all query words."""
    statement = _statement(statement_id)
    if statement is None:
        return _missing_statement()
    return {"cells": search_cells(statement.tables, query)}


@mcp.tool()
def get_source_image(statement_id: str, page: int, bbox: list[float]) -> CallToolResult:
    """Return a PNG of the highlighted cell with 36 points of surrounding page."""
    statement = _statement(statement_id)
    if statement is None:
        return CallToolResult(content=[], structuredContent=_missing_statement())
    try:
        with PDF_LOCK:
            png = render_cell_png(statement.pdf, page, bbox)
    except ExtractionError as exc:
        return CallToolResult(content=[], structuredContent={"error": exc.detail()})
    return CallToolResult(content=[Image(data=png, format="png").to_image_content()])


if __name__ == "__main__":
    mcp.run(transport="stdio")
