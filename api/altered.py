"""Make the fixed August 2025 altered copy in memory for the held-cell demo."""

import pymupdf

from agent import get_cell
from extract import ExtractionError
from pipeline import PDF_LOCK
from verify import VerifiedTable


ALTERED_DEMO = {
    "month": "202508",
    "table": 1,
    "row_path": ["FY 2025", "Year-to-Date"],
    "column_path": ["Receipts"],
    "printed_before": "4,690,953",
    "printed_after": "4,691,953",
}


def make_altered_pdf(pdf: bytes, tables: list[VerifiedTable]) -> bytes:
    """Replace just the Table 1 receipt at the verified August 2025 source box."""
    demo = ALTERED_DEMO
    cell = get_cell(tables, demo["table"], demo["row_path"], demo["column_path"])
    if "code" in cell or cell["source_text"] != demo["printed_before"]:
        raise ExtractionError("The expected August 2025 receipts amount could not be found",
                              code="altered_demo_unavailable")
    with PDF_LOCK, pymupdf.open(stream=pdf, filetype="pdf") as document:
        page = document[cell["page"] - 1]
        box = pymupdf.Rect(cell["bbox"])
        spans = [span for block in page.get_text("dict", clip=box)["blocks"]
                 for line in block.get("lines", []) for span in line["spans"]]
        if len(spans) != 1 or spans[0]["text"] != demo["printed_before"]:
            raise ExtractionError("The expected August 2025 receipts text could not be isolated",
                                  code="altered_demo_unavailable")

        span = spans[0]
        size = span["size"]
        baseline = box.y0 + span["ascender"] * size
        changed = demo["printed_after"]
        # Helvetica Bold has matching digit advances for the printed Arial Bold amount.
        font = pymupdf.Font("hebo")
        x = box.x1 - font.text_length(changed, fontsize=size)
        page.add_redact_annot(box)
        page.apply_redactions(images=0, graphics=0)
        page.insert_text((x, baseline), changed, fontsize=size, fontname="hebo")
        return document.tobytes()
