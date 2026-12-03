import asyncio
from base64 import b64encode
from html.parser import HTMLParser
from pathlib import Path
import sys

import httpx
import pymupdf
import pytest
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from api.main import app, results, results_lock


ROOT = Path(__file__).resolve().parents[1]
PDF = ROOT / "data" / "mts_202411.pdf"


class TableMarkup(HTMLParser):
    def __init__(self):
        super().__init__()
        self.ids = {}
        self.cells = []
        self.scopes = set()

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if "id" in attrs:
            assert attrs["id"] not in self.ids
            self.ids[attrs["id"]] = tag
        if tag == "td":
            self.cells.append(attrs)
        if tag == "th":
            self.scopes.add(attrs["scope"])


def test_http_upload_html_and_trace():
    async def check():
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            post = await client.post("/tables", files={"file": (PDF.name, PDF.read_bytes(), "application/pdf")})
            assert post.status_code == 201
            body = post.json()
            assert [table["number"] for table in body["tables"]] == [1, 4]
            html = await client.get(body["html_path"])
            assert html.status_code == 200 and html.text == body["html"]
            assert (await client.get(body["trace_path"])).json()["steps"] == body["trace"]
            with results_lock:
                results.pop(body["id"])
            assert (await client.get(body["html_path"])).status_code == 404
            assert (await client.get(body["trace_path"])).status_code == 404

            assert "millions of U.S. dollars" in body["html"]
            markup = TableMarkup()
            markup.feed(body["html"])
            assert {"row", "rowgroup", "col", "colgroup"} <= markup.scopes
            pdf_cells = [cell for table in body["tables"] for row in table["rows"] for cell in row["cells"]]
            assert any(len(cell["headers"].split()) > 4 for cell in markup.cells)
            for cell, payload in zip(markup.cells, pdf_cells, strict=True):
                assert all(markup.ids[header] == "th" for header in cell["headers"].split())
                assert markup.ids[cell["aria-describedby"]] == "span"
                assert cell["class"] == payload["status"]
            assert '<span class="cell-status">Arithmetic checked</span>' in body["html"]
            assert '<span class="cell-status">Read, arithmetic unchecked</span>' in body["html"]
            assert {step["step"] for step in body["trace"]} == {"extract", "structure", "verify", "render"}

    asyncio.run(check())


@pytest.mark.parametrize("missing", (None, [1, 4], [4]))
def test_http_explains_pdf_rejections(missing):
    if missing is None:
        pdf = b"invalid document"
    elif missing == [1, 4]:
        with pymupdf.open() as document:
            document.new_page().insert_text((30, 40), "Another report")
            pdf = document.tobytes()
    else:
        with pymupdf.open(PDF) as document:
            document.delete_page(9)
            pdf = document.tobytes()

    async def check():
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            response = await client.post("/tables", files={"file": ("upload.pdf", pdf, "application/pdf")})
        assert response.status_code == 422
        detail = response.json()["detail"]
        scope = "This tool accepts Monthly Treasury Statement PDFs containing Table 1 and Table 4."
        assert detail["message"].startswith(scope)
        if missing is None:
            assert detail["code"] == "invalid_pdf" and detail["missing_tables"] == []
            assert "Could not open the file as a PDF" in detail["message"]
        else:
            assert detail["code"] == "missing_supported_tables" and detail["missing_tables"] == missing
            titles = " and ".join(f"Table {number}" for number in missing)
            assert detail["message"].endswith(f"Could not find the required table titles for {titles}.")

    asyncio.run(check())


def test_mcp_registered_tool_via_stdio():
    async def check():
        params = StdioServerParameters(command=sys.executable, args=[str(ROOT / "mcp_server.py")])
        async with stdio_client(params) as (receive, send):
            async with ClientSession(receive, send) as session:
                await session.initialize()
                tools = await session.list_tools()
                assert any(tool.name == "verified_table" for tool in tools.tools)
                result = await session.call_tool("verified_table", {"pdf_base64": b64encode(PDF.read_bytes()).decode()})
                assert not result.isError
                async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://testserver") as client:
                    post = await client.post("/tables", files={"file": (PDF.name, PDF.read_bytes(), "application/pdf")})
                assert post.status_code == 201
                assert result.structuredContent == {key: post.json()[key] for key in ("tables", "html", "trace")}
                invalid = await session.call_tool("verified_table", {"pdf_base64": "!"})
                assert invalid.isError

    asyncio.run(check())
