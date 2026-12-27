"""Inspect uploaded MTS PDFs or look up cells in the official monthly statements."""

import re
from base64 import b64encode
from collections import OrderedDict, deque
from dataclasses import dataclass
from datetime import date
from math import ceil
from threading import Condition, Lock
from time import monotonic
from typing import Annotated, Literal
from urllib.parse import urlencode
from uuid import uuid4

import httpx
from fastapi import FastAPI, File, HTTPException, Query, Request, UploadFile
from fastapi.responses import HTMLResponse, Response
from pydantic import BaseModel, ConfigDict

from agent import find_cells, get_cell, summary
from api.altered import ALTERED_DEMO, make_altered_pdf
from app_info import TOOL_NAME
from extract import ExtractionError
from pipeline import MAX_PDF_BYTES, PDF_LOCK, process_pdf
from render import render_result, table_json
from runs.budget import Budget
from runs.replay import replay_html
from runs.store import RunStore
from source import SourceError, render_page_png, render_pages
from verify import VerifiedTable
from web import home_html, page_geometry
from web.warden import SAVED as SAVED_WARDEN_RUNS, warden_html


app = FastAPI(title=TOOL_NAME)
MAX_RESULTS = 16
STATEMENT_URL = "https://fiscaldata.treasury.gov/static-data/published-reports/mts/MonthlyTreasuryStatement_{yyyymm}.pdf"
UPSTREAM_TIMEOUT = 20.0
FETCH_LIMIT = 10
FETCH_WINDOW = 60
fetch_times: deque[float] = deque()
fetch_lock = Lock()
MAX_CACHED_MONTHS = 4


@dataclass(frozen=True)
class MonthlyStatement:
    pdf: bytes
    tables: list[VerifiedTable]


monthly_cache: OrderedDict[str, MonthlyStatement] = OrderedDict()
monthly_loading: set[str] = set()
monthly_condition = Condition()


@dataclass(frozen=True)
class Result:
    html: str
    trace: list[dict]


results: OrderedDict[str, Result] = OrderedDict()
results_lock = Lock()
run_store = RunStore()
run_budget = Budget()


def lookup(result_id: str) -> Result:
    with results_lock:
        result = results.get(result_id)
    if result is None:
        raise HTTPException(404, "Result not found or expired")
    return result


@app.get("/", response_class=HTMLResponse, include_in_schema=False)
def home() -> HTMLResponse:
    return HTMLResponse(home_html(MAX_RESULTS))


@app.get("/warden", response_class=HTMLResponse, include_in_schema=False)
def warden_page() -> HTMLResponse:
    return HTMLResponse(warden_html())


@app.get("/warden/{scenario}.json")
def warden_record(scenario: Literal["footnote_drift", "heading_rename"]) -> Response:
    return Response((SAVED_WARDEN_RUNS / f"{scenario}.json").read_bytes(), media_type="application/json")


@app.post("/tables", status_code=201)
def upload(request: Request, response: Response, file: UploadFile = File(...),
           include_pages: Literal["1"] | None = None) -> dict:
    pdf = file.file.read(MAX_PDF_BYTES + 1)
    return _pdf_result(pdf, include_pages == "1", request, response)


def _pdf_result(pdf: bytes, include_pages: bool, request: Request, response: Response) -> dict:
    try:
        tables, trace = process_pdf(pdf)
        payload = render_result(tables, trace)
        if include_pages:
            pages = sorted({table.structured.grid.page for table in tables})
            with PDF_LOCK:
                images = render_pages(pdf, pages, scale=1.5)
                if request.headers.get("X-MTS-Page-Geometry") == "1":
                    response.headers["X-MTS-Page-Geometry"] = page_geometry(pdf, pages)
            payload["source_pages"] = [
                {"page": image.page, "width_pt": image.width_pt, "height_pt": image.height_pt,
                 "png_base64": b64encode(image.png).decode("ascii")}
                for image in images
            ]
    except ExtractionError as exc:
        raise HTTPException(413 if exc.code == "pdf_too_large" else 422, detail=exc.detail()) from exc
    result_id = str(uuid4())
    with results_lock:
        results[result_id] = Result(payload["html"], payload["trace"])
        if len(results) > MAX_RESULTS:
            results.popitem(last=False)
    return {**payload, "id": result_id, "html_path": f"/tables/{result_id}.html",
            "trace_path": f"/trace/{result_id}"}


@app.get("/tables/{result_id}.html", response_class=HTMLResponse)
def html_view(result_id: str) -> HTMLResponse:
    return HTMLResponse(lookup(result_id).html, headers={"Cache-Control": "no-store"})


@app.get("/trace/{result_id}")
def trace_view(result_id: str) -> dict:
    return {"id": result_id, "steps": lookup(result_id).trace}


@app.get("/runs")
def list_runs() -> dict:
    return {"runs": run_store.list()}


@app.get("/runs/budget")
def budget_view() -> dict:
    return run_budget.snapshot()


@app.get("/runs/{run_id}.html", response_class=HTMLResponse)
def run_replay(run_id: str) -> HTMLResponse:
    run = run_store.get(run_id)
    if run is None:
        raise HTTPException(404, "Run not found")
    return HTMLResponse(replay_html(run), headers={"Cache-Control": "no-store"})


@app.get("/runs/{run_id}")
def run_detail(run_id: str) -> dict:
    run = run_store.get(run_id)
    if run is None:
        raise HTTPException(404, "Run not found")
    return run.to_dict()


class SummaryQuery(BaseModel):
    model_config = ConfigDict(extra="forbid")


class CellQuery(SummaryQuery):
    table: int
    row_path: list[str]
    column_path: list[str]


class FindQuery(SummaryQuery):
    q: str


class PageQuery(SummaryQuery):
    bbox: str | None = None
    scale: str = "2"


def _reserve_fetch() -> None:
    with fetch_lock:
        now = monotonic()
        while fetch_times and now - fetch_times[0] >= FETCH_WINDOW:
            fetch_times.popleft()
        if len(fetch_times) >= FETCH_LIMIT:
            retry_after = ceil(FETCH_WINDOW - (now - fetch_times[0]))
            raise HTTPException(
                429, detail={"code": "rate_limited", "message": "The statement fetch limit has been reached."},
                headers={"Retry-After": str(retry_after)},
            )
        fetch_times.append(now)


def _download_statement(yyyymm: str) -> bytearray:
    _reserve_fetch()
    pdf = bytearray()
    try:
        with httpx.stream(
            "GET", STATEMENT_URL.format(yyyymm=yyyymm), timeout=UPSTREAM_TIMEOUT,
            follow_redirects=False, headers={"Accept-Encoding": "identity"},
        ) as response:
            if response.status_code == 404:
                raise HTTPException(
                    404, detail={"code": "statement_not_found", "message": "The Treasury did not publish a PDF at this address."},
                )
            response.raise_for_status()
            size = response.headers.get("Content-Length", "")
            if size.isdecimal() and int(size) > MAX_PDF_BYTES:
                raise ExtractionError("The PDF exceeds the 10 MiB limit", code="pdf_too_large")
            for chunk in response.iter_bytes(chunk_size=64 * 1024):
                if len(pdf) + len(chunk) > MAX_PDF_BYTES:
                    raise ExtractionError("The PDF exceeds the 10 MiB limit", code="pdf_too_large")
                pdf.extend(chunk)
    except httpx.TimeoutException as exc:
        raise HTTPException(504, detail={"code": "upstream_timeout", "message": "The Treasury request timed out."}) from exc
    except httpx.HTTPError as exc:
        raise HTTPException(502, detail={"code": "upstream_error", "message": "The Treasury PDF could not be downloaded."}) from exc
    return pdf


def _monthly_statement(yyyymm: str) -> MonthlyStatement:
    today = date.today()
    current_month = f"{today.year:04d}{today.month:02d}"
    if not re.fullmatch(r"[0-9]{4}(?:0[1-9]|1[0-2])", yyyymm) or not "201501" <= yyyymm <= current_month:
        raise HTTPException(
            400, detail={"code": "invalid_month", "message": "Use YYYYMM from 201501 through the current month."},
        )
    with monthly_condition:
        # Recheck after any in-progress load of this month finishes.
        monthly_condition.wait_for(lambda: yyyymm not in monthly_loading)
        if yyyymm in monthly_cache:
            return monthly_cache[yyyymm]
        monthly_loading.add(yyyymm)

    try:
        pdf = bytes(_download_statement(yyyymm))
        tables, _ = process_pdf(pdf)
        statement = MonthlyStatement(pdf, tables)
        with monthly_condition:
            monthly_cache[yyyymm] = statement
            if len(monthly_cache) > MAX_CACHED_MONTHS:
                monthly_cache.popitem(last=False)
        return statement
    except ExtractionError as exc:
        raise HTTPException(413 if exc.code == "pdf_too_large" else 422, detail=exc.detail()) from exc
    finally:
        with monthly_condition:
            monthly_loading.remove(yyyymm)
            monthly_condition.notify_all()


@app.get("/demo/altered")
def altered_demo(request: Request, response: Response, query: Annotated[SummaryQuery, Query()]) -> dict:
    statement = _monthly_statement(ALTERED_DEMO["month"])
    try:
        pdf = make_altered_pdf(statement.pdf, statement.tables)
    except ExtractionError as exc:
        raise HTTPException(422, detail=exc.detail()) from exc
    response.headers["Cache-Control"] = "no-store"
    return {**_pdf_result(pdf, True, request, response), "altered": ALTERED_DEMO}


@app.get("/statements/{yyyymm}/summary")
def statement_summary(yyyymm: str, query: Annotated[SummaryQuery, Query()]) -> dict:
    return {"summary": summary(_monthly_statement(yyyymm).tables)}


@app.get("/statements/{yyyymm}/tables")
def statement_tables(yyyymm: str, query: Annotated[SummaryQuery, Query()]) -> dict:
    return {"tables": [table_json(table) for table in _monthly_statement(yyyymm).tables]}


@app.get("/statements/{yyyymm}/cell")
def statement_cell(yyyymm: str, query: Annotated[CellQuery, Query()]) -> dict:
    result = get_cell(_monthly_statement(yyyymm).tables, query.table, query.row_path, query.column_path)
    if "code" in result:
        raise HTTPException(404, detail=result)
    bbox = urlencode({"bbox": ",".join(map(str, result["bbox"]))}, safe=",")
    result["source_image"] = f"/statements/{yyyymm}/page/{result['page']}.png?{bbox}"
    return result


@app.get("/statements/{yyyymm}/find")
def statement_find(yyyymm: str, query: Annotated[FindQuery, Query()]) -> dict:
    return {"cells": find_cells(_monthly_statement(yyyymm).tables, query.q)}


@app.get("/statements/{yyyymm}/page/{n}.png", response_class=Response,
         responses={200: {"content": {"image/png": {}}}})
def statement_page(yyyymm: str, n: int, query: Annotated[PageQuery, Query()], request: Request) -> Response:
    statement = _monthly_statement(yyyymm)
    headers = {}
    try:
        try:
            scale = float(query.scale)
        except ValueError as exc:
            raise SourceError("Scale must be a number from 1.0 through 3.0.", code="invalid_scale") from exc
        try:
            bbox = None if query.bbox is None else [float(point) for point in query.bbox.split(",")]
        except ValueError as exc:
            raise SourceError("BBox must contain four numbers.", code="invalid_bbox") from exc
        with PDF_LOCK:
            png = render_page_png(statement.pdf, n, scale, bbox)
            if request.headers.get("X-MTS-Page-Geometry") == "1":
                headers["X-MTS-Page-Geometry"] = page_geometry(statement.pdf, [n])
    except SourceError as exc:
        raise HTTPException(404 if exc.code == "page_not_found" else 400, detail=exc.detail()) from exc
    return Response(content=png, media_type="image/png", headers=headers)
