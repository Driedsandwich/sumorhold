import asyncio
from base64 import b64encode
from html.parser import HTMLParser
from pathlib import Path
import sys

import httpx
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from api.main import app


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
            assert html.status_code == 200 and "millions of U.S. dollars" in html.text
            markup = TableMarkup()
            markup.feed(html.text)
            assert {"row", "rowgroup", "col", "colgroup"} <= markup.scopes
            pdf_cells = sum(len(row["cells"]) for table in body["tables"] for row in table["rows"])
            assert len(markup.cells) == pdf_cells
            assert any(len(cell["headers"].split()) > 4 for cell in markup.cells)
            for cell in markup.cells:
                assert all(markup.ids[header] == "th" for header in cell["headers"].split())
                assert markup.ids[cell["aria-describedby"]] == "span"
            trace = (await client.get(body["trace_path"])).json()["steps"]
            assert {step["step"] for step in trace} == {"extract", "structure", "verify", "render"}
            bad = await client.post("/tables", files={"file": ("broken.pdf", b"invalid document", "application/pdf")})
            assert bad.status_code == 422
            assert (await client.get("/trace/missing")).status_code == 404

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
                assert [table["number"] for table in result.structuredContent["tables"]] == [1, 4]
                invalid = await session.call_tool("verified_table", {"pdf_base64": "!"})
                assert invalid.isError

    asyncio.run(check())
