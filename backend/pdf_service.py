import io
import re
import sqlite3
from datetime import datetime
from typing import Any, Dict, List, Optional
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_RIGHT
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Flowable, HRFlowable, Image, PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

try:
    import uharfbuzz as _hb
except ImportError:
    _hb = None

from .config import STATIC_DIR
from .scoring import get_college_leaderboard, get_student_leaderboard

NAVY_PRIMARY = colors.HexColor("#0f1c3f")
GOLD_ACCENT = colors.HexColor("#d4af37")
SLATE_LIGHT = colors.HexColor("#f8fafc")
SLATE_BORDER = colors.HexColor("#cbd5e1")
TEXT_DARK = colors.HexColor("#0f172a")
TEXT_MUTED = colors.HexColor("#475569")
WATERMARK_PATH = STATIC_DIR / "images" / "pdf_kalolsavam_watermark.png"


def _draw_pdf_background_watermark(canvas, doc) -> None:
    """Draws the low-opacity festival logo centered in the background of every PDF page."""
    if not WATERMARK_PATH.exists():
        return
    page_w, page_h = doc.pagesize
    wm_w = min(page_w, page_h) * 0.62
    wm_h = wm_w * (737.0 / 763.0)
    x = (page_w - wm_w) / 2.0
    y = (page_h - wm_h) / 2.0
    canvas.saveState()
    canvas.drawImage(
        str(WATERMARK_PATH),
        x,
        y,
        width=wm_w,
        height=wm_h,
        mask="auto",
        preserveAspectRatio=True,
    )
    canvas.restoreState()


def format_date_ddmmyyyy(value: Any, include_time: bool = False) -> str:
    """Format ISO YYYY-MM-DD / timestamp strings or Mon DD, YYYY strings as DD-MM-YYYY."""
    if value is None:
        return "-"
    s = str(value).strip()
    if not s:
        return "-"
    m = re.match(r"^(\d{4})-(\d{2})-(\d{2})(?:[T\s](\d{2}:\d{2})(?::\d{2})?)?", s)
    if m:
        date_part = f"{m.group(3)}-{m.group(2)}-{m.group(1)}"
        if include_time and m.group(4):
            return f"{date_part} {m.group(4)}"
        return date_part
    return s


def _get_festival_header_info(conn: sqlite3.Connection) -> Dict[str, str]:
    row = conn.execute(
        "SELECT festival_name, festival_subtitle FROM festival_settings WHERE id = 1;"
    ).fetchone()
    if row:
        return {
            "festival_name": row["festival_name"] or "MELIORA 2K27",
            "festival_subtitle": row["festival_subtitle"] or "CSM Inter-Eparchial Arts & Literary Fest",
        }
    return {
        "festival_name": "MELIORA 2K27",
        "festival_subtitle": "CSM Inter-Eparchial Arts & Literary Fest",
    }


FONTS_DIR = STATIC_DIR / "fonts"
_HB_FONT_CACHE: Dict[bool, Any] = {}


def _get_hb_font(is_bold: bool):
    """Loads and caches HarfBuzz Font + UPEM for Noto Sans Malayalam (Regular/Bold)."""
    if _hb is None:
        return None
    if is_bold in _HB_FONT_CACHE:
        return _HB_FONT_CACHE[is_bold]
    font_name = "NotoSansMalayalam-Bold.ttf" if is_bold else "NotoSansMalayalam-Regular.ttf"
    font_path = FONTS_DIR / font_name
    if not font_path.exists():
        font_path = FONTS_DIR / "NotoSansMalayalam-Regular.ttf"
    if not font_path.exists():
        _HB_FONT_CACHE[is_bold] = None
        return None
    blob = _hb.Blob.from_file_path(str(font_path))
    face = _hb.Face(blob)
    font = _hb.Font(face)
    _HB_FONT_CACHE[is_bold] = (font, float(face.upem or 1000))
    return _HB_FONT_CACHE[is_bold]


def _needs_complex_shaping(text: str) -> bool:
    """Returns True if text contains Malayalam or other non-Latin complex script codepoints."""
    return any(0x0D00 <= ord(ch) <= 0x0D7F for ch in text)


_SCRIPT_RUN_RE = re.compile(r"[\u0D00-\u0D7F]+|[^\u0D00-\u0D7F]+")


def _shape_line(hb_font, upem: float, text: str, font_size: float):
    """Shapes a single line split by script runs so mixed English + Malayalam text uses Mlym shaping."""
    scale = font_size / upem
    all_infos = []
    all_positions = []
    total_width = 0.0

    for run in _SCRIPT_RUN_RE.findall(text):
        buf = _hb.Buffer()
        buf.add_str(run)
        buf.direction = "ltr"
        if _needs_complex_shaping(run):
            buf.script = "Mlym"
            buf.language = "ml"
        else:
            buf.guess_segment_properties()
        _hb.shape(hb_font, buf)
        all_infos.extend(buf.glyph_infos)
        all_positions.extend(buf.glyph_positions)
        total_width += sum(pos.x_advance for pos in buf.glyph_positions) * scale

    return all_infos, all_positions, total_width, scale


_HB_DRAW_FUNCS = None


def _get_hb_draw_funcs():
    """Creates and caches HarfBuzz DrawFuncs that write glyph outlines into a ReportLab path."""
    global _HB_DRAW_FUNCS
    if _HB_DRAW_FUNCS is not None:
        return _HB_DRAW_FUNCS

    df = _hb.DrawFuncs()

    def _move_to(x, y, st):
        tx, ty = st["gx"] + x * st["sc"], st["gy"] + y * st["sc"]
        st["path"].moveTo(tx, ty)
        st["cx"], st["cy"] = tx, ty

    def _line_to(x, y, st):
        tx, ty = st["gx"] + x * st["sc"], st["gy"] + y * st["sc"]
        st["path"].lineTo(tx, ty)
        st["cx"], st["cy"] = tx, ty

    def _quad_to(cx, cy, x, y, st):
        qcx, qcy = st["gx"] + cx * st["sc"], st["gy"] + cy * st["sc"]
        tx, ty = st["gx"] + x * st["sc"], st["gy"] + y * st["sc"]
        px, py = st["cx"], st["cy"]
        c1x = px + (2.0 / 3.0) * (qcx - px)
        c1y = py + (2.0 / 3.0) * (qcy - py)
        c2x = tx + (2.0 / 3.0) * (qcx - tx)
        c2y = ty + (2.0 / 3.0) * (qcy - ty)
        st["path"].curveTo(c1x, c1y, c2x, c2y, tx, ty)
        st["cx"], st["cy"] = tx, ty

    def _cubic_to(c1x, c1y, c2x, c2y, x, y, st):
        tx, ty = st["gx"] + x * st["sc"], st["gy"] + y * st["sc"]
        st["path"].curveTo(
            st["gx"] + c1x * st["sc"], st["gy"] + c1y * st["sc"],
            st["gx"] + c2x * st["sc"], st["gy"] + c2y * st["sc"],
            tx, ty,
        )
        st["cx"], st["cy"] = tx, ty

    def _close_path(st):
        st["path"].close()

    df.set_move_to_func(_move_to)
    df.set_line_to_func(_line_to)
    df.set_quadratic_to_func(_quad_to)
    df.set_cubic_to_func(_cubic_to)
    df.set_close_path_func(_close_path)
    _HB_DRAW_FUNCS = df
    return _HB_DRAW_FUNCS


class ShapedTextFlowable(Flowable):
    """ReportLab Flowable that shapes and renders Malayalam + mixed text via HarfBuzz vector paths."""

    def __init__(self, text: str, style: ParagraphStyle):
        super().__init__()
        self.raw_text = text
        self.style = style
        is_bold = "bold" in (style.fontName or "").lower()
        loaded = _get_hb_font(is_bold)
        self.hb_font, self.upem = loaded if loaded else (None, 1000.0)
        self.avail_width = 0.0
        self.wrapped_lines: List[Any] = []
        self.width = 0.0
        self.height = style.leading

    def wrap(self, availWidth: float, availHeight: float):
        self.avail_width = max(availWidth, 20.0)
        if self.hb_font is None:
            self.width = self.avail_width
            self.height = self.style.leading
            return self.width, self.height

        font_size = self.style.fontSize
        lines_out = []
        max_w = 0.0

        for raw_line in self.raw_text.split("\n"):
            line = raw_line.strip()
            if not line:
                lines_out.append(([], [], 0.0, font_size / self.upem))
                continue

            words = line.split(" ")
            current = words[0]
            for w in words[1:]:
                candidate = f"{current} {w}"
                _, _, cand_w, _ = _shape_line(self.hb_font, self.upem, candidate, font_size)
                if cand_w <= self.avail_width:
                    current = candidate
                else:
                    infos, poss, lw, sc = _shape_line(self.hb_font, self.upem, current, font_size)
                    lines_out.append((infos, poss, lw, sc))
                    max_w = max(max_w, lw)
                    current = w

            infos, poss, lw, sc = _shape_line(self.hb_font, self.upem, current, font_size)
            lines_out.append((infos, poss, lw, sc))
            max_w = max(max_w, lw)

        self.wrapped_lines = lines_out
        space_after = getattr(self.style, "spaceAfter", 0) or 0
        self.width = self.avail_width
        self.height = max(1, len(lines_out)) * self.style.leading + space_after
        return self.width, self.height

    def draw(self):
        if self.hb_font is None or not self.wrapped_lines:
            return
        canv = self.canv
        canv.saveState()
        canv.setFillColor(self.style.textColor)

        font_size = self.style.fontSize
        leading = self.style.leading
        space_after = getattr(self.style, "spaceAfter", 0) or 0
        # Top baseline inside line box
        top_y = self.height - space_after

        for idx, (infos, poss, line_w, scale) in enumerate(self.wrapped_lines):
            if not infos:
                continue
            if self.style.alignment == TA_CENTER:
                pen_x = (self.avail_width - line_w) / 2.0
            elif self.style.alignment == TA_RIGHT:
                pen_x = self.avail_width - line_w
            else:
                pen_x = 0.0

            baseline_y = top_y - (idx + 1) * leading + (leading - font_size) * 0.35 + font_size * 0.15
            path = canv.beginPath()
            draw_funcs = _get_hb_draw_funcs()

            for info, pos in zip(infos, poss):
                gx = pen_x + pos.x_offset * scale
                gy = baseline_y + pos.y_offset * scale
                state = {"path": path, "gx": gx, "gy": gy, "sc": scale, "cx": gx, "cy": gy}
                self.hb_font.draw_glyph(info.codepoint, draw_funcs, state)

                pen_x += pos.x_advance * scale
                baseline_y += pos.y_advance * scale

            canv.drawPath(path, stroke=0, fill=1, fillMode=1)

        canv.restoreState()


def _cell_paragraph(text: Any, style: ParagraphStyle):
    raw_str = str(text if text is not None else "-")
    if _needs_complex_shaping(raw_str) and _get_hb_font("bold" in (style.fontName or "").lower()) is not None:
        return ShapedTextFlowable(raw_str, style)
    safe_text = escape(raw_str).replace("\n", "<br/>")
    return Paragraph(safe_text, style)


def parse_pdf_layout_params(query: Any) -> Dict[str, Any]:
    """Extracts shared PDF layout customization query parameters (Vertical/Portrait default)."""
    orient = str(query.get("orientation") or "portrait").strip().lower()
    landscape_mode = orient == "landscape"

    rows_per_page: Optional[int] = None
    per_raw = str(query.get("per_page") or "").strip()
    if per_raw:
        try:
            rows_per_page = max(1, min(100, int(per_raw)))
        except ValueError:
            rows_per_page = None

    row_height_mm: Optional[float] = None
    rh_raw = str(query.get("row_height") or "").strip()
    if rh_raw:
        try:
            row_height_mm = max(4.0, min(80.0, float(rh_raw)))
        except ValueError:
            row_height_mm = None

    col_widths: Optional[List[float]] = None
    cw_raw = str(query.get("col_widths") or "").strip()
    if cw_raw:
        parsed_w: List[float] = []
        for part in cw_raw.split(","):
            p = part.strip()
            if not p:
                continue
            try:
                val = float(p)
                parsed_w.append(max(4.0, val))
            except ValueError:
                pass
        if parsed_w:
            col_widths = parsed_w

    return {
        "landscape_mode": landscape_mode,
        "orientation": "landscape" if landscape_mode else "portrait",
        "rows_per_page": rows_per_page,
        "row_height_mm": row_height_mm,
        "col_widths": col_widths,
    }


def _scale_col_widths_mm(widths: Optional[List[float]], col_count: int, usable_width_mm: float) -> List[float]:
    if not widths or len(widths) != col_count:
        each = round(usable_width_mm / max(1, col_count), 1)
        return [each] * col_count
    total = sum(max(1.0, float(w)) for w in widths)
    if total <= 0:
        each = round(usable_width_mm / max(1, col_count), 1)
        return [each] * col_count
    return [round((max(1.0, float(w)) / total) * usable_width_mm, 1) for w in widths]


def _apply_section_pagination_and_layout(
    sections: List[Dict[str, Any]],
    usable_width_pt: float,
    rows_per_page: Optional[int] = None,
    row_height_mm: Optional[float] = None,
    col_widths_override: Optional[List[float]] = None,
) -> List[Dict[str, Any]]:
    """Splits sections cleanly when rows_per_page is provided and resolves col_widths & row_heights."""
    out: List[Dict[str, Any]] = []
    for sec in sections:
        headers = sec["headers"]
        rows = sec.get("rows") or []
        base_widths = sec.get("col_widths")
        if col_widths_override and len(col_widths_override) == len(headers):
            active_widths = list(col_widths_override)
        else:
            active_widths = list(base_widths) if base_widths else [1.0] * len(headers)

        scale = usable_width_pt / max(1e-6, sum(active_widths))
        scaled_widths_pt = [w * scale for w in active_widths]

        hdr_h = sec.get("header_row_height_mm", 8.0) * mm
        eff_row_h_mm = row_height_mm if row_height_mm is not None else sec.get("default_row_height_mm")

        if rows_per_page is not None and rows and not sec.get("_already_paginated"):
            per_sheet = max(1, min(100, int(rows_per_page)))
            total_sheets = (len(rows) + per_sheet - 1) // per_sheet
            base_meta = list(sec.get("meta_lines") or [])
            for s_idx in range(total_sheets):
                chunk = rows[s_idx * per_sheet : (s_idx + 1) * per_sheet]
                is_last = s_idx == total_sheets - 1
                new_sec = dict(sec)
                new_sec["rows"] = chunk
                new_sec["_scaled_widths_pt"] = scaled_widths_pt
                new_sec["meta_lines"] = [
                    *base_meta,
                    f"Sheet {s_idx + 1} of {total_sheets} | Rows/Sheet: {per_sheet} | Total Entries: {len(rows)}",
                ]
                new_sec["extra_flowables"] = sec.get("extra_flowables") if is_last else None
                new_sec["footer_lines"] = sec.get("footer_lines") if is_last else None
                if eff_row_h_mm is not None:
                    new_sec["row_heights"] = [hdr_h] + [eff_row_h_mm * mm] * len(chunk)
                out.append(new_sec)
        else:
            new_sec = dict(sec)
            new_sec["_scaled_widths_pt"] = scaled_widths_pt
            if eff_row_h_mm is not None and rows:
                new_sec["row_heights"] = [hdr_h] + [eff_row_h_mm * mm] * len(rows)
            out.append(new_sec)
    return out


def build_pdf_sections_document(
    conn: sqlite3.Connection,
    doc_title: str,
    sections: List[Dict[str, Any]],
    landscape_mode: bool = False,
    compact_header: bool = False,
    rows_per_page: Optional[int] = None,
    row_height_mm: Optional[float] = None,
    col_widths_override: Optional[List[float]] = None,
) -> bytes:
    """Renders a styled PDF report with one or more independent titled table sections (Vertical/Portrait by default)."""
    fest = _get_festival_header_info(conn)
    buffer = io.BytesIO()
    pagesize = landscape(A4) if landscape_mode else A4
    top_bot_margin = (7 * mm) if compact_header else (10 * mm)
    doc = SimpleDocTemplate(
        buffer,
        pagesize=pagesize,
        leftMargin=12 * mm,
        rightMargin=12 * mm,
        topMargin=top_bot_margin,
        bottomMargin=top_bot_margin,
        title=doc_title,
    )

    styles = getSampleStyleSheet()
    eparchial_style = ParagraphStyle(
        "MelioraPdfEparchial",
        parent=styles["Normal"],
        fontName="Helvetica-Bold",
        fontSize=8.5,
        leading=11,
        textColor=colors.HexColor("#b45309"),
        alignment=TA_CENTER,
        spaceAfter=2,
    )
    meliora_title_style = ParagraphStyle(
        "MelioraPdfMainTitle",
        parent=styles["Heading1"],
        fontName="Helvetica-Bold",
        fontSize=15,
        leading=19,
        textColor=NAVY_PRIMARY,
        alignment=TA_CENTER,
        spaceAfter=2,
    )
    report_title_style = ParagraphStyle(
        "MelioraPdfReportTitle",
        parent=styles["Heading2"],
        fontName="Helvetica-Bold",
        fontSize=11.5,
        leading=15,
        textColor=NAVY_PRIMARY,
        alignment=TA_CENTER,
        spaceAfter=2,
    )
    subtitle_style = ParagraphStyle(
        "MelioraPdfSubtitle",
        parent=styles["Normal"],
        fontName="Helvetica",
        fontSize=9,
        leading=12,
        textColor=TEXT_MUTED,
        alignment=TA_CENTER,
        spaceAfter=3,
    )
    meta_style = ParagraphStyle(
        "MelioraPdfMeta",
        parent=styles["Normal"],
        fontName="Helvetica",
        fontSize=8.2,
        leading=11,
        textColor=TEXT_DARK,
        alignment=TA_CENTER,
        spaceAfter=2,
    )

    elements: List[Any] = []
    logo_path = STATIC_DIR / "images" / "csm_logo_clean.png"
    kalolsavam_path = STATIC_DIR / "images" / "kalolsavam_acrylic_paint.png"
    usable_width = pagesize[0] - (24 * mm)
    generated_stamp = datetime.now().strftime("%d-%m-%Y, %I:%M %p")

    final_sections = _apply_section_pagination_and_layout(
        sections,
        usable_width_pt=usable_width,
        rows_per_page=rows_per_page,
        row_height_mm=row_height_mm,
        col_widths_override=col_widths_override,
    )

    for idx, sec in enumerate(final_sections):
        if idx > 0:
            elements.append(PageBreak())

        if logo_path.exists():
            logo_sz = (9 * mm) if compact_header else (12 * mm)
            logo_img = Image(str(logo_path), width=logo_sz, height=logo_sz)
            logo_img.hAlign = "CENTER"
            elements.append(logo_img)
            elements.append(Spacer(1, (0.8 * mm) if compact_header else (1.5 * mm)))

        elements.append(_cell_paragraph("CSM INTER-EPARCHIAL", eparchial_style))

        if kalolsavam_path.exists():
            kal_h = (13 * mm) if compact_header else ((18 * mm) if len(final_sections) > 1 else (20 * mm))
            kal_w = kal_h * (1171.0 / 681.0)
            kal_img = Image(str(kalolsavam_path), width=kal_w, height=kal_h)
            kal_img.hAlign = "CENTER"
            elements.append(kal_img)
            elements.append(Spacer(1, (1 * mm) if compact_header else (1.5 * mm)))

        elements.extend(
            [
                _cell_paragraph(fest["festival_name"], meliora_title_style),
                _cell_paragraph(fest["festival_subtitle"], subtitle_style),
                Spacer(1, (1 * mm) if compact_header else (1.5 * mm)),
                HRFlowable(width="45%", thickness=1.2, color=GOLD_ACCENT, hAlign="CENTER"),
                Spacer(1, (2 * mm) if compact_header else (3 * mm)),
                _cell_paragraph(sec["title"], report_title_style),
            ]
        )
        meta_lines = sec.get("meta_lines")
        if meta_lines:
            for line in meta_lines:
                elements.append(_cell_paragraph(line, meta_style))
        elements.append(Spacer(1, (2 * mm) if compact_header else (3 * mm)))

        headers = sec["headers"]
        rows = sec["rows"]
        dense_portrait = (not landscape_mode) and len(headers) >= 9
        header_cell_style = ParagraphStyle(
            f"MelioraHeaderCell_{idx}",
            parent=styles["Normal"],
            fontName="Helvetica-Bold",
            fontSize=6.8 if dense_portrait else 8.3,
            leading=8.5 if dense_portrait else 10.3,
            textColor=colors.white,
        )
        body_cell_style = ParagraphStyle(
            f"MelioraBodyCell_{idx}",
            parent=styles["Normal"],
            fontName="Helvetica",
            fontSize=6.9 if dense_portrait else 8.1,
            leading=8.6 if dense_portrait else 10.3,
            textColor=TEXT_DARK,
        )

        if not rows:
            elements.append(_cell_paragraph(sec.get("empty_message", "No records available to display."), body_cell_style))
        else:
            hdr_style_use = sec.get("header_style", header_cell_style)
            cell_style_use = sec.get("body_style", body_cell_style)
            table_data = [[_cell_paragraph(h, hdr_style_use) for h in headers]]
            for r in rows:
                table_data.append([_cell_paragraph(cell, cell_style_use) for cell in r])

            scaled_widths = sec["_scaled_widths_pt"]
            row_heights = sec.get("row_heights")
            pad_h = 2.5 if dense_portrait else 5
            pad_v = 2.5 if (compact_header or dense_portrait) else 4.5
            table = Table(table_data, colWidths=scaled_widths, rowHeights=row_heights, repeatRows=1)
            table_style_cmds = [
                ("BACKGROUND", (0, 0), (-1, 0), NAVY_PRIMARY),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("LINEBELOW", (0, 0), (-1, 0), 1.5, GOLD_ACCENT),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.Color(1, 1, 1, alpha=0.0), colors.Color(0.945, 0.961, 0.980, alpha=0.35)]),
                ("GRID", (0, 0), (-1, -1), 0.5, SLATE_BORDER),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("TOPPADDING", (0, 0), (-1, -1), pad_v),
                ("BOTTOMPADDING", (0, 0), (-1, -1), pad_v),
                ("LEFTPADDING", (0, 0), (-1, -1), pad_h),
                ("RIGHTPADDING", (0, 0), (-1, -1), pad_h),
            ]
            if headers and str(headers[-1]).strip().lower() in ("total points", "total pts"):
                table_style_cmds.extend([
                    ("BACKGROUND", (-1, 0), (-1, 0), colors.HexColor("#b45309")),
                    ("BACKGROUND", (-1, 1), (-1, -1), colors.Color(0.996, 0.953, 0.780, alpha=0.88)),
                    ("FONTNAME", (-1, 1), (-1, -1), "Helvetica-Bold"),
                ])
            table.setStyle(TableStyle(table_style_cmds))
            elements.append(table)

        extra_flowables = sec.get("extra_flowables")
        if extra_flowables:
            elements.extend(extra_flowables)

        elements.extend(
            [
                Spacer(1, (3 * mm) if compact_header else (4 * mm)),
                _cell_paragraph(f"Generated on {generated_stamp}", meta_style),
            ]
        )
        footer_lines = sec.get("footer_lines")
        if footer_lines:
            for line in footer_lines:
                elements.append(_cell_paragraph(line, meta_style))

    doc.build(
        elements,
        onFirstPage=_draw_pdf_background_watermark,
        onLaterPages=_draw_pdf_background_watermark,
    )
    return buffer.getvalue()


def build_pdf_table_document(
    conn: sqlite3.Connection,
    title: str,
    headers: List[str],
    rows: List[List[Any]],
    col_widths: Optional[List[float]] = None,
    landscape_mode: bool = False,
    meta_lines: Optional[List[str]] = None,
    footer_lines: Optional[List[str]] = None,
    rows_per_page: Optional[int] = None,
    row_height_mm: Optional[float] = None,
) -> bytes:
    """Renders a styled PDF report containing a festival header and paginated table (Vertical/Portrait by default)."""
    return build_pdf_sections_document(
        conn,
        doc_title=title,
        sections=[
            {
                "title": title,
                "headers": headers,
                "rows": rows,
                "col_widths": col_widths,
                "meta_lines": meta_lines,
                "footer_lines": footer_lines,
            }
        ],
        landscape_mode=landscape_mode,
        rows_per_page=rows_per_page,
        row_height_mm=row_height_mm,
    )


def _prepare_overall_results_sections(
    conn: sqlite3.Connection,
    event_id: Optional[int] = None,
    include_drafts: bool = False,
) -> tuple:
    cursor = conn.cursor()
    conditions = []
    params: List[Any] = []
    if not include_drafts:
        conditions.append("r.status = 'published'")

    ev = None
    if event_id is not None:
        ev = cursor.execute("SELECT * FROM events WHERE id = ?;", (event_id,)).fetchone()
        if not ev:
            raise ValueError(f"Event ID {event_id} not found.")
        conditions.append("r.event_id = ?")
        params.append(event_id)

    where_sql = f"WHERE {' AND '.join(conditions)}" if conditions else ""
    cursor.execute(
        f"""
        SELECT e.id as event_id, e.event_code, e.name as event_name, e.fest_category, e.item_type,
               e.event_date, e.event_time, e.venue,
               r.position, r.grade, r.points, r.status, r.registration_type,
               c.name as college_name, c.code as college_code,
               CASE WHEN r.registration_type = 'individual' THEN s.name ELSE gr.team_name END as participant_name,
               CASE WHEN r.registration_type = 'individual' THEN s.reg_no ELSE gr.registration_code END as participant_reg_no
        FROM results r
        JOIN events e ON r.event_id = e.id
        JOIN colleges c ON r.college_id = c.id
        LEFT JOIN students s ON r.student_id = s.id
        LEFT JOIN group_registrations gr ON r.registration_type = 'group' AND r.registration_id = gr.id
        {where_sql}
        ORDER BY e.fest_category DESC, e.name ASC,
                 CASE r.position WHEN 'First' THEN 1 WHEN 'Second' THEN 2 WHEN 'Third' THEN 3 ELSE 4 END ASC,
                 r.points DESC, participant_name ASC;
        """,
        params,
    )
    records = cursor.fetchall()

    if event_id is not None:
        headers = ["Prize", "Grade", "Participant / Team", "Reg / Team No", "College", "Points", "Status"]
        rows = [
            [
                r["position"] or "None",
                r["grade"] or "None",
                r["participant_name"] or "-",
                r["participant_reg_no"] or "-",
                f"{r['college_name']} ({r['college_code']})",
                f"{r['points']}",
                (r["status"] or "").upper(),
            ]
            for r in records
        ]
        doc_title = f"Event Results — {ev['name']} ({ev['event_code']})"
        return doc_title, [
            {
                "title": doc_title,
                "headers": headers,
                "rows": rows,
                "col_widths": [18, 14, 46, 26, 50, 14, 18],
                "meta_lines": [
                    f"Category: {ev['fest_category'].upper()} ({ev['item_type'].upper()}) | "
                    f"Schedule: {format_date_ddmmyyyy(ev['event_date'])} at {ev['event_time']} | Venue: {ev['venue']}"
                ],
            }
        ]

    if not records:
        return "Event Results", [
            {
                "title": "Published Event Results",
                "headers": ["Prize", "Grade", "Participant / Team", "Reg / Team No", "College", "Points"],
                "rows": [],
                "col_widths": [20, 14, 48, 26, 62, 16],
                "meta_lines": ["Each event is published on its own sheet once results are published."],
            }
        ]

    events_grouped: Dict[int, Dict[str, Any]] = {}
    for r in records:
        eid = r["event_id"]
        if eid not in events_grouped:
            events_grouped[eid] = {
                "title": f"Event Results — {r['event_name']} ({r['event_code']})",
                "headers": ["Prize", "Grade", "Participant / Team", "Reg / Team No", "College", "Points"],
                "rows": [],
                "col_widths": [20, 14, 48, 26, 62, 16],
                "meta_lines": [
                    f"Category: {r['fest_category'].upper()} ({r['item_type'].upper()}) | "
                    f"Schedule: {format_date_ddmmyyyy(r['event_date'])} at {r['event_time']} | Venue: {r['venue']}"
                ],
            }
        events_grouped[eid]["rows"].append(
            [
                r["position"] or "None",
                r["grade"] or "None",
                r["participant_name"] or "-",
                r["participant_reg_no"] or "-",
                f"{r['college_name']} ({r['college_code']})",
                f"{r['points']}",
            ]
        )
    return "Event Results — All Published Events", list(events_grouped.values())


def generate_overall_results_pdf(
    conn: sqlite3.Connection,
    event_id: Optional[int] = None,
    include_drafts: bool = False,
    landscape_mode: bool = False,
    rows_per_page: Optional[int] = None,
    row_height_mm: Optional[float] = None,
    col_widths: Optional[List[float]] = None,
) -> bytes:
    """Generates published results PDF with each event separated onto its own fresh page (Vertical by default)."""
    doc_title, sections = _prepare_overall_results_sections(conn, event_id=event_id, include_drafts=include_drafts)
    return build_pdf_sections_document(
        conn,
        doc_title=doc_title,
        sections=sections,
        landscape_mode=landscape_mode,
        rows_per_page=rows_per_page,
        row_height_mm=row_height_mm,
        col_widths_override=col_widths,
    )


def _prepare_leaderboard_sections(conn: sqlite3.Connection, lb_type: str = "college") -> tuple:
    lb_type = (lb_type or "college").lower()
    if lb_type == "college":
        standings = get_college_leaderboard(conn)
        headers = [
            "Rank",
            "College",
            "Code",
            "S-1st",
            "S-2nd",
            "S-3rd",
            "G-1st",
            "G-2nd",
            "G-3rd",
            "Gr A",
            "Gr B",
            "Gr C",
            "TOTAL POINTS",
        ]
        rows = [
            [
                f"#{c['rank']}",
                c["college_name"],
                c["college_code"],
                c.get("single_first", 0),
                c.get("single_second", 0),
                c.get("single_third", 0),
                c.get("group_first", 0),
                c.get("group_second", 0),
                c.get("group_third", 0),
                c.get("grade_a_count", 0),
                c.get("grade_b_count", 0),
                c.get("grade_c_count", 0),
                f"{c['total_points']}",
            ]
            for c in standings
        ]
        return "Overall College Leaderboard Standings", [
            {
                "title": "Overall College Leaderboard Standings",
                "headers": headers,
                "rows": rows,
                "col_widths": [11, 50, 14, 9, 9, 9, 9, 9, 9, 9, 9, 9, 16],
                "footer_lines": ["Legend: S = Single Items, G = Group Items, Gr = Grades"],
            }
        ]

    lb_configs = {
        "individual": (None, "Individual Student Results & Standings"),
        "male": ("Male", "Male Individual Leaderboard Standings"),
        "female": ("Female", "Female Individual Leaderboard Standings"),
    }
    gender_filter, title = lb_configs.get(lb_type, (None, "Individual Student Results & Standings"))
    standings = get_student_leaderboard(gender_filter=gender_filter, conn=conn)
    headers = ["Rank", "Student Name", "Reg No", "Gender", "College", "Prize 1", "Prize 2", "Prize 3", "Grade A", "Grade B", "Grade C", "TOTAL POINTS"]
    rows = [
        [
            f"#{s['rank']}",
            s["name"],
            s["reg_no"],
            s.get("gender", "-"),
            s["college_name"],
            s.get("first_prizes", 0),
            s.get("second_prizes", 0),
            s.get("third_prizes", 0),
            s.get("grade_a_count", 0),
            s.get("grade_b_count", 0),
            s.get("grade_c_count", 0),
            f"{s['total_points']}",
        ]
        for s in standings
    ]
    return title, [
        {
            "title": title,
            "headers": headers,
            "rows": rows,
            "col_widths": [11, 34, 15, 13, 42, 9, 9, 9, 9, 9, 9, 17],
            "footer_lines": ["Legend: Gr = Grades"],
        }
    ]


def generate_leaderboard_pdf(
    conn: sqlite3.Connection,
    lb_type: str = "college",
    landscape_mode: bool = False,
    rows_per_page: Optional[int] = None,
    row_height_mm: Optional[float] = None,
    col_widths: Optional[List[float]] = None,
) -> bytes:
    """Generates a PDF table of College, Male Individual, or Female Individual standings (Vertical by default)."""
    doc_title, sections = _prepare_leaderboard_sections(conn, lb_type=lb_type)
    return build_pdf_sections_document(
        conn,
        doc_title=doc_title,
        sections=sections,
        landscape_mode=landscape_mode,
        rows_per_page=rows_per_page,
        row_height_mm=row_height_mm,
        col_widths_override=col_widths,
    )


def generate_student_results_pdf(
    conn: sqlite3.Connection,
    student: Dict[str, Any],
    landscape_mode: bool = False,
    rows_per_page: Optional[int] = None,
    row_height_mm: Optional[float] = None,
    col_widths: Optional[List[float]] = None,
) -> bytes:
    """Generates a personal published results PDF for an authenticated student (Vertical by default)."""
    cursor = conn.cursor()
    student_id = student["id"]

    cursor.execute(
        """
        SELECT r.grade, r.position, r.points, r.published_at,
               e.name as event_name, e.event_code, e.fest_category, e.item_type, '' as team_name, '' as registration_code
        FROM results r
        JOIN events e ON r.event_id = e.id
        WHERE r.student_id = ? AND r.registration_type = 'individual' AND r.status = 'published'
        UNION ALL
        SELECT r.grade, r.position, r.points, r.published_at,
               e.name as event_name, e.event_code, e.fest_category, e.item_type, gr.team_name, gr.registration_code
        FROM results r
        JOIN group_registrations gr ON r.registration_id = gr.id
        JOIN group_members gm ON gm.group_registration_id = gr.id
        JOIN events e ON r.event_id = e.id
        WHERE gm.student_id = ? AND r.registration_type = 'group' AND r.status = 'published'
        ORDER BY published_at DESC;
        """,
        (student_id, student_id),
    )
    records = cursor.fetchall()
    total_points = sum((r["points"] or 0) for r in records)

    headers = ["Code", "Event Name", "Category", "Type / Team", "Grade", "Prize Position", "Points", "Published On"]
    rows = [
        [
            r["event_code"],
            r["event_name"],
            r["fest_category"].upper(),
            f"Team {r['registration_code']}: {r['team_name']}" if r["team_name"] else r["item_type"].upper(),
            r["grade"] or "None",
            r["position"] or "None",
            f"{r['points']}",
            format_date_ddmmyyyy(r["published_at"]) if r["published_at"] else "-",
        ]
        for r in records
    ]
    default_widths = col_widths if (col_widths and len(col_widths) == len(headers)) else [15, 38, 18, 28, 14, 22, 14, 26]
    meta_lines = [
        f"Student: {student['name']} ({student['reg_no']}) | College: {student['college_name']} ({student['college_code']})",
        f"Total Published Points: {total_points}",
    ]
    return build_pdf_table_document(
        conn,
        title=f"My Competition Results — {student['reg_no']}",
        headers=headers,
        rows=rows,
        col_widths=default_widths,
        landscape_mode=landscape_mode,
        meta_lines=meta_lines,
        rows_per_page=rows_per_page,
        row_height_mm=row_height_mm,
    )


def _prepare_event_participants_sections(
    conn: sqlite3.Connection,
    event_id: int,
    college_id: Optional[int] = None,
) -> tuple:
    cursor = conn.cursor()
    ev = cursor.execute("SELECT * FROM events WHERE id = ?;", (event_id,)).fetchone()
    if not ev:
        raise ValueError(f"Event ID {event_id} not found.")

    is_individual = ev["item_type"] == "individual"
    meta_lines = [
        f"Category: {ev['fest_category'].upper()} ({ev['item_type'].upper()}) | "
        f"Schedule: {format_date_ddmmyyyy(ev['event_date'])} at {ev['event_time']} | Venue: {ev['venue']}"
    ]
    if college_id is not None:
        col_row = cursor.execute("SELECT name, code FROM colleges WHERE id = ?;", (college_id,)).fetchone()
        if col_row:
            meta_lines.append(f"College Filter: {col_row['name']} ({col_row['code']})")

    if is_individual:
        query = """
            SELECT c.name as college_name, c.code as college_code,
                   s.reg_no, s.name as student_name, s.gender, s.phone,
                   ir.registration_code, p.payment_status, ar.admission_time
            FROM individual_registrations ir
            JOIN students s ON ir.student_id = s.id
            JOIN colleges c ON ir.college_id = c.id
            LEFT JOIN payment_records p ON ir.payment_record_id = p.id
            LEFT JOIN admission_records ar ON ar.registration_type = 'individual' AND ar.registration_id = ir.id
            WHERE ir.event_id = ? AND ir.status = 'confirmed'
        """
        params: List[Any] = [event_id]
        if college_id is not None:
            query += " AND ir.college_id = ?"
            params.append(college_id)
        query += " ORDER BY c.name ASC, s.name ASC;"
        cursor.execute(query, params)
        rows_db = cursor.fetchall()
        headers = ["College", "Slot", "Student Name", "Reg No", "Gender", "Phone", "Reg Code", "Payment", "Admission"]
        slot_counts: Dict[str, int] = {}
        rows = []
        for r in rows_db:
            ckey = r["college_code"]
            slot_counts[ckey] = slot_counts.get(ckey, 0) + 1
            rows.append(
                [
                    f"{r['college_name']} ({r['college_code']})",
                    f"{slot_counts[ckey]} / 3",
                    r["student_name"],
                    r["reg_no"],
                    r["gender"],
                    r["phone"],
                    r["registration_code"],
                    (r["payment_status"] or "confirmed").upper(),
                    f"Admitted ({format_date_ddmmyyyy(r['admission_time'], include_time=True)})" if r["admission_time"] else "Pending",
                ]
            )
        col_widths = [34, 12, 28, 16, 13, 22, 20, 17, 24]
    else:
        grp_query = """
            SELECT c.name as college_name, c.code as college_code,
                   gr.id as group_id, gr.team_name, gr.registration_code,
                   s_lead.name as leader_name, s_lead.reg_no as leader_reg_no,
                   p.payment_status, ar.admission_time
            FROM group_registrations gr
            JOIN colleges c ON gr.college_id = c.id
            JOIN students s_lead ON gr.leader_student_id = s_lead.id
            LEFT JOIN payment_records p ON gr.payment_record_id = p.id
            LEFT JOIN admission_records ar ON ar.registration_type = 'group' AND ar.registration_id = gr.id
            WHERE gr.event_id = ? AND gr.status = 'confirmed'
        """
        grp_params: List[Any] = [event_id]
        if college_id is not None:
            grp_query += " AND gr.college_id = ?"
            grp_params.append(college_id)
        grp_query += " ORDER BY gr.registration_code ASC, c.name ASC, gr.team_name ASC;"
        cursor.execute(grp_query, grp_params)
        teams = cursor.fetchall()
        headers = ["College", "Team No", "Team Name", "Leader", "Team Members (Reg No)", "Payment", "Admission"]
        rows = []
        for t in teams:
            members = cursor.execute(
                """
                SELECT s.name, s.reg_no, gm.role
                FROM group_members gm
                JOIN students s ON gm.student_id = s.id
                WHERE gm.group_registration_id = ?
                ORDER BY gm.role DESC, s.reg_no ASC;
                """,
                (t["group_id"],),
            ).fetchall()
            mem_str = ", ".join(f"{m['name']} ({m['reg_no']})" for m in members)
            rows.append(
                [
                    f"{t['college_name']} ({t['college_code']})",
                    t["registration_code"],
                    t["team_name"],
                    f"{t['leader_name']} ({t['leader_reg_no']})",
                    mem_str or "-",
                    (t["payment_status"] or "confirmed").upper(),
                    f"Admitted ({format_date_ddmmyyyy(t['admission_time'], include_time=True)})" if t["admission_time"] else "Pending",
                ]
            )
        col_widths = [32, 16, 22, 26, 52, 16, 22]

    title = f"Registered Students — {ev['name']} ({ev['event_code']})"
    return title, [
        {
            "title": title,
            "headers": headers,
            "rows": rows,
            "col_widths": col_widths,
            "meta_lines": meta_lines,
        }
    ]


def generate_event_participants_pdf(
    conn: sqlite3.Connection,
    event_id: int,
    college_id: Optional[int] = None,
    rows_per_sheet: Optional[int] = None,
    landscape_mode: bool = False,
    row_height_mm: Optional[float] = None,
    col_widths: Optional[List[float]] = None,
) -> bytes:
    """Generates a registered participants PDF for a specific event (Vertical by default, customizable layout)."""
    title, sections = _prepare_event_participants_sections(conn, event_id=event_id, college_id=college_id)
    return build_pdf_sections_document(
        conn,
        doc_title=title,
        sections=sections,
        landscape_mode=landscape_mode,
        compact_header=bool(rows_per_sheet is not None),
        rows_per_page=rows_per_sheet,
        row_height_mm=row_height_mm,
        col_widths_override=col_widths,
    )


def _build_8_per_sheet_pdf(
    conn: sqlite3.Connection,
    doc_title: str,
    sheet_heading: str,
    code_col_header: str,
    col3_header: str,
    col4_header: str,
    college_sections: List[Dict[str, Any]],
    per_page: int = 8,
    landscape_mode: bool = False,
    row_height_mm: Optional[float] = None,
    col_widths: Optional[List[float]] = None,
) -> bytes:
    """
    Renders printable A4 sheets (Vertical/Portrait by default) with customizable entries per page,
    row height, and per-column widths. Each college section starts on a fresh page.
    """
    per_page = max(1, min(50, int(per_page or 8)))
    if row_height_mm is not None:
        row_h_mm = max(5.0, min(80.0, float(row_height_mm)))
    else:
        avail_h_mm = 135.0 if landscape_mode else 218.0
        row_h_mm = min(34.0, avail_h_mm / float(per_page)) if per_page <= 8 else max(10.0, avail_h_mm / float(per_page))

    code_font_sz = max(9.5, min(23.0, row_h_mm * 0.78))
    code_leading = code_font_sz + 3.0
    col3_fs = 7.4 if per_page >= 12 or row_h_mm < 15.0 else 9.0
    col4_fs = 7.0 if per_page >= 12 or row_h_mm < 15.0 else 8.3
    cell_pad_v = 1.5 if per_page >= 12 or row_h_mm < 15.0 else 3

    fest = _get_festival_header_info(conn)
    buffer = io.BytesIO()
    pagesize = landscape(A4) if landscape_mode else A4
    doc = SimpleDocTemplate(
        buffer,
        pagesize=pagesize,
        leftMargin=10 * mm,
        rightMargin=10 * mm,
        topMargin=9 * mm,
        bottomMargin=9 * mm,
        title=doc_title,
    )

    styles = getSampleStyleSheet()
    banner_title_style = ParagraphStyle(
        "MelioraSheetBannerTitle",
        parent=styles["Heading2"],
        fontName="Helvetica-Bold",
        fontSize=12.5,
        leading=15,
        textColor=NAVY_PRIMARY,
    )
    banner_college_style = ParagraphStyle(
        "MelioraSheetCollege",
        parent=styles["Normal"],
        fontName="Helvetica-Bold",
        fontSize=10,
        leading=13,
        textColor=colors.HexColor("#b45309"),
    )
    banner_meta_style = ParagraphStyle(
        "MelioraSheetMeta",
        parent=styles["Normal"],
        fontName="Helvetica",
        fontSize=8,
        leading=10,
        textColor=TEXT_MUTED,
        alignment=TA_RIGHT,
    )
    header_cell_style = ParagraphStyle(
        "MelioraSheetHeaderCell",
        parent=styles["Normal"],
        fontName="Helvetica-Bold",
        fontSize=8.5,
        leading=10.5,
        textColor=colors.white,
    )
    sl_cell_style = ParagraphStyle(
        "MelioraSheetSlCell",
        parent=styles["Normal"],
        fontName="Helvetica-Bold",
        fontSize=9.5 if per_page <= 10 else 8.0,
        leading=11.5,
        textColor=TEXT_MUTED,
        alignment=TA_CENTER,
    )
    big_code_style = ParagraphStyle(
        "MelioraSheetBigCode",
        parent=styles["Normal"],
        fontName="Helvetica-Bold",
        fontSize=code_font_sz,
        leading=code_leading,
        textColor=NAVY_PRIMARY,
        alignment=TA_CENTER,
    )
    col3_style = ParagraphStyle(
        "MelioraSheetCol3",
        parent=styles["Normal"],
        fontName="Helvetica-Bold",
        fontSize=col3_fs,
        leading=col3_fs + 1.8,
        textColor=TEXT_DARK,
    )
    col4_style = ParagraphStyle(
        "MelioraSheetCol4",
        parent=styles["Normal"],
        fontName="Helvetica",
        fontSize=col4_fs,
        leading=col4_fs + 1.6,
        textColor=TEXT_DARK,
    )
    footer_style = ParagraphStyle(
        "MelioraSheetFooter",
        parent=styles["Normal"],
        fontName="Helvetica",
        fontSize=7.8,
        leading=10,
        textColor=TEXT_MUTED,
        alignment=TA_CENTER,
    )

    logo_path = STATIC_DIR / "images" / "csm_logo_clean.png"
    elements: List[Any] = []
    usable_width = pagesize[0] - (20 * mm)
    usable_width_mm = usable_width / mm
    default_col_widths_mm = [10.0, 40.0, 52.0, usable_width_mm - 102.0]
    chosen_mm = _scale_col_widths_mm(col_widths or default_col_widths_mm, 4, usable_width_mm)
    resolved_col_widths = [w * mm for w in chosen_mm]
    generated_stamp = datetime.now().strftime("%d-%m-%Y, %I:%M %p")

    non_empty_sections = [s for s in college_sections if s.get("entries")]
    if not non_empty_sections:
        elements.append(_cell_paragraph(f"{fest['festival_name']} — {sheet_heading}", banner_title_style))
        elements.append(Spacer(1, 3 * mm))
        elements.append(_cell_paragraph("No registered records found for the selected filter.", col4_style))
        doc.build(elements, onFirstPage=_draw_pdf_background_watermark, onLaterPages=_draw_pdf_background_watermark)
        return buffer.getvalue()

    first_page = True
    for section in non_empty_sections:
        entries = section["entries"]
        total_entries = len(entries)
        total_sheets = (total_entries + per_page - 1) // per_page

        for sheet_idx in range(total_sheets):
            if not first_page:
                elements.append(PageBreak())
            first_page = False

            chunk = entries[sheet_idx * per_page : (sheet_idx + 1) * per_page]

            left_title = _cell_paragraph(f"{fest['festival_name']} — {sheet_heading}", banner_title_style)
            college_line = _cell_paragraph(section["college_title"], banner_college_style)
            sheet_info = _cell_paragraph(
                f"Sheet {sheet_idx + 1} of {total_sheets}\nTotal: {total_entries}",
                banner_meta_style,
            )

            if logo_path.exists():
                logo_cell = Image(str(logo_path), width=11 * mm, height=11 * mm)
                hdr_tbl = Table(
                    [[logo_cell, [left_title, college_line], sheet_info]],
                    colWidths=[14 * mm, usable_width - 46 * mm, 32 * mm],
                )
            else:
                hdr_tbl = Table(
                    [[[left_title, college_line], sheet_info]],
                    colWidths=[usable_width - 32 * mm, 32 * mm],
                )
            hdr_tbl.setStyle(
                TableStyle(
                    [
                        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                        ("LEFTPADDING", (0, 0), (-1, -1), 0),
                        ("RIGHTPADDING", (0, 0), (-1, -1), 0),
                        ("TOPPADDING", (0, 0), (-1, -1), 0),
                        ("BOTTOMPADDING", (0, 0), (-1, -1), 1),
                    ]
                )
            )
            elements.append(hdr_tbl)
            elements.append(HRFlowable(width="100%", thickness=1.2, color=GOLD_ACCENT, hAlign="CENTER"))
            elements.append(Spacer(1, 2.5 * mm))

            table_rows = [[
                _cell_paragraph("#", header_cell_style),
                _cell_paragraph(code_col_header, header_cell_style),
                _cell_paragraph(col3_header, header_cell_style),
                _cell_paragraph(col4_header, header_cell_style),
            ]]

            start_num = sheet_idx * per_page
            for idx, entry in enumerate(chunk):
                table_rows.append(
                    [
                        _cell_paragraph(str(start_num + idx + 1), sl_cell_style),
                        _cell_paragraph(entry["big_code"], big_code_style),
                        _cell_paragraph(entry["col3"], col3_style),
                        _cell_paragraph(entry["col4"], col4_style),
                    ]
                )

            row_heights = [8.5 * mm] + [row_h_mm * mm] * len(chunk)
            sheet_tbl = Table(table_rows, colWidths=resolved_col_widths, rowHeights=row_heights, repeatRows=1)
            sheet_tbl.setStyle(
                TableStyle(
                    [
                        ("BACKGROUND", (0, 0), (-1, 0), NAVY_PRIMARY),
                        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                        ("LINEBELOW", (0, 0), (-1, 0), 1.5, GOLD_ACCENT),
                        ("BACKGROUND", (1, 1), (1, -1), colors.Color(0.996, 0.976, 0.90, alpha=0.82)),
                        ("ROWBACKGROUNDS", (2, 1), (-1, -1), [colors.Color(1, 1, 1, alpha=0.15), colors.Color(0.945, 0.961, 0.980, alpha=0.45)]),
                        ("GRID", (0, 0), (-1, -1), 0.7, SLATE_BORDER),
                        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                        ("TOPPADDING", (0, 0), (-1, -1), cell_pad_v),
                        ("BOTTOMPADDING", (0, 0), (-1, -1), cell_pad_v),
                        ("LEFTPADDING", (0, 0), (-1, -1), 5),
                        ("RIGHTPADDING", (0, 0), (-1, -1), 5),
                    ]
                )
            )
            elements.append(sheet_tbl)
            elements.append(Spacer(1, 2.5 * mm))
            elements.append(
                _cell_paragraph(
                    f"Generated on {generated_stamp} • {section['college_title']} • Sheet {sheet_idx + 1}/{total_sheets} (Max {per_page} per sheet)",
                    footer_style,
                )
            )

    doc.build(
        elements,
        onFirstPage=_draw_pdf_background_watermark,
        onLaterPages=_draw_pdf_background_watermark,
    )
    return buffer.getvalue()


def _prepare_college_student_sections(
    conn: sqlite3.Connection,
    college_id: Optional[int] = None,
    search: str = "",
) -> List[Dict[str, Any]]:
    cursor = conn.cursor()
    if college_id is not None:
        colleges = cursor.execute(
            "SELECT id, name, code, city FROM colleges WHERE id = ?;",
            (college_id,),
        ).fetchall()
        if not colleges:
            raise ValueError("College not found.")
    else:
        colleges = cursor.execute(
            "SELECT id, name, code, city FROM colleges ORDER BY name ASC;"
        ).fetchall()

    college_sections: List[Dict[str, Any]] = []
    search_pat = f"%{search.strip().upper()}%" if search and search.strip() else ""

    for col in colleges:
        s_query = """
            SELECT s.id, s.reg_no, s.name, s.gender, s.phone
            FROM students s
            WHERE s.college_id = ? AND s.status = 'active'
        """
        params: List[Any] = [col["id"]]
        if search_pat:
            s_query += " AND (UPPER(s.reg_no) LIKE ? OR UPPER(s.name) LIKE ? OR UPPER(s.email) LIKE ? OR s.phone LIKE ?)"
            params.extend([search_pat, search_pat, search_pat, f"%{search.strip()}%"])
        s_query += " ORDER BY s.reg_no ASC;"
        students = cursor.execute(s_query, params).fetchall()
        if not students:
            continue

        entries: List[Dict[str, str]] = []
        for st in students:
            ind_events = cursor.execute(
                """
                SELECT e.name, e.event_code
                FROM individual_registrations ir
                JOIN events e ON ir.event_id = e.id
                WHERE ir.student_id = ? AND ir.status = 'confirmed'
                ORDER BY e.fest_category DESC, e.event_code ASC;
                """,
                (st["id"],),
            ).fetchall()

            grp_events = cursor.execute(
                """
                SELECT e.name, e.event_code, gr.registration_code
                FROM group_members gm
                JOIN group_registrations gr ON gm.group_registration_id = gr.id
                JOIN events e ON gr.event_id = e.id
                WHERE gm.student_id = ? AND gr.status = 'confirmed'
                ORDER BY gr.registration_code ASC;
                """,
                (st["id"],),
            ).fetchall()

            ev_lines = [f"{i + 1}. {e['name']} ({e['event_code']})" for i, e in enumerate(ind_events)]
            for ge in grp_events:
                ev_lines.append(f"• [Team {ge['registration_code']}] {ge['name']} ({ge['event_code']})")

            entries.append(
                {
                    "big_code": st["reg_no"],
                    "col3": f"{st['name']}\n{st['gender']} • {st['phone'] or '-'}",
                    "col4": "\n".join(ev_lines) if ev_lines else "No events registered",
                }
            )

        college_sections.append(
            {
                "college_title": f"{col['name']} ({col['code']}) — {col['city']}",
                "entries": entries,
            }
        )
    return college_sections


def generate_college_student_sheets_pdf(
    conn: sqlite3.Connection,
    college_id: Optional[int] = None,
    search: str = "",
    per_page: int = 8,
    landscape_mode: bool = False,
    row_height_mm: Optional[float] = None,
    col_widths: Optional[List[float]] = None,
) -> bytes:
    """
    Generates a customizable N-students-per-sheet printable PDF for a college (or all colleges),
    featuring big permanent register numbers (A101...) and registered event names (Vertical by default).
    """
    college_sections = _prepare_college_student_sections(conn, college_id=college_id, search=search)
    per_page = max(1, min(50, int(per_page or 8)))
    return _build_8_per_sheet_pdf(
        conn,
        doc_title=f"Student Registration Sheets ({per_page} Per Sheet)",
        sheet_heading="Student Event Registration Sheet",
        code_col_header="Register No",
        col3_header="Student Name & Contact",
        col4_header="Registered Events",
        college_sections=college_sections,
        per_page=per_page,
        landscape_mode=landscape_mode,
        row_height_mm=row_height_mm,
        col_widths=col_widths,
    )


def _prepare_group_team_sections(
    conn: sqlite3.Connection,
    college_id: Optional[int] = None,
    event_id: Optional[int] = None,
    search: str = "",
) -> List[Dict[str, Any]]:
    cursor = conn.cursor()
    query = """
        SELECT gr.id as group_id, gr.registration_code, gr.team_name, gr.college_id,
               c.name as college_name, c.code as college_code, c.city as college_city,
               e.name as event_name, e.event_code
        FROM group_registrations gr
        JOIN colleges c ON gr.college_id = c.id
        JOIN events e ON gr.event_id = e.id
        WHERE gr.status = 'confirmed'
    """
    params: List[Any] = []
    if college_id is not None:
        query += " AND gr.college_id = ?"
        params.append(college_id)
    if event_id is not None:
        query += " AND gr.event_id = ?"
        params.append(event_id)
    if search and search.strip():
        pat = f"%{search.strip().upper()}%"
        query += """ AND (
            UPPER(gr.registration_code) LIKE ? OR
            UPPER(gr.team_name) LIKE ? OR
            UPPER(c.name) LIKE ? OR
            UPPER(c.code) LIKE ? OR
            UPPER(e.name) LIKE ? OR
            UPPER(e.event_code) LIKE ? OR
            EXISTS (
                SELECT 1 FROM group_members gm2
                JOIN students s2 ON gm2.student_id = s2.id
                WHERE gm2.group_registration_id = gr.id
                  AND (UPPER(s2.reg_no) LIKE ? OR UPPER(s2.name) LIKE ?)
            )
        )"""
        params.extend([pat, pat, pat, pat, pat, pat, pat, pat])

    query += " ORDER BY c.name ASC, gr.registration_code ASC;"
    teams = cursor.execute(query, params).fetchall()

    grouped: Dict[int, Dict[str, Any]] = {}
    for t in teams:
        cid = t["college_id"]
        if cid not in grouped:
            grouped[cid] = {
                "college_title": f"{t['college_name']} ({t['college_code']}) — {t['college_city']}",
                "entries": [],
            }
        members = cursor.execute(
            """
            SELECT s.name, s.reg_no, gm.role
            FROM group_members gm
            JOIN students s ON gm.student_id = s.id
            WHERE gm.group_registration_id = ?
            ORDER BY gm.role DESC, s.reg_no ASC;
            """,
            (t["group_id"],),
        ).fetchall()
        leader_parts = [f"{m['name']} ({m['reg_no']})" for m in members if m["role"] == "leader"]
        other_parts = [f"{m['name']} ({m['reg_no']})" for m in members if m["role"] != "leader"]
        lines = []
        if leader_parts:
            lines.append(f"Leader: {', '.join(leader_parts)}")
        if other_parts:
            lines.append(f"Members: {', '.join(other_parts)}")

        grouped[cid]["entries"].append(
            {
                "big_code": t["registration_code"],
                "col3": f"{t['event_name']}\n({t['event_code']}) • Team: {t['team_name']}",
                "col4": "\n".join(lines) if lines else "No members listed",
            }
        )
    return list(grouped.values())


def generate_group_team_sheets_pdf(
    conn: sqlite3.Connection,
    college_id: Optional[int] = None,
    event_id: Optional[int] = None,
    search: str = "",
    per_page: int = 8,
    landscape_mode: bool = False,
    row_height_mm: Optional[float] = None,
    col_widths: Optional[List[float]] = None,
) -> bytes:
    """
    Generates a customizable N-teams-per-sheet printable PDF for group event registrations,
    featuring big permanent team numbers (G01...), event names, and member register numbers (Vertical by default).
    """
    college_sections = _prepare_group_team_sections(
        conn, college_id=college_id, event_id=event_id, search=search
    )
    per_page = max(1, min(50, int(per_page or 8)))
    return _build_8_per_sheet_pdf(
        conn,
        doc_title=f"Group Event Team Sheets ({per_page} Per Sheet)",
        sheet_heading="Group Event Team Sheet",
        code_col_header="Team No",
        col3_header="Event Name & Team",
        col4_header="Team Members (Reg No)",
        college_sections=college_sections,
        per_page=per_page,
        landscape_mode=landscape_mode,
        row_height_mm=row_height_mm,
        col_widths=col_widths,
    )


def _prepare_event_sheet_sections(
    conn: sqlite3.Connection,
    event_id: int,
    num_columns: int = 3,
    custom_labels: Optional[List[str]] = None,
    per_page: int = 10,
    landscape_mode: bool = False,
) -> tuple:
    cursor = conn.cursor()
    ev = cursor.execute("SELECT * FROM events WHERE id = ?;", (event_id,)).fetchone()
    if not ev:
        raise ValueError(f"Event ID {event_id} not found.")

    num_columns = max(1, min(12, int(num_columns or 3)))
    per_page = max(1, min(50, int(per_page or 10)))
    parsed_labels = [lbl.strip() for lbl in (custom_labels or []) if lbl is not None]
    default_prefix = "C" if num_columns > 7 else "Col "
    criteria_headers = [
        parsed_labels[i] if i < len(parsed_labels) and parsed_labels[i] else f"{default_prefix}{i + 1}"
        for i in range(num_columns)
    ]

    is_ind = ev["item_type"] == "individual"
    reg_col_header = "Register No" if is_ind else "Team No"
    if is_ind:
        rows_raw = cursor.execute(
            """
            SELECT s.reg_no as reg_code
            FROM individual_registrations ir
            JOIN students s ON ir.student_id = s.id
            WHERE ir.event_id = ? AND ir.status = 'confirmed'
            ORDER BY s.reg_no ASC;
            """,
            (event_id,),
        ).fetchall()
    else:
        rows_raw = cursor.execute(
            """
            SELECT gr.registration_code as reg_code
            FROM group_registrations gr
            WHERE gr.event_id = ? AND gr.status = 'confirmed'
            ORDER BY gr.registration_code ASC;
            """,
            (event_id,),
        ).fetchall()

    reg_codes = [r["reg_code"] for r in rows_raw]
    headers = ["Sl", reg_col_header, *criteria_headers, "Total"]

    pagesize = landscape(A4) if landscape_mode else A4
    usable_width = pagesize[0] - (24 * mm)
    usable_mm = usable_width / mm
    sl_w = 10.0 if not landscape_mode else 12.0
    reg_w = 28.0 if not landscape_mode else 34.0
    total_w = 24.0 if not landscape_mode else 28.0
    crit_w = round((usable_mm - sl_w - reg_w - total_w) / float(num_columns), 1)
    col_widths_mm = [sl_w, reg_w, *([crit_w] * num_columns), total_w]
    col_widths_pt = [w * mm for w in col_widths_mm]

    styles = getSampleStyleSheet()
    centered_header_style = ParagraphStyle(
        "MelioraSheetHeaderCentered",
        parent=styles["Normal"],
        fontName="Helvetica-Bold",
        fontSize=8.0 if not landscape_mode else 8.5,
        leading=10.0,
        textColor=colors.white,
        alignment=TA_CENTER,
    )
    reg_cell_style = ParagraphStyle(
        "MelioraSheetRegCell",
        parent=styles["Normal"],
        fontName="Helvetica-Bold",
        fontSize=10.0 if not landscape_mode else 10.5,
        leading=12.0,
        textColor=NAVY_PRIMARY,
        alignment=TA_CENTER,
    )
    sign_label_style = ParagraphStyle(
        "MelioraSheetSignLabel",
        parent=styles["Normal"],
        fontName="Helvetica-Bold",
        fontSize=8.8 if not landscape_mode else 9.5,
        leading=12,
        textColor=NAVY_PRIMARY,
    )

    judge_line = "Name of the Judge: _______________________" if not landscape_mode else "Name of the Judge: ______________________________________________"
    sign_line = "Signature: __________________" if not landscape_mode else "Signature: ____________________________________"
    judge_sign_tbl = Table(
        [[_cell_paragraph(judge_line, sign_label_style), _cell_paragraph(sign_line, sign_label_style)]],
        colWidths=[usable_width * 0.56, usable_width * 0.44],
        rowHeights=[11.5 * mm],
    )
    judge_sign_tbl.setStyle(
        TableStyle(
            [
                ("BOX", (0, 0), (-1, -1), 0.9, GOLD_ACCENT),
                ("BACKGROUND", (0, 0), (-1, -1), colors.Color(0.996, 0.988, 0.955, alpha=0.85)),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("LEFTPADDING", (0, 0), (-1, -1), 8 if not landscape_mode else 10),
                ("RIGHTPADDING", (0, 0), (-1, -1), 8 if not landscape_mode else 10),
            ]
        )
    )
    judge_extra = [Spacer(1, 3 * mm), judge_sign_tbl]

    base_title = f"Event Sheet — {ev['name']} ({ev['event_code']})"
    base_meta = (
        f"Category: {ev['fest_category'].upper()} ({ev['item_type'].upper()}) | "
        f"Schedule: {format_date_ddmmyyyy(ev['event_date'])} at {ev['event_time']} | Venue: {ev['venue']}"
    )

    if not reg_codes:
        return base_title, [
            {
                "title": base_title,
                "headers": headers,
                "rows": [],
                "col_widths": col_widths_pt,
                "header_row_height_mm": 7.5,
                "default_row_height_mm": 8.2,
                "meta_lines": [f"{base_meta} | Total Registered: 0"],
                "empty_message": "No registered participants/teams for this event yet.",
                "extra_flowables": judge_extra,
                "_already_paginated": True,
                "show_judge_signature": True,
            }
        ]

    total_sheets = (len(reg_codes) + per_page - 1) // per_page
    sections: List[Dict[str, Any]] = []

    for sheet_idx in range(total_sheets):
        start_idx = sheet_idx * per_page
        chunk = reg_codes[start_idx : start_idx + per_page]
        rows = [
            [str(start_idx + i + 1), code, *([""] * (num_columns + 1))]
            for i, code in enumerate(chunk)
        ]
        is_last = sheet_idx == total_sheets - 1
        sections.append(
            {
                "title": base_title,
                "headers": headers,
                "rows": rows,
                "col_widths": col_widths_pt,
                "header_row_height_mm": 7.5,
                "default_row_height_mm": 8.2,
                "row_heights": [7.5 * mm] + [8.2 * mm] * len(chunk),
                "header_style": centered_header_style,
                "body_style": reg_cell_style,
                "meta_lines": [
                    f"{base_meta} | Sheet {sheet_idx + 1} of {total_sheets} | Rows/Sheet: {per_page} | Registered: {len(reg_codes)}"
                ],
                "extra_flowables": judge_extra if is_last else None,
                "_already_paginated": True,
                "show_judge_signature": is_last,
            }
        )

    return base_title, sections


def generate_event_sheet_pdf(
    conn: sqlite3.Connection,
    event_id: int,
    num_columns: int = 3,
    custom_labels: Optional[List[str]] = None,
    per_page: int = 10,
    landscape_mode: bool = False,
    row_height_mm: Optional[float] = None,
    col_widths: Optional[List[float]] = None,
) -> bytes:
    """
    Generates an Event Judge/Evaluation Sheet PDF (Vertical by default) with customizable rows per sheet,
    row height, column count/labels, per-column widths, Total column, and Judge Signature lines.
    """
    base_title, sections = _prepare_event_sheet_sections(
        conn,
        event_id=event_id,
        num_columns=num_columns,
        custom_labels=custom_labels,
        per_page=per_page,
        landscape_mode=landscape_mode,
    )
    return build_pdf_sections_document(
        conn,
        doc_title=base_title,
        sections=sections,
        landscape_mode=landscape_mode,
        compact_header=True,
        rows_per_page=per_page,
        row_height_mm=row_height_mm,
        col_widths_override=col_widths,
    )


def get_pdf_preview_data(
    conn: sqlite3.Connection,
    report_type: str,
    landscape_mode: bool = False,
    rows_per_page: Optional[int] = None,
    row_height_mm: Optional[float] = None,
    col_widths: Optional[List[float]] = None,
    event_id: Optional[int] = None,
    college_id: Optional[int] = None,
    search: str = "",
    lb_type: str = "college",
    include_drafts: bool = False,
    num_columns: int = 3,
    custom_labels: Optional[List[str]] = None,
) -> Dict[str, Any]:
    """
    Computes the exact paginated table sections, column widths (mm), and row heights (mm)
    for live PDF layout customization preview before downloading.
    """
    rtype = (report_type or "").strip().lower()
    orientation = "landscape" if landscape_mode else "portrait"

    if rtype in ("college_sheets", "group_sheets"):
        per_page = max(1, min(50, int(rows_per_page or 8)))
        pagesize = landscape(A4) if landscape_mode else A4
        usable_width_mm = round((pagesize[0] - (20 * mm)) / mm, 1)
        default_row_h = (
            min(34.0, (135.0 if landscape_mode else 218.0) / float(per_page))
            if per_page <= 8
            else max(10.0, (135.0 if landscape_mode else 218.0) / float(per_page))
        )
        eff_row_h = max(5.0, min(80.0, float(row_height_mm))) if row_height_mm is not None else round(default_row_h, 1)
        default_widths = [10.0, 40.0, 52.0, round(usable_width_mm - 102.0, 1)]
        resolved_widths = _scale_col_widths_mm(col_widths or default_widths, 4, usable_width_mm)

        if rtype == "college_sheets":
            raw_sections = _prepare_college_student_sections(conn, college_id=college_id, search=search)
            doc_title = f"Student Registration Sheets ({per_page} Per Sheet)"
            headers = ["#", "Register No", "Student Name & Contact", "Registered Events"]
        else:
            raw_sections = _prepare_group_team_sections(conn, college_id=college_id, event_id=event_id, search=search)
            doc_title = f"Group Event Team Sheets ({per_page} Per Sheet)"
            headers = ["#", "Team No", "Event Name & Team", "Team Members (Reg No)"]

        preview_sections: List[Dict[str, Any]] = []
        for col_sec in raw_sections:
            entries = col_sec.get("entries") or []
            if not entries:
                continue
            total_sheets = (len(entries) + per_page - 1) // per_page
            for s_idx in range(total_sheets):
                start_num = s_idx * per_page
                chunk = entries[start_num : start_num + per_page]
                preview_sections.append(
                    {
                        "title": col_sec["college_title"],
                        "meta_lines": [
                            f"Sheet {s_idx + 1} of {total_sheets} | Rows/Sheet: {per_page} | Total: {len(entries)}"
                        ],
                        "rows": [
                            [str(start_num + i + 1), e["big_code"], e["col3"], e["col4"]]
                            for i, e in enumerate(chunk)
                        ],
                        "show_judge_signature": False,
                    }
                )
        if not preview_sections:
            preview_sections = [
                {
                    "title": doc_title,
                    "meta_lines": ["No registered records found for the selected filter."],
                    "rows": [],
                    "show_judge_signature": False,
                }
            ]

        return {
            "report_type": rtype,
            "doc_title": doc_title,
            "orientation": orientation,
            "usable_width_mm": usable_width_mm,
            "rows_per_page": per_page,
            "row_height_mm": round(eff_row_h, 1),
            "default_row_height_mm": round(default_row_h, 1),
            "headers": headers,
            "col_widths_mm": resolved_widths,
            "default_col_widths_mm": _scale_col_widths_mm(default_widths, 4, usable_width_mm),
            "sections": preview_sections,
        }

    pagesize = landscape(A4) if landscape_mode else A4
    usable_width_pt = pagesize[0] - (24 * mm)
    usable_width_mm = round(usable_width_pt / mm, 1)

    if rtype == "event_sheet":
        if event_id is None:
            raise ValueError("event_id is required.")
        per_page = max(1, min(50, int(rows_per_page or 10)))
        doc_title, raw_sections = _prepare_event_sheet_sections(
            conn,
            event_id=event_id,
            num_columns=num_columns,
            custom_labels=custom_labels,
            per_page=per_page,
            landscape_mode=landscape_mode,
        )
        default_row_h = 8.2
    elif rtype == "participants":
        if event_id is None:
            raise ValueError("event_id is required.")
        doc_title, raw_sections = _prepare_event_participants_sections(conn, event_id=event_id, college_id=college_id)
        per_page = rows_per_page
        default_row_h = 7.0
    elif rtype == "results":
        doc_title, raw_sections = _prepare_overall_results_sections(conn, event_id=event_id, include_drafts=include_drafts)
        per_page = rows_per_page
        default_row_h = 7.5
    elif rtype == "leaderboard":
        doc_title, raw_sections = _prepare_leaderboard_sections(conn, lb_type=lb_type)
        per_page = rows_per_page
        default_row_h = 7.5
    else:
        raise ValueError(f"Unsupported preview report_type: {rtype}")

    paginated = _apply_section_pagination_and_layout(
        raw_sections,
        usable_width_pt=usable_width_pt,
        rows_per_page=per_page,
        row_height_mm=row_height_mm,
        col_widths_override=col_widths,
    )

    headers = paginated[0]["headers"] if paginated else []
    base_raw_widths = [w / mm if rtype == "event_sheet" else float(w) for w in (raw_sections[0].get("col_widths") or [])]
    default_col_widths_mm = _scale_col_widths_mm(base_raw_widths, len(headers), usable_width_mm) if headers else []
    if col_widths and len(col_widths) == len(headers):
        resolved_col_widths_mm = _scale_col_widths_mm(col_widths, len(headers), usable_width_mm)
    else:
        resolved_col_widths_mm = list(default_col_widths_mm)

    eff_row_h = max(4.0, min(80.0, float(row_height_mm))) if row_height_mm is not None else default_row_h
    preview_sections = [
        {
            "title": sec["title"],
            "meta_lines": sec.get("meta_lines") or [],
            "rows": [[str(c) for c in row] for row in (sec.get("rows") or [])],
            "footer_lines": sec.get("footer_lines") or [],
            "empty_message": sec.get("empty_message") or "No records available.",
            "show_judge_signature": bool(sec.get("show_judge_signature")),
        }
        for sec in paginated
    ]

    return {
        "report_type": rtype,
        "doc_title": doc_title,
        "orientation": orientation,
        "usable_width_mm": usable_width_mm,
        "rows_per_page": per_page,
        "row_height_mm": round(eff_row_h, 1),
        "default_row_height_mm": default_row_h,
        "headers": headers,
        "col_widths_mm": resolved_col_widths_mm,
        "default_col_widths_mm": default_col_widths_mm,
        "sections": preview_sections,
    }
