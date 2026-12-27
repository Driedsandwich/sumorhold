"""Render the PDF details used by the Warden page. Run from the repository root."""

from pathlib import Path

import pymupdf

from warden.scenarios import load_scenario


OUTPUT = Path(__file__).resolve().parent / "warden"
CROPS = {
    "footnote_drift": (10, {"number": (243, 78, 279, 91, 14), "context": (14, 30, 314.6, 108, 4)}),
    "heading_rename": (5, {"number": (122, 67.5, 154, 77, 12), "context": (26, 38, 586, 116, 3)}),
}


def main() -> None:
    for name, (page_number, crops) in CROPS.items():
        with pymupdf.open(stream=load_scenario(name).target.pdf, filetype="pdf") as document:
            page = document[page_number - 1]
            for crop, (x0, y0, x1, y1, zoom) in crops.items():
                picture = page.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom), clip=pymupdf.Rect(x0, y0, x1, y1),
                                          colorspace=pymupdf.csGRAY)
                picture.save(OUTPUT / f"{name}_{crop}.png")


if __name__ == "__main__":
    main()
