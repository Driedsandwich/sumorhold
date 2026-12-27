"""Regenerate the saved sample with the standard PDF pipeline."""

from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path

from pipeline import process_pdf
from runs.record import PublicInput, Run, Step
from runs.store import SAVED


PDF = Path(__file__).resolve().parents[1] / "data" / "mts_202411.pdf"
STAGES = {
    "extract": ("extractor", "tool_call", "Extract candidate grid", "Extracted the grid from the PDF."),
    "structure": ("structurer", "decision", "Infer table structure", "Inferred headers and units from the grid."),
    "verify": ("verifier", "check", "Check table arithmetic", "Ran the arithmetic checks."),
}


def make_sample() -> Run:
    pdf = PDF.read_bytes()
    public_input = PublicInput(PDF.name, sha256(pdf).hexdigest())
    started_at = datetime.now(timezone.utc)
    tables, trace = process_pdf(pdf)
    ended_at = datetime.now(timezone.utc)
    run = Run(id="mts-202411", title="Monthly Treasury Statement · November 2024",
              started_at=started_at, origin="saved", inputs=(public_input,))
    parents: dict[int, int] = {}
    for entry in trace:
        stage, table = entry["step"], entry["table"]
        role, kind, name, reason = STAGES[stage]
        details = {key: value for key, value in entry.items() if key not in {"step", "table"}}
        outcome = "ok"
        if stage == "verify":
            outcome = "held" if details["held"] else "ok"
            details = {"arithmetic": details["arithmetic"]}
        seq = len(run.steps) + 1
        run = run.append(Step(seq, role, kind, name, {"table": table}, details,
                              outcome, reason, None, parent_seq=parents.get(table)))
        parents[table] = seq

    for report in tables:
        table = report.structured.grid.number
        run = run.append(Step(
            len(run.steps) + 1, "reporter", "check", "Count table cells", {"table": table},
            {"cells": len(report.cells), "status_counts": report.status_counts},
            "ok", "Counted verified cells by status.", None, parent_seq=parents[table],
        ))
    return run.finish("completed", ended_at)


if __name__ == "__main__":
    sample = make_sample()
    (SAVED / f"{sample.id}.json").write_text(sample.to_json(), encoding="utf-8")
