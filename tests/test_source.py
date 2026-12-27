from pathlib import Path

import pymupdf
import pytest

from agent import get_cell
from extract import ExtractionError
from pipeline import process_pdf
from source import render_cell_png, render_page_png


@pytest.fixture(scope="module")
def pdf():
    return (Path(__file__).resolve().parents[1] / "data" / "mts_202411.pdf").read_bytes()


def assert_highlighted(image, plain, center):
    red, green, blue = image.pixel(*center)
    assert red > green > blue
    assert image.pixel(*center) != plain.pixel(*center)
    assert image.pixel(20, 20) == plain.pixel(20, 20) == (255, 255, 255)


def test_highlighted_source_page(pdf):
    tables, _ = process_pdf(pdf)
    cell = get_cell(tables, 1, ["FY 2025", "November"], ["Receipts"])
    page, bbox = cell["page"], cell["bbox"]
    scale = 2
    png = render_page_png(pdf, page, scale, bbox)
    assert png.startswith(b"\x89PNG\r\n\x1a\n")
    image = pymupdf.Pixmap(png)
    with pymupdf.open(stream=pdf, filetype="pdf") as document:
        rect = document[page - 1].rect
        assert (image.width, image.height) == (rect.width * scale, rect.height * scale)
    assert (image.xres, image.yres) == (144, 144)
    plain = pymupdf.Pixmap(render_page_png(pdf, page, scale))
    x0, y0, x1, y1 = bbox
    assert_highlighted(image, plain, (int((x0 + x1) * scale / 2), int((y0 + y1) * scale / 2)))


def test_rotated_source_page_uses_unrotated_crop_coordinates():
    with pymupdf.open() as document:
        page = document.new_page(width=280, height=180)
        page.insert_text((61, 64), "123")
        page.set_cropbox(pymupdf.Rect(20, 10, 260, 170))
        page.set_rotation(90)
        bbox = page.get_text("words")[0][:4]
        rotated = pymupdf.Rect(bbox) * page.rotation_matrix
        clip = page.rect & (rotated + (-36, -36, 36, 36))
        pdf = document.tobytes()
    image = pymupdf.Pixmap(render_page_png(pdf, 1, highlight=bbox))
    plain = pymupdf.Pixmap(render_page_png(pdf, 1))
    assert (image.width, image.height) == (320, 480)
    center = (int(rotated.x0 + rotated.x1), int(rotated.y0 + rotated.y1))
    assert_highlighted(image, plain, center)
    crop = pymupdf.Pixmap(render_cell_png(pdf, 1, bbox))
    pixels = (clip * pymupdf.Matrix(2, 2)).irect
    assert (crop.width, crop.height) == (pixels.width, pixels.height)
    assert crop.pixel(center[0] - pixels.x0, center[1] - pixels.y0) == image.pixel(*center)


def test_oversized_page_is_refused_before_rendering(pdf):
    with pymupdf.open(stream=pdf, filetype="pdf") as document:
        document[4].set_mediabox(pymupdf.Rect(0, 0, 612, 14400))
        tall = document.tobytes()
    with pytest.raises(ExtractionError) as error:
        render_page_png(tall, 5, 1.5)
    assert error.value.code == "page_too_large"
    assert render_page_png(pdf, 5, 3).startswith(b"\x89PNG")


def test_long_table_number_is_not_a_title(pdf):
    with pymupdf.open(stream=pdf, filetype="pdf") as document:
        document[0].insert_text((30, 60), f"Table {'9' * 5000}. Summary", fontsize=0.1)
        assert len(process_pdf(document.tobytes())[0]) == 2


@pytest.mark.parametrize(("kwargs", "code"), [
    ({"page": 0}, "page_not_found"),
    ({"page": 999}, "page_not_found"),
    ({"highlight": "1,2,3,4"}, "invalid_bbox"),
    ({"highlight": (1, 2, 3)}, "invalid_bbox"),
    ({"highlight": (1, 2, 3, "4")}, "invalid_bbox"),
    ({"highlight": (1, 2, 3, float("nan"))}, "invalid_bbox"),
    ({"highlight": (-1, 2, 3, 4)}, "invalid_bbox"),
    ({"highlight": (1, 2, 613, 4)}, "invalid_bbox"),
    ({"highlight": (3, 2, 3, 4)}, "invalid_bbox"),
    ({"highlight": (1, 4, 3, 2)}, "invalid_bbox"),
    ({"scale": 0.99}, "invalid_scale"),
    ({"scale": 3.01}, "invalid_scale"),
    ({"scale": float("inf")}, "invalid_scale"),
    ({"scale": "2"}, "invalid_scale"),
])
def test_source_refusals(pdf, kwargs, code):
    with pytest.raises(ExtractionError) as error:
        render_page_png(pdf, **{"page": 5, **kwargs})
    assert error.value.code == code
    assert error.value.detail() == {"code": code, "message": str(error.value), "missing_tables": []}
