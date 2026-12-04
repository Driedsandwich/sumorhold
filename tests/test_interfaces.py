import asyncio
from base64 import b64decode, b64encode
from html.parser import HTMLParser
from pathlib import Path
import sys
from uuid import UUID

import httpx
import pymupdf
import pytest
from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from api import main
from api.main import app, results, results_lock
from pipeline import MAX_PDF_BYTES, process_pdf
from render import render_result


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


def test_http_upload_source_pages_are_opt_in(monkeypatch):
    pdf = PDF.read_bytes()
    result_id = str(UUID(int=0))
    monkeypatch.setattr(main, "uuid4", lambda: UUID(int=0))
    monkeypatch.setattr(main, "results", main.OrderedDict())
    legacy = {
        **render_result(*process_pdf(pdf)),
        "id": result_id,
        "html_path": f"/tables/{result_id}.html",
        "trace_path": f"/trace/{result_id}",
    }

    async def check():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://testserver") as client:
            file = {"file": (PDF.name, pdf, "application/pdf")}
            plain = await client.post("/tables", files=file)
            assert plain.status_code == 201
            assert plain.content == JSONResponse(jsonable_encoder(legacy)).body
            marked = await client.post("/tables?include_pages=1", files=file)
            assert marked.status_code == 201
            body = marked.json()
            source_pages = body.pop("source_pages")
            assert body == plain.json()
            assert [entry["page"] for entry in source_pages] == [5, 10]
            with pymupdf.open(stream=pdf, filetype="pdf") as document:
                for entry in source_pages:
                    rect = document[entry["page"] - 1].rect
                    assert (entry["width_pt"], entry["height_pt"]) == (rect.width, rect.height)
                    pixmap = pymupdf.Pixmap(b64decode(entry["png_base64"], validate=True))
                    expected = (rect * pymupdf.Matrix(1.5, 1.5)).irect
                    assert (pixmap.width, pixmap.height) == (expected.width, expected.height)
                    assert (pixmap.xres, pixmap.yres) == (108, 108)

    asyncio.run(check())


def test_http_upload_rejects_pdf_larger_than_10_mib():
    pdf = PDF.read_bytes().ljust(MAX_PDF_BYTES + 1, b" ")

    async def check():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://testserver") as client:
            response = await client.post("/tables", files={"file": (PDF.name, pdf, "application/pdf")})
            assert response.status_code == 413
            assert response.json()["detail"]["code"] == "pdf_too_large"

    asyncio.run(check())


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
            assert '<span class="cell-status">Read, unchecked</span>' in body["html"]
            assert {step["step"] for step in body["trace"]} == {"extract", "structure", "verify", "render"}

    asyncio.run(check())


def test_home_refusal_hides_the_previous_result_section():
    page = (ROOT / "web" / "index.html").read_text(encoding="utf-8")
    intake = page.split("async function submitIntake(getResult, pending) {", 1)[1].split("\n}\n", 1)[0]
    success = page.split("function showResult(payload,", 1)[1].split("\n}\n", 1)[0]
    assert 'document.querySelector(".results").hidden = true;' in intake
    assert 'showRefusal(requestError, error);' in intake
    assert 'document.querySelector(".results").hidden = false;' in success
    assert "result = null;" in intake and "entries = [];" in intake


def test_home_altered_parts_sentence_only_on_the_changed_cell():
    page = (ROOT / "web" / "index.html").read_text(encoding="utf-8")
    summary = page.split("function alteredPartsSummary(entry) {", 1)[1].split("\n}\n", 1)[0]
    changed = page.split("function isAlteredCell({ cell, table }) {", 1)[1].split("\n}\n", 1)[0]
    assert "if (!isAlteredCell(entry)) return null;" in summary
    for field in ("altered.table", "altered.row_path", "altered.column_path"):
        assert field in changed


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


def test_rendered_status_labels_match_the_home_legend():
    page = (ROOT / "web" / "index.html").read_text(encoding="utf-8")
    render = (ROOT / "render" / "__init__.py").read_text(encoding="utf-8")
    assert '"read_unchecked": "Read, unchecked"' in render
    assert '"held": "Held"' in render
    assert "Read, arithmetic unchecked" not in render
    assert "Held for review" not in render
    assert "<dt><strong>Read, unchecked</strong></dt>" in page
    assert "<dt><strong>Held</strong></dt>" in page


def test_zero_tolerance_reason_explains_that_rounding_is_not_allowed():
    page = (ROOT / "web" / "index.html").read_text(encoding="utf-8")
    reason = page.split("function plainReason(reason, unit, entry) {", 1)[1].split("\n}", 1)[0]
    assert "if (Number(tolerance) === 0)" in reason
    assert "this table's note does not mention rounding, so no difference is allowed." in reason
    assert "allowed for rounding (half a unit for each of the " in reason
