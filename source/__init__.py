"""Render PDF source images in the coordinate system used by extracted cells."""

from collections.abc import Iterable
from dataclasses import dataclass
from numbers import Real

import pymupdf

from extract import BBox, ExtractionError


MAX_IMAGE_PIXELS = 10_000_000  # A US Letter page at scale 3 is about 4.4 million.


class SourceError(ExtractionError):
    """A source image request could not be fulfilled."""

    def __init__(self, message: str, *, code: str):
        ValueError.__init__(self, message)
        self.code = code
        self.missing_tables = ()


@dataclass(frozen=True)
class PageImage:
    page: int
    width_pt: float
    height_pt: float
    png: bytes


def _open_pdf(pdf_bytes: bytes) -> pymupdf.Document:
    try:
        document = pymupdf.open(stream=pdf_bytes, filetype="pdf")
    except (RuntimeError, ValueError) as exc:
        raise ExtractionError("Could not open the file as a PDF", code="invalid_pdf") from exc
    if not document.is_pdf:
        document.close()
        raise ExtractionError("The file is not a PDF", code="invalid_pdf")
    if document.needs_pass:
        document.close()
        raise ExtractionError("The PDF requires a password", code="encrypted_pdf")
    return document


def _load_page(document: pymupdf.Document, page: int) -> pymupdf.Page:
    if type(page) is not int or not 1 <= page <= len(document):
        raise SourceError("The page number is outside the PDF.", code="page_not_found")
    return document[page - 1]


def _scale_matrix(scale: float) -> pymupdf.Matrix:
    if isinstance(scale, bool) or not isinstance(scale, Real) or not 1 <= scale <= 3:
        raise SourceError("Scale must be a number from 1.0 through 3.0.", code="invalid_scale")
    return pymupdf.Matrix(float(scale), float(scale))


def _highlight_rect(bbox: BBox | list[float], bounds: pymupdf.Rect) -> pymupdf.Rect:
    if (not isinstance(bbox, (list, tuple)) or len(bbox) != 4
            or any(isinstance(point, bool) or not isinstance(point, Real) for point in bbox)):
        raise SourceError("BBox must contain four numbers.", code="invalid_bbox")
    x0, y0, x1, y1 = bbox
    if not (bounds.x0 <= x0 < x1 <= bounds.x1 and bounds.y0 <= y0 < y1 <= bounds.y1):
        raise SourceError("BBox must have positive area and lie within the page.", code="invalid_bbox")
    return pymupdf.Rect(bbox)


def _page_image(
    page: pymupdf.Page, matrix: pymupdf.Matrix, highlight: BBox | list[float] | None = None,
    padding: float | None = None,
) -> PageImage:
    clip = None
    if highlight is not None:
        # Text boxes use unrotated crop-box coordinates. Draw there, then rasterize
        # in the original viewing orientation, where PyMuPDF also expects the clip.
        rotation = page.rotation
        if rotation:
            page.set_rotation(0)
        rect = _highlight_rect(highlight, page.rect)
        page.draw_rect(rect, color=(0.85, 0.38, 0), fill=(1, 0.72, 0.16), width=1.6, fill_opacity=0.28)
        if rotation:
            page.set_rotation(rotation)
        if padding is not None:
            rect = rect * page.rotation_matrix
            clip = page.rect & (rect + (-padding, -padding, padding, padding))
    area = clip or page.rect
    if area.width * matrix.a * area.height * matrix.d > MAX_IMAGE_PIXELS:
        raise SourceError("The page is too large to render as an image.", code="page_too_large")
    pixmap = page.get_pixmap(matrix=matrix, clip=clip)
    dpi = round(72 * matrix.a)
    pixmap.set_dpi(dpi, dpi)
    return PageImage(page.number + 1, page.rect.width, page.rect.height, pixmap.tobytes("png"))


def render_page_png(
    pdf_bytes: bytes, page: int, scale: float = 2.0, highlight: BBox | list[float] | None = None,
) -> bytes:
    """Render a one-based page, optionally highlighting an unrotated PDF bounding box."""
    matrix = _scale_matrix(scale)
    with _open_pdf(pdf_bytes) as document:
        return _page_image(_load_page(document, page), matrix, highlight).png


def render_cell_png(pdf_bytes: bytes, page: int, bbox: BBox | list[float]) -> bytes:
    """Render a highlighted cell at scale 2 with up to 36 points of surrounding page."""
    with _open_pdf(pdf_bytes) as document:
        return _page_image(_load_page(document, page), _scale_matrix(2), bbox, padding=36).png


def render_pages(pdf_bytes: bytes, pages: Iterable[int], scale: float) -> list[PageImage]:
    """Render whole pages and report their dimensions in the viewing orientation."""
    matrix = _scale_matrix(scale)
    with _open_pdf(pdf_bytes) as document:
        return [_page_image(_load_page(document, page), matrix) for page in pages]
