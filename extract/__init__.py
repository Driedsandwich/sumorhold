"""Coordinate-based candidate grids for Monthly Treasury Statement layouts."""

from dataclasses import dataclass
from statistics import median
import re

import pymupdf


BBox = tuple[float, float, float, float]
COLUMNS = {1: 3, 4: 9}
TITLE = re.compile(r"^Table\s+(\d+)\.\s+", re.I)
UNIT_LINE = re.compile(r"^\[.*(?:\$|dollars).+\]$", re.I)
FOOTER = re.compile(r"^(?:Notes?:|\.\.\.\s+No Transactions|\(\*\*\)\s+Less than)", re.I)
AMOUNT_ANCHOR = re.compile(r"(?:\$?[-−(]?\d[\d,.]*\)?(?:\*+|[¹²³†‡])?|\(\*+\)|\.{3,}|[-–—])")


class ExtractionError(ValueError):
    """The document does not supply a usable table layout."""


@dataclass(frozen=True)
class Word:
    text: str
    bbox: BBox

    @property
    def center(self) -> float:
        return (self.bbox[0] + self.bbox[2]) / 2


def enclosing(words: tuple[Word, ...]) -> BBox:
    return (
        min(w.bbox[0] for w in words), min(w.bbox[1] for w in words),
        max(w.bbox[2] for w in words), max(w.bbox[3] for w in words),
    )


def text_of(words: tuple[Word, ...]) -> str:
    return " ".join(word.text for word in words)


@dataclass(frozen=True)
class Line:
    words: tuple[Word, ...]

    @property
    def text(self) -> str:
        return text_of(self.words)

    @property
    def bbox(self) -> BBox:
        return enclosing(self.words)


@dataclass(frozen=True)
class CandidateCell:
    raw: str
    bbox: BBox
    bbox_kind: str = "text"


@dataclass(frozen=True)
class CandidateRow:
    label: str
    label_bbox: BBox
    cells: tuple[CandidateCell, ...]


@dataclass(frozen=True)
class Grid:
    number: int
    title: str
    page: int
    bbox: BBox
    headers: tuple[Line, ...]
    notes: tuple[str, ...]
    right_edges: tuple[float, ...]
    rows: tuple[CandidateRow, ...]


def page_lines(page: pymupdf.Page) -> list[Line]:
    words = [Word(text, (x0, y0, x1, y1)) for x0, y0, x1, y1, text, *_ in page.get_text("words")]
    lines: list[list[Word]] = []
    for word in sorted(words, key=lambda w: (w.bbox[1], w.bbox[0])):
        if not lines or word.bbox[1] - lines[-1][0].bbox[1] > 1.4:
            lines.append([])
        lines[-1].append(word)
    return [Line(tuple(sorted(line, key=lambda w: w.bbox[0]))) for line in lines]


def right_edges(body: list[Line], left: float, width: float, count: int) -> tuple[float, ...]:
    ends = sorted(
        w.bbox[2] for line in body for w in line.words
        if w.bbox[0] > left + width * 0.28 and AMOUNT_ANCHOR.fullmatch(w.text)
    )
    clusters: list[list[float]] = []
    for end in ends:
        if not clusters or end - clusters[-1][0] > 2:
            clusters.append([])
        clusters[-1].append(end)
    recurring = sorted(clusters, key=len, reverse=True)[:count]
    if len(recurring) != count or min(map(len, recurring)) < 2:
        raise ExtractionError("Could not locate all amount columns from recurring right edges")
    return tuple(sorted(median(cluster) for cluster in recurring))


def make_row(line: Line, edges: tuple[float, ...], slot_left: float) -> CandidateRow | None:
    label = tuple(w for w in line.words if w.bbox[0] < slot_left)
    if not label:
        return None
    amounts: list[list[Word]] = [[] for _ in edges]
    for word in line.words[len(label):]:
        index = min(range(len(edges)), key=lambda j: abs(edges[j] - word.bbox[2]))
        amounts[index].append(word)
    _, y0, _, y1 = line.bbox
    row_cells = []
    for i, words in enumerate(amounts):
        if words:
            row_cells.append(CandidateCell(text_of(tuple(words)), enclosing(tuple(words))))
        else:
            start = slot_left if i == 0 else edges[i - 1] + 1
            row_cells.append(CandidateCell("", (start, y0, edges[i], y1), "inferred_slot"))
    return CandidateRow(text_of(label), enclosing(label), tuple(row_cells))


def build_grid(page: pymupdf.Page, lines: list[Line], start: int, end: int, number: int) -> Grid:
    title = lines[start]
    left, top, _, _ = title.bbox
    region = lines[start + 1:end]
    row_header = "Period" if number == 1 else "Classification"
    header_index = next((i for i, line in enumerate(region) if any(w.text == row_header for w in line.words)), None)
    if header_index is None:
        raise ExtractionError(f"Table {number} is missing its {row_header} header")
    first_row = next((i for i in range(header_index + 1, len(region)) if region[i].bbox[0] <= left + 12), None)
    if first_row is None:
        raise ExtractionError(f"Table {number} has no body rows")
    footer = next((i for i in range(first_row, len(region)) if FOOTER.match(region[i].text)), len(region))
    body = region[first_row:footer]
    edges = right_edges(body, left, page.rect.width, COLUMNS[number])
    slot_left = edges[0] - (edges[1] - edges[0])
    rows = tuple(row for line in body if (row := make_row(line, edges, slot_left)) is not None)
    if not rows:
        raise ExtractionError(f"Table {number} has no candidate rows")
    bottom = max(line.bbox[3] for line in body)
    notes = tuple(line.text for line in region[footer:] if not line.text.isdecimal())
    return Grid(
        number, title.text, page.number + 1, (0, top, page.rect.width, bottom + 1),
        tuple(region[:first_row]), notes, edges, rows,
    )


def extract_grids(pdf: bytes) -> list[Grid]:
    try:
        document = pymupdf.open(stream=pdf, filetype="pdf")
    except (RuntimeError, ValueError) as exc:
        raise ExtractionError("Could not open the PDF") from exc
    grids: dict[int, Grid] = {}
    with document:
        if document.needs_pass or not document.is_pdf:
            raise ExtractionError("An unencrypted PDF is required")
        if len(document) > 100:
            raise ExtractionError("The PDF exceeds the 100-page limit")
        for page in document:
            lines = page_lines(page)
            titles = [(i, int(match[1])) for i, line in enumerate(lines) if (match := TITLE.match(line.text))]
            for pos, (start, number) in enumerate(titles):
                if number not in COLUMNS:
                    continue
                if number in grids:
                    raise ExtractionError(f"Multiple body titles found for Table {number}")
                end = titles[pos + 1][0] if pos + 1 < len(titles) else len(lines)
                grids[number] = build_grid(page, lines, start, end, number)
    if missing := COLUMNS.keys() - grids.keys():
        raise ExtractionError(f"Missing supported table titles: {', '.join(map(str, sorted(missing)))}")
    return [grids[number] for number in sorted(grids)]
