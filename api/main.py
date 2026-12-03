"""Upload an MTS PDF and inspect the resulting tables and trace."""

from collections import OrderedDict
from dataclasses import dataclass
from threading import Lock
from uuid import uuid4

from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.responses import HTMLResponse

from extract import ExtractionError
from pipeline import MAX_PDF_BYTES, process_pdf
from render import document_html, table_json


app = FastAPI(title="Verified Treasury Tables")
MAX_RESULTS = 16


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
    if len(pdf) > MAX_PDF_BYTES:
        raise HTTPException(413, "The PDF exceeds the 10 MiB limit")
    try:
        tables, trace = process_pdf(pdf)
    except ExtractionError as exc:
        raise HTTPException(422, str(exc)) from exc
    payload = [table_json(table) for table in tables]
    html = document_html(tables)
    trace.append({"step": "render", "formats": ["json", "html"]})
    result_id = str(uuid4())
    with results_lock:
        results[result_id] = Result(html, trace)
        if len(results) > MAX_RESULTS:
            results.popitem(last=False)
    return {"id": result_id, "tables": payload, "html_path": f"/tables/{result_id}.html",
            "trace_path": f"/trace/{result_id}"}


@app.get("/tables/{result_id}.html", response_class=HTMLResponse)
def html_view(result_id: str) -> HTMLResponse:
    return HTMLResponse(lookup(result_id).html, headers={"Cache-Control": "no-store"})


@app.get("/trace/{result_id}")
def trace_view(result_id: str) -> dict:
    return {"id": result_id, "steps": lookup(result_id).trace}
