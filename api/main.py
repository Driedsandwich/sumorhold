"""Inspect uploaded MTS PDFs or look up cells in the official monthly statements."""

import re
from collections import OrderedDict, deque
from dataclasses import dataclass
from datetime import date
from math import ceil
from threading import Condition, Lock
from time import monotonic
from typing import Annotated
from uuid import uuid4

import httpx
from fastapi import FastAPI, File, HTTPException, Query, UploadFile
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, ConfigDict

from agent import find_cells, get_cell, summary
from app_info import TOOL_NAME
from extract import ExtractionError
from pipeline import MAX_PDF_BYTES, process_pdf
from render import render_result
from verify import VerifiedTable


app = FastAPI(title=TOOL_NAME)
MAX_RESULTS = 16
STATEMENT_URL = "https://fiscaldata.treasury.gov/static-data/published-reports/mts/MonthlyTreasuryStatement_{yyyymm}.pdf"
UPSTREAM_TIMEOUT = 20.0
FETCH_LIMIT = 10
FETCH_WINDOW = 60
fetch_times: deque[float] = deque()
fetch_lock = Lock()
MAX_CACHED_MONTHS = 4
monthly_cache: OrderedDict[str, list[VerifiedTable]] = OrderedDict()
monthly_loading: set[str] = set()
monthly_condition = Condition()


@dataclass(frozen=True)
class Result:
    html: str
    trace: list[dict]


results: OrderedDict[str, Result] = OrderedDict()
results_lock = Lock()


def lookup(result_id: str) -> Result:
    with results_lock:
        result = results.get(result_id)
    if result is None:
        raise HTTPException(404, "Result not found or expired")
    return result


@app.post("/tables", status_code=201)
def upload(file: UploadFile = File(...)) -> dict:
    pdf = file.file.read(MAX_PDF_BYTES + 1)
    try:
        tables, trace = process_pdf(pdf)
    except ExtractionError as exc:
        raise HTTPException(413 if exc.code == "pdf_too_large" else 422, detail=exc.detail()) from exc
    payload = render_result(tables, trace)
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


class SummaryQuery(BaseModel):
    model_config = ConfigDict(extra="forbid")


class CellQuery(SummaryQuery):
    table: int
    row_path: list[str]
    column_path: list[str]


class FindQuery(SummaryQuery):
    q: str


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


def _monthly_tables(yyyymm: str) -> list[VerifiedTable]:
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
        tables, _ = process_pdf(bytes(_download_statement(yyyymm)))
        with monthly_condition:
            monthly_cache[yyyymm] = tables
            if len(monthly_cache) > MAX_CACHED_MONTHS:
                monthly_cache.popitem(last=False)
        return tables
    except ExtractionError as exc:
        raise HTTPException(413 if exc.code == "pdf_too_large" else 422, detail=exc.detail()) from exc
    finally:
        with monthly_condition:
            monthly_loading.remove(yyyymm)
            monthly_condition.notify_all()


@app.get("/statements/{yyyymm}/summary")
def statement_summary(yyyymm: str, query: Annotated[SummaryQuery, Query()]) -> dict:
    return {"summary": summary(_monthly_tables(yyyymm))}


@app.get("/statements/{yyyymm}/cell")
def statement_cell(yyyymm: str, query: Annotated[CellQuery, Query()]) -> dict:
    result = get_cell(_monthly_tables(yyyymm), query.table, query.row_path, query.column_path)
    if "code" in result:
        raise HTTPException(404, detail=result)
    return result


@app.get("/statements/{yyyymm}/find")
def statement_find(yyyymm: str, query: Annotated[FindQuery, Query()]) -> dict:
    return {"cells": find_cells(_monthly_tables(yyyymm), query.q)}
