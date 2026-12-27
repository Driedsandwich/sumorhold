"""Score the bundled statements against local Treasury API snapshots."""

import json
from pathlib import Path

import pymupdf

from eval.run import compare, load_oracle, pipeline_rows, printed_threshold, target_regions
from rules import DEFAULT_RULES
from warden.gate import read
from warden.scenarios import MONTHS, NO_FOOTNOTE_RULES, load_statement, pdf_path


def evaluate(directory: Path) -> str:
    results = []
    for month in MONTHS:
        statement = load_statement(month)
        with pymupdf.open(stream=statement.pdf, filetype="pdf") as document:
            thresholds = {number: printed_threshold(document[index], top, bottom)
                          for number, (index, top, bottom) in target_regions(document).items()}
        oracle = {number: load_oracle(pdf_path(month).with_name(f"api_mts_table_{number}_{month}.json"), number)
                  for number in (1, 4)}
        for label, rules in (("footnote_disabled", NO_FOOTNOTE_RULES), ("default", DEFAULT_RULES)):
            reading = read(statement, rules)
            if reading.rejection:
                raise ValueError(f"{month} {label}: {reading.rejection}")
            matches = eligible = 0
            for table in reading.tables:
                number = table.structured.grid.number
                checks, _ = compare(pipeline_rows(table), oracle[number], number, True, thresholds.get(number))
                amounts = [check for check in checks if check.expected is not None]
                eligible += len(amounts)
                matches += sum(check.value_and_headers_ok for check in amounts)
            results.append({"month": month, "rules": label, "held": reading.held,
                            "arithmetic_passed": sum(table.arithmetic.passed for table in reading.tables),
                            "api_matches": matches, "api_eligible": eligible})
    lines = [
        "# Warden offline evaluation", "",
        "Original Treasury PDFs and bundled API snapshots. Superscript recognition was deliberately disabled "
        "in the first rule set. API agreement requires both the value and the full heading paths to match.",
        "", f"PyMuPDF {pymupdf.VersionBind}.", "",
        "| Month | Rules | Held cells | Passing checks | API matches / eligible |",
        "| --- | --- | ---: | ---: | ---: |",
    ]
    for item in results:
        lines.append("| {month} | {rules} | {held} | {arithmetic_passed} | {api_matches}/{api_eligible} |".format(**item))
    markdown = "\n".join(lines) + "\n"
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "warden-eval.json").write_text(
        json.dumps({"pymupdf": pymupdf.VersionBind, "results": results}, indent=2) + "\n", encoding="utf-8",
    )
    (directory / "warden-eval.md").write_text(markdown, encoding="utf-8")
    return markdown
