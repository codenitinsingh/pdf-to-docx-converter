"""Native editable DOCX builder with script-aware Hindi/English typography."""

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml.ns import qn
from docx.shared import Inches, Pt

from src.preprocessor import TableRegion

DEVANAGARI_RE = re.compile(r"([\u0900-\u097F\uA8E0-\uA8FF\u1CD0-\u1CFF]+)")
HINDI_FONT = "Noto Sans Devanagari"
ENGLISH_FONT = "Poppins"


@dataclass(frozen=True)
class TextBlock:
    """Positioned OCR or digital text block in page pixel coordinates."""

    x1: float
    y1: float
    x2: float
    y2: float
    text: str
    confidence: float = 1.0

    @property
    def height(self) -> float:
        return max(1.0, self.y2 - self.y1)

    @property
    def center_x(self) -> float:
        return (self.x1 + self.x2) / 2.0

    @property
    def center_y(self) -> float:
        return (self.y1 + self.y2) / 2.0


@dataclass(frozen=True)
class PageContent:
    """Extracted structured content for a single PDF page."""

    page_index: int
    width: float
    height: float
    blocks: list[TextBlock]
    tables: list[TableRegion]
    native_tables: list[list[list[str]]]


def is_devanagari_segment(segment: str) -> bool:
    """Return True if segment starts with Devanagari Unicode characters."""
    return bool(segment and DEVANAGARI_RE.fullmatch(segment))


def split_script_runs(text: str) -> list[tuple[str, bool]]:
    """Split text into contiguous (segment, is_hindi) runs."""
    parts = DEVANAGARI_RE.split(text)
    runs: list[tuple[str, bool]] = []
    for part in parts:
        if not part:
            continue
        runs.append((part, is_devanagari_segment(part)))
    return runs


def apply_run_font(
    run, is_hindi: bool, size_pt: Optional[float] = None, bold: bool = False
) -> None:
    """Apply Noto Sans Devanagari for Hindi and Poppins for English on a Word run."""
    font_name = HINDI_FONT if is_hindi else ENGLISH_FONT
    run.font.name = font_name
    run.bold = bold
    if size_pt is not None:
        run.font.size = Pt(size_pt)

    r_pr = run._element.get_or_add_rPr()
    r_fonts = r_pr.find(qn("w:rFonts"))
    if r_fonts is None:
        from docx.oxml import OxmlElement

        r_fonts = OxmlElement("w:rFonts")
        r_pr.insert(0, r_fonts)

    r_fonts.set(qn("w:ascii"), font_name)
    r_fonts.set(qn("w:hAnsi"), font_name)
    r_fonts.set(qn("w:cs"), font_name)
    r_fonts.set(qn("w:eastAsia"), font_name)


def add_styled_text(
    paragraph,
    text: str,
    size_pt: Optional[float] = None,
    bold: bool = False,
) -> None:
    """Append mixed Hindi/English runs with appropriate fonts to a paragraph."""
    for segment, is_hindi in split_script_runs(text):
        run = paragraph.add_run(segment)
        apply_run_font(run, is_hindi=is_hindi, size_pt=size_pt, bold=bold)


def _inside_bbox(block: TextBlock, bbox: tuple[int, int, int, int], margin: int = 8) -> bool:
    x1, y1, x2, y2 = bbox
    return (
        (x1 - margin) <= block.center_x <= (x2 + margin)
        and (y1 - margin) <= block.center_y <= (y2 + margin)
    )


def _group_blocks_into_lines(blocks: list[TextBlock]) -> list[list[TextBlock]]:
    """Sort and cluster OCR bounding boxes into horizontal visual lines."""
    if not blocks:
        return []
    heights = sorted(b.height for b in blocks)
    median_h = heights[len(heights) // 2]
    y_tol = max(8.0, median_h * 0.55)

    sorted_blocks = sorted(blocks, key=lambda b: (b.center_y, b.x1))
    lines: list[list[TextBlock]] = []
    for blk in sorted_blocks:
        placed = False
        for line in reversed(lines):
            ref_y = sum(item.center_y for item in line) / len(line)
            if abs(blk.center_y - ref_y) <= y_tol:
                line.append(blk)
                placed = True
                break
        if not placed:
            lines.append([blk])

    for line in lines:
        line.sort(key=lambda b: b.x1)
    lines.sort(key=lambda line: min(b.y1 for b in line))
    return lines


def _render_detected_table(
    doc: Document,
    table_region: TableRegion,
    cell_blocks: list[TextBlock],
) -> None:
    """Populate a Word table by mapping OCR blocks into detected row/column grid cells."""
    row_ys = table_region.row_ys
    col_xs = table_region.col_xs
    n_rows = len(row_ys) - 1
    n_cols = len(col_xs) - 1
    if n_rows <= 0 or n_cols <= 0:
        return

    grid_text: list[list[list[TextBlock]]] = [[[] for _ in range(n_cols)] for _ in range(n_rows)]
    for blk in cell_blocks:
        cx, cy = blk.center_x, blk.center_y
        r_idx = next(
            (i for i in range(n_rows) if row_ys[i] - 8 <= cy <= row_ys[i + 1] + 8),
            None,
        )
        c_idx = next(
            (j for j in range(n_cols) if col_xs[j] - 8 <= cx <= col_xs[j + 1] + 8),
            None,
        )
        if r_idx is not None and c_idx is not None:
            grid_text[r_idx][c_idx].append(blk)

    word_table = doc.add_table(rows=n_rows, cols=n_cols)
    word_table.style = "Table Grid"
    for r_idx in range(n_rows):
        for c_idx in range(n_cols):
            cell_lines = _group_blocks_into_lines(grid_text[r_idx][c_idx])
            cell_str = "\n".join(" ".join(b.text for b in line) for line in cell_lines).strip()
            p = word_table.cell(r_idx, c_idx).paragraphs[0]
            if cell_str:
                add_styled_text(p, cell_str, size_pt=10.5, bold=(r_idx == 0))


def _render_native_table(doc: Document, rows: list[list[str]]) -> None:
    """Render an extracted PyMuPDF native digital table into python-docx."""
    if not rows:
        return
    n_cols = max(len(r) for r in rows)
    if n_cols == 0:
        return
    word_table = doc.add_table(rows=len(rows), cols=n_cols)
    word_table.style = "Table Grid"
    for r_idx, row in enumerate(rows):
        for c_idx in range(n_cols):
            val = (row[c_idx] or "").strip() if c_idx < len(row) else ""
            p = word_table.cell(r_idx, c_idx).paragraphs[0]
            if val:
                add_styled_text(p, val, size_pt=10.5, bold=(r_idx == 0))


def _line_alignment(line: list[TextBlock], page_width: float) -> WD_ALIGN_PARAGRAPH:
    if page_width <= 0:
        return WD_ALIGN_PARAGRAPH.LEFT
    x1 = min(b.x1 for b in line)
    x2 = max(b.x2 for b in line)
    line_center = (x1 + x2) / 2.0
    if abs(line_center - page_width / 2.0) <= page_width * 0.08 and x1 > page_width * 0.15:
        return WD_ALIGN_PARAGRAPH.CENTER
    if x1 > page_width * 0.55 and x2 > page_width * 0.80:
        return WD_ALIGN_PARAGRAPH.RIGHT
    return WD_ALIGN_PARAGRAPH.LEFT


def _emit_paragraph_buffer(
    doc: Document,
    buffer_lines: list[list[TextBlock]],
    page_width: float,
    median_h: float,
) -> None:
    if not buffer_lines:
        return
    text = " ".join(" ".join(b.text for b in line) for line in buffer_lines).strip()
    if not text:
        return

    avg_h = sum(b.height for line in buffer_lines for b in line) / sum(
        len(line) for line in buffer_lines
    )
    align = _line_alignment(buffer_lines[0], page_width)
    is_short_heading = len(buffer_lines) == 1 and len(text) <= 90 and avg_h >= median_h * 1.32

    if is_short_heading:
        level = 1 if avg_h >= median_h * 1.65 else 2
        heading = doc.add_heading(level=level)
        heading.alignment = align
        add_styled_text(heading, text, size_pt=16.0 if level == 1 else 13.0, bold=True)
        return

    p = doc.add_paragraph()
    p.alignment = align
    p.paragraph_format.space_after = Pt(6)
    p.paragraph_format.line_spacing = 1.15
    add_styled_text(p, text, size_pt=11.0, bold=False)


def build_docx_from_pages(pages: list[PageContent], output_path: Path) -> Path:
    """Assemble a clean, 100% natively editable DOCX document from structured pages."""
    doc = Document()

    normal_style = doc.styles["Normal"]
    normal_style.font.name = ENGLISH_FONT
    normal_style.font.size = Pt(11)

    for section in doc.sections:
        section.top_margin = Inches(0.75)
        section.bottom_margin = Inches(0.75)
        section.left_margin = Inches(0.8)
        section.right_margin = Inches(0.8)

    for idx, page in enumerate(pages):
        if idx > 0:
            doc.add_page_break()

        if page.native_tables:
            for tbl in page.native_tables:
                _render_native_table(doc, tbl)

        table_blocks_map: dict[int, list[TextBlock]] = {i: [] for i in range(len(page.tables))}
        loose_blocks: list[TextBlock] = []
        for blk in page.blocks:
            assigned = False
            for t_idx, treg in enumerate(page.tables):
                if _inside_bbox(blk, treg.bbox):
                    table_blocks_map[t_idx].append(blk)
                    assigned = True
                    break
            if not assigned:
                loose_blocks.append(blk)

        lines = _group_blocks_into_lines(loose_blocks)
        all_heights = sorted(b.height for b in page.blocks) if page.blocks else [20.0]
        median_h = all_heights[len(all_heights) // 2]

        # Interleave paragraphs and bordered tables in top-to-bottom Y order
        events: list[tuple[float, str, object]] = []
        for line in lines:
            events.append((min(b.y1 for b in line), "line", line))
        for t_idx, treg in enumerate(page.tables):
            events.append((float(treg.bbox[1]), "table", (treg, table_blocks_map[t_idx])))
        events.sort(key=lambda item: item[0])

        para_buffer: list[list[TextBlock]] = []
        prev_y2: Optional[float] = None
        for _y, kind, payload in events:
            if kind == "table":
                _emit_paragraph_buffer(doc, para_buffer, page.width, median_h)
                para_buffer = []
                prev_y2 = None
                treg, t_blocks = payload  # type: ignore[misc]
                _render_detected_table(doc, treg, t_blocks)
                doc.add_paragraph().paragraph_format.space_after = Pt(4)
                continue

            line = payload  # type: ignore[assignment]
            line_y1 = min(b.y1 for b in line)
            line_y2 = max(b.y2 for b in line)
            line_h = max(median_h, line_y2 - line_y1)
            gap = (line_y1 - prev_y2) if prev_y2 is not None else 0.0

            align_changed = bool(
                para_buffer
                and _line_alignment(line, page.width) != _line_alignment(para_buffer[0], page.width)
            )
            starts_new_para = prev_y2 is not None and (
                gap > line_h * 1.15
                or line_h >= median_h * 1.32
                or align_changed
            )
            if starts_new_para:
                _emit_paragraph_buffer(doc, para_buffer, page.width, median_h)
                para_buffer = []

            para_buffer.append(line)
            prev_y2 = line_y2

        _emit_paragraph_buffer(doc, para_buffer, page.width, median_h)

    doc.save(str(output_path))
    return output_path
