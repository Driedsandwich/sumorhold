import asyncio
from collections import Counter, OrderedDict
from pathlib import Path

import httpx

from agent import get_cell
from api import main
from api.altered import make_altered_pdf
from pipeline import process_pdf


PDF = Path(__file__).resolve().parents[1] / "heldout" / "mts_202508.pdf"
ROW = ["FY 2025", "Year-to-Date"]
RECEIPTS_REASON = "Stated total vs component sum failed. Printed estimate 4691953, calculated 4690952, tolerance 6.0"
DEFICIT_REASON_PREFIX = "Deficit/surplus vs outlays less receipts failed"


def test_altered_copy_holds_only_two_year_to_date_cells():
    pdf = PDF.read_bytes()
    original, _ = process_pdf(pdf)
    altered, _ = process_pdf(make_altered_pdf(pdf, original))
    counts = Counter()
    for table in altered:
        counts.update(table.status_counts)
    assert counts == {"arithmetic_checked": 469, "read_unchecked": 18, "held": 2}

    receipts = get_cell(altered, 1, ROW, ["Receipts"])
    assert receipts["status"] == "held" and receipts["source_text"] == "4,691,953"
    assert receipts["reasons"] == [RECEIPTS_REASON]
    deficit = get_cell(altered, 1, ROW, ["Deficit/Surplus (-)"])
    assert deficit["status"] == "held"
    assert len(deficit["reasons"]) == 1 and deficit["reasons"][0].startswith(DEFICIT_REASON_PREFIX)


def test_http_altered_copy_uses_the_month_cache_and_upload_result_store(monkeypatch):
    downloads = []

    def download(month):
        downloads.append(month)
        assert month == "202508"
        return PDF.read_bytes()

    monkeypatch.setattr(main, "_download_statement", download)
    monkeypatch.setattr(main, "monthly_cache", OrderedDict())
    monkeypatch.setattr(main, "results", OrderedDict())

    async def check():
        transport = httpx.ASGITransport(app=main.app)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            assert (await client.get("/demo/altered", params={"printed_after": "7"})).status_code == 422
            response = await client.get("/demo/altered", headers={"X-MTS-Page-Geometry": "1"})
            assert response.status_code == 200
            assert "X-MTS-Page-Geometry" in response.headers
            assert response.headers["Cache-Control"] == "no-store"
            body = response.json()
            assert set(body) == {"id", "tables", "html", "trace", "html_path", "trace_path", "source_pages", "altered"}
            assert body["altered"] == {
                "month": "202508", "table": 1, "row_path": ROW, "column_path": ["Receipts"],
                "printed_before": "4,690,953", "printed_after": "4,691,953",
            }
            assert [image["page"] for image in body["source_pages"]] == [5, 10]
            cells = [cell for table in body["tables"] for row in table["rows"] for cell in row["cells"]]
            assert Counter(cell["status"] for cell in cells) == {
                "arithmetic_checked": 469, "read_unchecked": 18, "held": 2,
            }
            held = [cell for cell in cells if cell["status"] == "held"]
            assert [(cell["row_header_path"], cell["column_header_path"]) for cell in held] == [
                (ROW, ["Receipts"]), (ROW, ["Deficit/Surplus (-)"]),
            ]
            assert held[0]["reasons"] == [RECEIPTS_REASON]
            assert held[1]["reasons"][0].startswith(DEFICIT_REASON_PREFIX)
            assert (await client.get(body["html_path"])).text == body["html"]
            assert (await client.get(body["trace_path"])).json() == {"id": body["id"], "steps": body["trace"]}

            original = await client.get("/statements/202508/cell", params=[
                ("table", 1), ("row_path", ROW[0]), ("row_path", ROW[1]), ("column_path", "Receipts"),
            ])
            assert original.json()["source_text"] == "4,690,953"
            assert original.json()["status"] == "arithmetic_checked"
            assert downloads == ["202508"]

    asyncio.run(check())
