"""Coordinate-based candidate grids for Monthly Treasury Statement layouts."""

from collections import defaultdict
from dataclasses import dataclass
from itertools import pairwise
from statistics import median
import re

import pymupdf

from rules import DEFAULT_RULES, FootnoteRules, LayoutRules


BBox = tuple[float, float, float, float]
COLUMNS = {1: 3, 4: 9}
LINE_TOLERANCE = 1.4
TITLE = re.compile(r"^Table\s+(\d{1,3})\.\s+", re.I)
UNIT_LINE = re.compile(r"^\[.*(?:\$|dollars).+\]$", re.I)
FOOTER = re.compile(r"^(?:Notes?:|\.\.\.\s+No Transactions|\(\*\*\)\s+Less than)", re.I)
NUMBERED_NOTE = re.compile(r"^([0-9]+)\s+[^\W\d_]")
AMOUNT_ANCHOR = re.compile(r"(?:\$?[-−(]?\d[\d,.]*\)?(?:\*+|[¹²³†‡])?|\(\*+\)|\.{3,}|[-–—])")


class ExtractionError(ValueError):
    """The document does not supply a usable table layout."""

    def __init__(self, reason: str, *, code: str = "unsupported_table_layout", missing_tables: tuple[int, ...] = ()):
        super().__init__(
            "This tool accepts Monthly Treasury Statement PDFs containing Table 1 and Table 4. "
            f"The uploaded PDF was rejected. {reason}."
        )
        self.code = code
        self.missing_tables = missing_tables

    def detail(self) -> dict:
        return {"code": self.code, "message": str(self), "missing_tables": list(self.missing_tables)}


@dataclass(frozen=True)
class Word:
    text: str
    bbox: BBox

    @property
    def center(self) -> float:
        return (self.bbox[0] + self.bbox[2]) / 2


@dataclass(frozen=True)
class TextSpan:
    text: str
    bbox: BBox
    size: float
    baseline: float


def enclosing(words: tuple[Word, ...] | tuple[TextSpan, ...]) -> BBox:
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
class RaisedFootnote:
    marker: TextSpan
    amount: TextSpan


@dataclass(frozen=True)
class CandidateCell:
    raw: str
    bbox: BBox
    bbox_kind: str = "text"
    raised_footnote: RaisedFootnote | None = None
    overlapping: bool = False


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
        if not lines or word.bbox[1] - lines[-1][0].bbox[1] > LINE_TOLERANCE:
            lines.append([])
        lines[-1].append(word)
    return [Line(tuple(sorted(line, key=lambda w: w.bbox[0]))) for line in lines]


def span_lines(page: pymupdf.Page, clip: BBox) -> list[tuple[TextSpan, ...]]:
    flags = pymupdf.TEXTFLAGS_DICT & ~pymupdf.TEXT_PRESERVE_IMAGES
    return [
        tuple(TextSpan(span["text"], span["bbox"], span["size"], span["origin"][1]) for span in line["spans"])
        for block in page.get_text("dict", clip=clip, flags=flags)["blocks"]
        for line in block.get("lines", ()) if line["dir"] == (1, 0) and line["spans"]
    ]


def raised_footnotes(
    lines: list[tuple[TextSpan, ...]], rules: FootnoteRules | None = DEFAULT_RULES.footnote,
) -> dict[str, list[RaisedFootnote]]:
    if rules is None:
        return {}
    candidates: dict[str, list[RaisedFootnote]] = defaultdict(list)
    for spans in lines:
        for marker, amount in pairwise(span for span in spans if span.text.strip()):
            gap = amount.bbox[0] - marker.bbox[2]
            rise = amount.baseline - marker.baseline
            if (re.fullmatch(r"[0-9]+", marker.text.strip()) and marker.size <= rules.max_size_ratio * amount.size
                    and rules.min_rise_ratio * amount.size <= rise <= rules.max_rise_ratio * amount.size
                    and abs(gap) <= rules.max_gap_pt):
                token = "".join((marker.text + amount.text).split())
                candidates[token].append(RaisedFootnote(marker, amount))
    return candidates


def match_footnote(raw: str, bbox: BBox, candidates: dict[str, list[RaisedFootnote]]) -> RaisedFootnote | None:
    matches = []
    for evidence in candidates.get("".join(raw.split()), ()):
        marker, amount = evidence.marker.bbox, evidence.amount.bbox
        span_box = (marker[0], min(marker[1], amount[1]), amount[2], max(marker[3], amount[3]))
        if all(abs(a - b) <= 1 for a, b in zip(bbox, span_box, strict=True)):
            matches.append(evidence)
    return matches[0] if len(matches) == 1 else None


def right_edges(body: list[Line], left: float, width: float, number: int) -> tuple[float, ...]:
    count = COLUMNS[number]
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
        raise ExtractionError(f"Could not locate all amount columns in Table {number} from recurring right edges")
    return tuple(sorted(median(cluster) for cluster in recurring))


def overlapping_digits(page: pymupdf.Page, clip: BBox) -> list[tuple[float, float]]:
    # get_text("words") can join two overprinted runs without a space.
    flags = pymupdf.TEXTFLAGS_RAWDICT & ~pymupdf.TEXT_PRESERVE_IMAGES
    points = []
    for block in page.get_text("rawdict", clip=clip, flags=flags)["blocks"]:
        for line in block.get("lines", ()):
            for span in line["spans"]:
                for a, b in pairwise(span["chars"]):
                    x, y, _, bottom = b["bbox"]
                    if a["c"].isdigit() and b["c"] in "0123456789.,(" and a["bbox"][2] - x > 1:
                        points.append((x, (y + bottom) / 2))
    return points


def make_row(
    line: Line, edges: tuple[float, ...], slot_left: float, footnotes: dict[str, list[RaisedFootnote]],
    overlaps: list[tuple[float, float]],
) -> CandidateRow | None:
    label = tuple(w for w in line.words if w.bbox[0] < slot_left)
    if not label:
        return None
    amounts: list[list[Word]] = [[] for _ in edges]
    for pos, word in enumerate(line.words[len(label):], start=len(label)):
        index = min(range(len(edges)), key=lambda j: abs(edges[j] - word.bbox[2]))
        # A detached sign can be closer to the preceding right edge even
        # though it lies wholly inside the following amount's column.
        if word.text in ("-", "−", "+") and index + 1 < len(edges) and pos + 1 < len(line.words):
            following = line.words[pos + 1]
            if (word.bbox[0] > edges[index] + 2 and abs(following.bbox[2] - edges[index + 1]) <= 2
                    and 0 <= following.bbox[0] - word.bbox[2] <= 3 and AMOUNT_ANCHOR.fullmatch(following.text)):
                index += 1
        amounts[index].append(word)
    _, y0, _, y1 = line.bbox
    row_cells = []
    for i, words in enumerate(amounts):
        if words:
            raw, bbox = text_of(tuple(words)), enclosing(tuple(words))
            overlap = any(bbox[0] <= x <= bbox[2] and bbox[1] <= y <= bbox[3] for x, y in overlaps)
            row_cells.append(CandidateCell(raw, bbox, raised_footnote=match_footnote(raw, bbox, footnotes),
                                           overlapping=overlap))
        else:
            start = slot_left if i == 0 else edges[i - 1] + 1
            row_cells.append(CandidateCell("", (start, y0, edges[i], y1), "inferred_slot"))
    return CandidateRow(text_of(label), enclosing(label), tuple(row_cells))


def numbered_footer_start(
    body: list[Line], pdf_lines: list[Word], edges: tuple[float, ...],
    left: float, footnotes: dict[str, list[RaisedFootnote]],
) -> int:
    def aligned(box: BBox) -> bool:
        return any(abs(box[2] - edge) <= 2 for edge in edges)

    markers = {note.marker.text.strip() for matches in footnotes.values() for note in matches if aligned(note.amount.bbox)}
    if not markers:
        return len(body)
    # A numbered note may start above the standard notes in a neighboring PDF text block.
    # Keep looking for it only below the last amount aligned to the grid.
    slot_left = 2 * edges[0] - edges[1]
    last_amount = max((i for i, line in enumerate(body) if any(
        word.bbox[0] >= slot_left and aligned(word.bbox) and AMOUNT_ANCHOR.fullmatch(word.text) for word in line.words
    )), default=-1)
    for i in range(last_amount + 1, len(body)):
        top = body[i].bbox[1]
        if any(line.bbox[0] <= left + 12 and abs(line.bbox[1] - top) <= LINE_TOLERANCE
               and (match := NUMBERED_NOTE.match(line.text)) and match[1] in markers for line in pdf_lines):
            return i
    return len(body)


def heading_anchor(lines: list[Line], words: tuple[str, ...]) -> tuple[int, Word] | None:
    return next(((i, word) for i, line in enumerate(lines) for word in line.words if word.text in words), None)


def table_titles(lines: list[Line]) -> list[tuple[int, int]]:
    return [(i, int(match[1])) for i, line in enumerate(lines) if (match := TITLE.match(line.text))]


def build_grid(
    page: pymupdf.Page, lines: list[Line], start: int, end: int, number: int, rules: LayoutRules = DEFAULT_RULES,
) -> Grid:
    title = lines[start]
    left, top, _, _ = title.bbox
    region = lines[start + 1:end]
    headings = rules.headings(number)
    anchor = heading_anchor(region, headings)
    if anchor is None:
        raise ExtractionError(f"Table {number} is missing its {' or '.join(headings)} header")
    header_index, _ = anchor
    first_row = next((i for i in range(header_index + 1, len(region)) if region[i].bbox[0] <= left + 12), None)
    if first_row is None:
        raise ExtractionError(f"Table {number} has no body rows")
    last_y = lines[end].bbox[1] if end < len(lines) else page.rect.y1
    spans = span_lines(page, (0, region[first_row].bbox[1] - LINE_TOLERANCE, page.rect.width, last_y))
    # Keep numbered-note boundaries independent of the cell recognition rule.
    footer_markers = raised_footnotes(spans)
    footnotes = footer_markers if rules.footnote == DEFAULT_RULES.footnote else raised_footnotes(spans, rules.footnote)
    pdf_lines = [Word("".join(span.text for span in line).strip(), enclosing(line)) for line in spans]
    # Use the PDF text lines as well as the rows, which merge text across the page.
    footer_top = min((line.bbox[1] for line in pdf_lines if FOOTER.match(line.text)), default=last_y + LINE_TOLERANCE)
    body_and_notes = region[first_row:]
    footer = next((i for i, line in enumerate(body_and_notes)
                   if line.bbox[1] >= footer_top - LINE_TOLERANCE or FOOTER.match(line.text)), len(body_and_notes))
    body = body_and_notes[:footer]
    edges = right_edges(body, left, page.rect.width, number)
    if footer < len(body_and_notes):
        numbered_start = numbered_footer_start(body, pdf_lines, edges, left, footer_markers)
        if numbered_start < footer:
            footer = numbered_start
            body = body_and_notes[:footer]
            edges = right_edges(body, left, page.rect.width, number)
    slot_left = 2 * edges[0] - edges[1]
    overlaps = overlapping_digits(page, (slot_left, body[0].bbox[1], page.rect.width, body[-1].bbox[3]))
    rows = tuple(row for line in body if (row := make_row(line, edges, slot_left, footnotes, overlaps)) is not None)
    if not rows:
        raise ExtractionError(f"Table {number} has no candidate rows")
    bottom = max(line.bbox[3] for line in body)
    notes = tuple(line.text for line in body_and_notes[footer:] if not line.text.isdecimal())
    return Grid(
        number, title.text, page.number + 1, (0, top, page.rect.width, bottom + 1),
        tuple(region[:first_row]), notes, edges, rows,
    )


def extract_grids(pdf: bytes, rules: LayoutRules = DEFAULT_RULES) -> list[Grid]:
    try:
        document = pymupdf.open(stream=pdf, filetype="pdf")
    except (RuntimeError, ValueError) as exc:
        raise ExtractionError("Could not open the file as a PDF", code="invalid_pdf") from exc
    grids: dict[int, Grid] = {}
    with document:
        if not document.is_pdf:
            raise ExtractionError("The file is not a PDF", code="invalid_pdf")
        if document.needs_pass:
            raise ExtractionError("The PDF requires a password", code="encrypted_pdf")
        if len(document) > 100:
            raise ExtractionError("The PDF exceeds the 100-page limit", code="pdf_too_many_pages")
        for page in document:
            # This private document is used only for extraction. Match the
            # unrotated coordinate system of get_text(), including page bounds.
            if page.rotation:
                page.set_rotation(0)
            lines = page_lines(page)
            titles = table_titles(lines)
            for pos, (start, number) in enumerate(titles):
                if number not in COLUMNS:
                    continue
                if number in grids:
                    raise ExtractionError(f"Multiple body titles found for Table {number}")
                end = titles[pos + 1][0] if pos + 1 < len(titles) else len(lines)
                grids[number] = build_grid(page, lines, start, end, number, rules)
    if missing := COLUMNS.keys() - grids.keys():
        missing_titles = " and ".join(f"Table {number}" for number in sorted(missing))
        raise ExtractionError(f"Could not find the required table titles for {missing_titles}",
                              code="missing_supported_tables", missing_tables=tuple(sorted(missing)))
    return [grids[number] for number in sorted(grids)]
