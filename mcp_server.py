"""MCP stdio entry point."""

from base64 import b64decode
from binascii import Error
from typing import Annotated, Any

from mcp.server.fastmcp import FastMCP
from pydantic import BaseModel, Field

from pipeline import MAX_PDF_BYTES, process_pdf
from render import table_json


mcp = FastMCP("Verified Treasury Tables")
MAX_BASE64_LENGTH = 4 * ((MAX_PDF_BYTES + 2) // 3)


class VerifiedTableResponse(BaseModel):
    tables: list[dict[str, Any]]
    trace: list[dict[str, Any]]


@mcp.tool()
def verified_table(pdf_base64: Annotated[str, Field(max_length=MAX_BASE64_LENGTH)]) -> VerifiedTableResponse:
    """Extract Tables 1 and 4 from a base64-encoded Monthly Treasury Statement PDF."""
    try:
        pdf = b64decode(pdf_base64, validate=True)
    except (ValueError, Error) as exc:
        raise ValueError("Expected a base64-encoded PDF") from exc
    tables, trace = process_pdf(pdf)
    payload = [table_json(table) for table in tables]
    trace.append({"step": "render", "formats": ["json"]})
    return VerifiedTableResponse(tables=payload, trace=trace)


if __name__ == "__main__":
    mcp.run(transport="stdio")
