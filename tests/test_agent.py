import asyncio
from base64 import b64decode
from contextlib import contextmanager
from pathlib import Path
import sys

import httpx
import pymupdf
import pytest
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from mcp.types import ImageContent

from agent import find_cells, get_cell, summary
from api import main
from app_info import TOOL_NAME
import mcp_server
from pipeline import MAX_PDF_BYTES, process_pdf


ROOT = Path(__file__).resolve().parents[1]
PDF = ROOT / "data" / "mts_202411.pdf"
MONTH = "/statements/202411"
OFFICIAL_URL = (
    "https://fiscaldata.treasury.gov/static-data/published-reports/mts/MonthlyTreasuryStatement_{month}.pdf"
)
ROW = ["FY 2025", "November"]
COLUMN = ["Deficit/Surplus (-)"]
QUERY = "this month withheld refunds"
CELL_PARAMS = {"table": 1, "row_path": ROW, "column_path": COLUMN}


@pytest.fixture(scope="module")
def pdf():
    return PDF.read_bytes()


@pytest.fixture(scope="module")
def tables(pdf):
    return process_pdf(pdf)[0]


def test_summary_and_exact_cell(tables):
    first, fourth = summary(tables)
    assert (first["number"], fourth["number"]) == (1, 4)
    assert first["page"] == 5 and first["status_counts"]["arithmetic_checked"] == 48
    assert ROW in first["row_paths"] and COLUMN in first["column_paths"]
    cell = get_cell(tables, 1, ROW, COLUMN)
    assert cell["value"] == 366763 and cell["source_text"] == "366,763"
    assert cell["unit"] == first["unit"] and cell["page"] == first["page"]
    assert len(cell["bbox"]) == 4
    assert cell["status"] == "arithmetic_checked" and cell["reasons"] == []
    subtotal, deficit = cell["arithmetic_checks"]
    assert subtotal["role"] == "component"
    assert {
        "row_path": ["FY 2025", "Year-to-Date"], "column_path": COLUMN, "role": "total",
    } in subtotal["peers"]
    assert deficit["role"] == "total"
    assert [peer["column_path"] for peer in deficit["peers"]] == [["Receipts"], ["Outlays"]]


def test_cell_refusal_ranks_only_by_word_overlap(tables):
    refusal = get_cell(tables, 1, ["fy 2025", "November"], ["Receipts"])
    assert refusal["code"] == "no_exact_match"
    assert len(refusal["candidates"]) == 5
    assert refusal["candidates"][0] == {"row_path": ROW, "column_path": ["Receipts"]}
    assert all(set(candidate) == {"row_path", "column_path"} for candidate in refusal["candidates"])
    for bad_row in (["November"], ["November", "FY 2025"], ["FY 2025", "November "]):
        assert get_cell(tables, 1, bad_row, COLUMN)["code"] == "no_exact_match"
    assert get_cell(tables, 99, ROW, COLUMN)["candidates"] == []
    assert get_cell(tables, 1, ["zzzz"], ["xxxx"])["candidates"] == []
    assert get_cell([tables[0], tables[0]], 1, ROW, COLUMN)["code"] == "no_exact_match"


def test_find_requires_every_whole_word_and_limits_results(tables):
    (match,) = find_cells(tables, "THIS-MONTH withheld refunds")
    assert match["table"] == 4
    assert match["row_path"] == ["Individual Income Taxes", "Withheld"]
    assert match["column_path"] == ["This Month", "Refunds (Deduct)"]
    assert "bbox" not in match
    assert find_cells(tables, QUERY + " nonexistent") == []
    assert find_cells(tables, "withhold") == []
    assert find_cells(tables, " - ") == []
    assert len(find_cells(tables, "receipts")) == 10
    assert len(find_cells(tables, "receipts", limit=2)) == 2
    assert find_cells(tables, "receipts", limit=0) == []


def test_mcp_agent_tools_over_stdio(tmp_path):
    invalid = tmp_path / "invalid.pdf"
    invalid.write_bytes(b"invalid document")
    large = tmp_path / "large.pdf"
    with large.open("wb") as stream:
        stream.truncate(MAX_PDF_BYTES + 1)

    async def check():
        params = StdioServerParameters(command=sys.executable, args=[str(ROOT / "mcp_server.py")])
        async with stdio_client(params) as (receive, send):
            async with ClientSession(receive, send) as session:
                assert (await session.initialize()).serverInfo.name == TOOL_NAME
                assert {tool.name for tool in (await session.list_tools()).tools} >= {
                    "verified_table", "load_statement_file", "get_cell", "find_cells",
                }

                async def call(name, args):
                    result = await session.call_tool(name, args)
                    assert not result.isError
                    return result.structuredContent

                loaded = await call("load_statement_file", {"path": str(PDF)})
                assert [table["number"] for table in loaded["summary"]] == [1, 4]
                handle = {"statement_id": loaded["statement_id"]}
                cell = await call("get_cell", {**handle, **CELL_PARAMS})
                assert cell["value"] == 366763
                refusal = await call("get_cell", {**handle, **CELL_PARAMS, "row_path": ["November"]})
                assert refusal["error"]["code"] == "no_exact_match"
                assert len(refusal["error"]["candidates"]) <= 5
                found = await call("find_cells", {**handle, "query": QUERY})
                assert found["cells"][0]["row_path"] == ["Individual Income Taxes", "Withheld"]
                expired = await call("find_cells", {"statement_id": "expired", "query": QUERY})
                assert expired["error"]["code"] == "unknown_statement_id"
                for path, code in (
                    ("file.txt", "invalid_file_path"),
                    (tmp_path / "absent.pdf", "file_unreadable"),
                    (invalid, "invalid_pdf"),
                    (large, "pdf_too_large"),
                ):
                    denied = await call("load_statement_file", {"path": str(path)})
                    assert denied["error"]["code"] == code

    asyncio.run(check())


def test_mcp_evicts_oldest_loaded_statement(monkeypatch, tables):
    monkeypatch.setattr(mcp_server, "statements", mcp_server.OrderedDict())
    monkeypatch.setattr(mcp_server, "process_pdf", lambda _: (tables, []))
    ids = [mcp_server.load_statement_file(str(PDF))["statement_id"] for _ in range(8)]
    assert mcp_server.get_cell(ids[0], **CELL_PARAMS)["value"] == 366763
    latest = mcp_server.load_statement_file(str(PDF))["statement_id"]
    assert len(mcp_server.statements) == 8
    assert mcp_server.get_cell(ids[0], **CELL_PARAMS)["error"]["code"] == "unknown_statement_id"
    assert mcp_server.get_cell(ids[1], **CELL_PARAMS)["value"] == 366763
    assert mcp_server.get_cell(latest, **CELL_PARAMS)["value"] == 366763


@pytest.fixture
def mock_upstream(monkeypatch):
    monkeypatch.setattr(main, "fetch_times", main.deque())
    monkeypatch.setattr(main, "monthly_cache", main.OrderedDict())
    requests = []

    def install(handler, months=("202411",)):
        urls = {OFFICIAL_URL.format(month=month) for month in months}

        def check_request(request):
            requests.append(request)
            assert str(request.url) in urls
            assert request.method == "GET"
            assert set(request.extensions["timeout"].values()) == {20.0}
            return handler(request)

        @contextmanager
        def stream(*args, **kwargs):
            client_options = {key: kwargs.pop(key) for key in ("timeout", "follow_redirects")}
            with httpx.Client(transport=httpx.MockTransport(check_request), **client_options) as client:
                with client.stream(*args, **kwargs) as response:
                    yield response

        monkeypatch.setattr(main.httpx, "stream", stream)
        return requests

    return install


def asgi_client():
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=main.app), base_url="http://testserver")


def test_home_has_supported_scope_and_month_choices():
    async def check():
        async with asgi_client() as client:
            response = await client.get("/")
            assert response.status_code == 200
            assert response.headers["content-type"].startswith("text/html")
            assert "only <strong>Table 1 and Table 4</strong> of U.S. Monthly Treasury Statement PDFs." in response.text
            assert TOOL_NAME in response.text
            assert 'class="palette-2"' in response.text
            for month in ("202407", "202411", "202503", "202508", "202606", "202609"):
                assert f'name="month" type="radio" value="{month}"' in response.text
            assert 'value="202508" checked' in response.text
            upload_note = (
                "The PDF is sent to this server for processing. The server does not save the PDF or its page images. "
                "To show the page crops, this page asks for the page images with each upload; they come back only in the reply to that upload. "
                "For each upload or altered copy, the server does keep two things, in memory only: a result page with the tables "
                "(no page images) and the processing trace (the record of each processing step). "
                f"It keeps them for the {main.MAX_RESULTS} most recent uploads and altered copies across all users, "
                "drops older ones, and loses all of them when it restarts. "
                "The result page and the trace each have an address with a random ID. "
                "The server sends these addresses only in its reply to the request that made them (an upload, or opening the altered copy; HTTP API users get them as html_path and trace_path); "
                "this page does not show them. Anyone who has one of these addresses can open the result page or trace it points to."
            )
            assert f'<p id="upload-note">{upload_note}</p>' in response.text

    asyncio.run(check())


def test_http_monthly_tables_match_upload_and_share_cache(mock_upstream, pdf, monkeypatch):
    calls = mock_upstream(lambda _: httpx.Response(200, content=pdf))
    monkeypatch.setattr(main, "results", main.OrderedDict())

    async def check():
        async with asgi_client() as client:
            response = await client.get(MONTH + "/tables")
            assert response.status_code == 200
            uploaded = await client.post("/tables", files={"file": ("mts.pdf", pdf, "application/pdf")})
            assert uploaded.status_code == 201
            assert response.json() == {"tables": uploaded.json()["tables"]}
            assert (await client.get(MONTH + "/summary")).status_code == 200
            assert (await client.get("/statements/2024-11/tables")).json()["detail"]["code"] == "invalid_month"
            extra = await client.get(MONTH + "/tables", params={"url": "https://example.test"})
            assert extra.status_code == 422 and extra.json()["detail"][0]["type"] == "extra_forbidden"

    asyncio.run(check())
    assert len(calls) == 1


def test_http_monthly_tables_share_limit_and_allow_cache_hits(mock_upstream, pdf, monkeypatch):
    def handler(request):
        if str(request.url) == OFFICIAL_URL.format(month="202411"):
            return httpx.Response(200, content=pdf)
        return httpx.Response(404)

    calls = mock_upstream(handler, ("202411", "202410"))
    monkeypatch.setattr(main, "monotonic", lambda: 100.0)
    uncached = "/statements/202410"

    async def check():
        async with asgi_client() as client:
            assert (await client.get(MONTH + "/summary")).status_code == 200
            assert (await client.get(uncached + "/tables")).status_code == 404
            for _ in range(main.FETCH_LIMIT - 2):
                assert (await client.get(uncached + "/summary")).status_code == 404
            blocked = await client.get(uncached + "/tables")
            assert blocked.status_code == 429 and blocked.headers["Retry-After"] == "60"
            assert blocked.json()["detail"]["code"] == "rate_limited"
            assert (await client.get(MONTH + "/tables")).status_code == 200

    asyncio.run(check())
    assert len(calls) == main.FETCH_LIMIT


def test_month_endpoints(mock_upstream, pdf):
    calls = mock_upstream(lambda _: httpx.Response(200, content=pdf))

    async def check():
        async with asgi_client() as client:
            assert main.app.title == TOOL_NAME
            info = await client.get(MONTH + "/summary")
            assert info.status_code == 200
            assert [table["number"] for table in info.json()["summary"]] == [1, 4]
            cell = await client.get(MONTH + "/cell", params=CELL_PARAMS)
            assert cell.status_code == 200 and cell.json()["value"] == 366763
            repeated = await client.get(MONTH + "/cell", params=CELL_PARAMS)
            assert repeated.json() == cell.json()
            found = await client.get(MONTH + "/find", params={"q": QUERY})
            assert found.status_code == 200 and len(found.json()["cells"]) == 1
            miss = await client.get(MONTH + "/cell", params={**CELL_PARAMS, "column_path": ["deficit"]})
            assert miss.status_code == 404
            assert miss.json()["detail"]["code"] == "no_exact_match"
            assert len(miss.json()["detail"]["candidates"]) <= 5

    asyncio.run(check())
    assert len(calls) == 1


@pytest.mark.parametrize("concurrent", [False, True])
def test_twelve_cell_requests_share_one_fetch(mock_upstream, pdf, concurrent):
    calls = mock_upstream(lambda _: httpx.Response(200, content=pdf))

    async def check():
        async with asgi_client() as client:
            requests = [client.get(MONTH + "/cell", params=CELL_PARAMS) for _ in range(12)]
            if concurrent:
                responses = await asyncio.gather(*requests)
            else:
                responses = [await request for request in requests]
            expected = responses[0].json()
            assert expected["value"] == 366763
            assert all(response.status_code == 200 and response.json() == expected for response in responses)

    asyncio.run(check())
    assert len(calls) == 1


def test_month_cache_evicts_oldest_inserted(mock_upstream, pdf):
    # Keep the requested months out of calendar order to distinguish FIFO from sorting.
    months = ("202411", "202407", "202410", "202409", "202408")
    calls = mock_upstream(lambda _: httpx.Response(200, content=pdf), months)

    async def check():
        async with asgi_client() as client:
            async def get(month):
                response = await client.get(f"/statements/{month}/summary")
                assert response.status_code == 200
                return response.json()

            first = await get(months[0])
            for month in months[1:4]:
                await get(month)
            assert await get(months[0]) == first
            await get(months[4])
            await get(months[1])
            assert await get(months[0]) == first

    asyncio.run(check())
    assert [str(request.url) for request in calls] == [
        OFFICIAL_URL.format(month=month) for month in (*months, months[0])
    ]


class OversizeStream(httpx.SyncByteStream):
    def __iter__(self):
        chunk = b"x" * (64 * 1024)
        for _ in range(MAX_PDF_BYTES // len(chunk) + 1):
            yield chunk


def timeout(request):
    raise httpx.ReadTimeout("timed out", request=request)


@pytest.mark.parametrize(("handler", "status", "code"), [
    (lambda _: httpx.Response(404), 404, "statement_not_found"),
    (timeout, 504, "upstream_timeout"),
    (lambda _: httpx.Response(500), 502, "upstream_error"),
    (lambda _: httpx.Response(302, headers={"Location": "https://example.test/file.pdf"}), 502, "upstream_error"),
    (lambda _: httpx.Response(200, headers={"Content-Length": str(MAX_PDF_BYTES + 1)}), 413, "pdf_too_large"),
    (lambda _: httpx.Response(200, stream=OversizeStream()), 413, "pdf_too_large"),
    (lambda _: httpx.Response(200, content=b"invalid document"), 422, "invalid_pdf"),
])
def test_http_upstream_errors_are_not_cached(mock_upstream, handler, status, code):
    calls = mock_upstream(handler)

    async def check():
        async with asgi_client() as client:
            for _ in range(2):
                response = await client.get(MONTH + "/summary")
                assert response.status_code == status
                assert response.json()["detail"]["code"] == code

    asyncio.run(check())
    assert len(calls) == 2


def test_http_rejects_invalid_months_and_url_input(mock_upstream):
    calls = mock_upstream(lambda _: pytest.fail("Unexpected upstream request"))

    async def check():
        async with asgi_client() as client:
            for month in ("2024-11", "202413", "２０１５０１", "201412", "999912", "example.test"):
                response = await client.get(f"/statements/{month}/summary")
                assert response.status_code == 400
                assert response.json()["detail"]["code"] == "invalid_month"
            for endpoint, params in (("summary", {}), ("cell", CELL_PARAMS), ("find", {"q": QUERY})):
                response = await client.get(
                    f"{MONTH}/{endpoint}", params={**params, "url": "https://example.test/file.pdf"},
                )
                assert response.status_code == 422
                assert response.json()["detail"][0]["type"] == "extra_forbidden"

    asyncio.run(check())
    assert calls == []


def test_http_fetch_limit_and_retry_after(monkeypatch, mock_upstream, pdf):
    def handler(request):
        if str(request.url) == OFFICIAL_URL.format(month="202411"):
            return httpx.Response(200, content=pdf)
        return httpx.Response(404)

    calls = mock_upstream(handler, ("202411", "202410"))
    uncached = "/statements/202410"
    now = 100.0
    monkeypatch.setattr(main, "monotonic", lambda: now)

    async def check():
        nonlocal now
        async with asgi_client() as client:
            assert (await client.get(MONTH + "/summary")).status_code == 200
            for _ in range(9):
                assert (await client.get(uncached + "/summary")).status_code == 404
                assert (await client.get(MONTH + "/cell", params=CELL_PARAMS)).status_code == 200
            now += 1.1
            blocked = await client.get(uncached + "/find", params={"q": QUERY})
            assert blocked.status_code == 429 and blocked.headers["Retry-After"] == "59"
            assert blocked.json()["detail"] == {
                "code": "rate_limited", "message": "The statement fetch limit has been reached.",
            }
            assert (await client.get(MONTH + "/find", params={"q": QUERY})).status_code == 200
            assert len(calls) == 10
            now = 160.0
            assert (await client.get(uncached + "/summary")).status_code == 404

    asyncio.run(check())
    assert len(calls) == 11


def test_http_source_page_from_cell(mock_upstream, pdf, tables):
    calls = mock_upstream(lambda _: httpx.Response(200, content=pdf))

    async def check():
        async with asgi_client() as client:
            plain = await client.get(MONTH + "/page/5.png", params={"scale": 1})
            assert plain.status_code == 200 and plain.headers["content-type"] == "image/png"
            pixmap = pymupdf.Pixmap(plain.content)
            assert (pixmap.width, pixmap.height) == (612, 792)

            cell = (await client.get(MONTH + "/cell", params=CELL_PARAMS)).json()
            link = cell.pop("source_image")
            expected = get_cell(tables, 1, ROW, COLUMN)
            assert cell == {**expected, "bbox": list(expected["bbox"])}
            assert link.startswith(MONTH + "/page/5.png?bbox=")
            marked = await client.get(link)
            assert marked.status_code == 200 and marked.headers["content-type"] == "image/png"
            pixmap = pymupdf.Pixmap(marked.content)
            assert (pixmap.width, pixmap.height) == (1224, 1584)
            x0, y0, x1, y1 = cell["bbox"]
            red, green, blue = pixmap.pixel(int(x0 + x1), int(y0 + y1))
            assert red > green > blue

    asyncio.run(check())
    assert len(calls) == 1


def test_http_source_page_refusals(mock_upstream, pdf):
    calls = mock_upstream(lambda _: httpx.Response(200, content=pdf))

    async def check():
        async with asgi_client() as client:
            for path, params, status, code in (
                ("/statements/202413/page/5.png", {}, 400, "invalid_month"),
                (MONTH + "/page/0.png", {}, 404, "page_not_found"),
                (MONTH + "/page/5.png", {"bbox": "1,2,3"}, 400, "invalid_bbox"),
                (MONTH + "/page/5.png", {"bbox": "1,2,3,x"}, 400, "invalid_bbox"),
                (MONTH + "/page/5.png", {"bbox": "1,2,613,4"}, 400, "invalid_bbox"),
                (MONTH + "/page/5.png", {"scale": "wide"}, 400, "invalid_scale"),
                (MONTH + "/page/5.png", {"scale": "3.1"}, 400, "invalid_scale"),
            ):
                response = await client.get(path, params=params)
                assert response.status_code == status
                assert response.json()["detail"]["code"] == code

    asyncio.run(check())
    assert len(calls) == 1


def test_http_source_page_shares_fetch_limit(monkeypatch, mock_upstream, pdf):
    def handler(request):
        if str(request.url) == OFFICIAL_URL.format(month="202411"):
            return httpx.Response(200, content=pdf)
        return httpx.Response(404)

    calls = mock_upstream(handler, ("202411", "202410"))
    monkeypatch.setattr(main, "monotonic", lambda: 100.0)
    uncached = "/statements/202410"

    async def check():
        async with asgi_client() as client:
            assert (await client.get(MONTH + "/summary")).status_code == 200
            for _ in range(9):
                assert (await client.get(uncached + "/page/5.png")).status_code == 404
            for endpoint in ("/page/5.png", "/summary"):
                blocked = await client.get(uncached + endpoint)
                assert blocked.status_code == 429 and blocked.headers["Retry-After"] == "60"
                assert blocked.json()["detail"]["code"] == "rate_limited"
            assert (await client.get(MONTH + "/page/5.png")).status_code == 200

    asyncio.run(check())
    assert len(calls) == 10


def test_mcp_source_image_over_stdio():
    async def check():
        params = StdioServerParameters(command=sys.executable, args=[str(ROOT / "mcp_server.py")])
        async with stdio_client(params) as (receive, send):
            async with ClientSession(receive, send) as session:
                await session.initialize()
                assert "get_source_image" in {tool.name for tool in (await session.list_tools()).tools}
                loaded = await session.call_tool("load_statement_file", {"path": str(PDF)})
                handle = {"statement_id": loaded.structuredContent["statement_id"]}
                # The image uses the PDF loaded earlier, identified by its handle.
                cell = await session.call_tool("get_cell", {**handle, **CELL_PARAMS})
                page, bbox = (cell.structuredContent[key] for key in ("page", "bbox"))
                args = {**handle, "page": page, "bbox": bbox}
                result = await session.call_tool("get_source_image", args)
                assert not result.isError and result.structuredContent is None
                (image,) = result.content
                assert isinstance(image, ImageContent) and image.mimeType == "image/png"
                png = pymupdf.Pixmap(b64decode(image.data, validate=True))
                x0, y0, x1, y1 = bbox
                expected = (pymupdf.Rect(x0 - 36, y0 - 36, x1 + 36, y1 + 36) * pymupdf.Matrix(2, 2)).irect
                assert (png.width, png.height) == (expected.width, expected.height)
                refusal = await session.call_tool("get_source_image", {**args, "page": 0})
                assert refusal.structuredContent["error"]["code"] == "page_not_found"

    asyncio.run(check())
