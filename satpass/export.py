"""Write a prediction Result to Excel, PDF or CSV."""

from __future__ import annotations

import csv
from datetime import datetime
from pathlib import Path
from xml.sax.saxutils import escape

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import LongTable, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from . import APP_NAME
from .report import (ACCURACY_NOTE, COLUMNS, Column, context, daily_summary, duration_text,
                     header_lines, offset_text, schedule_columns, text_value, utc)
from .passes import Result, compass

NAVY = "1F3A5F"
STRIPE = "F2F6FA"
BAND = "DCE6F2"
QUALITY_FILL = {"Excellent": "C6EFCE", "Good": "E2F0D9", "Fair": "FFF2CC", "Poor": "FCE4D6"}
EXCEL_MAX_ROWS = 1_048_000
PDF_DETAIL_LIMIT = 3000  # passes


class ExportError(Exception):
    pass


def safe_text(value):
    """Stop spreadsheet programs from running text (e.g. a satellite name) as a formula."""
    if isinstance(value, str) and value[:1] in ("=", "+", "-", "@", "\t", "\r"):
        if value[1:].replace(".", "", 1).replace(":", "").isdigit():
            return value  # plain numbers and UTC offsets are harmless
        return "'" + value
    return value


# ---------------------------------------------------------------- Excel

_FORMATS = {"date": "yyyy-mm-dd", "time": "hh:mm:ss", "datetime": "yyyy-mm-dd hh:mm:ss",
            "int": "0", "f1": "0.0", "f2": "0.00"}  # fmt: skip
_thin = Side(style="thin", color="D0D7E2")
_BORDER = Border(left=_thin, right=_thin, top=_thin, bottom=_thin)
_CENTER = Alignment(horizontal="center", vertical="center")


def _fill(color: str) -> PatternFill:
    return PatternFill("solid", fgColor=color)


def _excel_value(value):
    if isinstance(value, datetime):
        return value.replace(tzinfo=None, microsecond=0)
    if isinstance(value, str):
        return safe_text(value)
    return value


def _header_row(ws, row: int, titles: list[str]):
    for col, title in enumerate(titles, 1):
        cell = ws.cell(row, col, title)
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = _fill(NAVY)
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        cell.border = _BORDER
    ws.row_dimensions[row].height = 32


def _data_row(ws, row: int, values: list, kinds: list[str], fill: str | None = None):
    for col, (value, kind) in enumerate(zip(values, kinds), 1):
        cell = ws.cell(row, col, _excel_value(value))
        cell.border = _BORDER
        cell.alignment = _CENTER
        if kind in _FORMATS and value is not None:
            cell.number_format = _FORMATS[kind]
        if fill:
            cell.fill = _fill(fill)


def _title(ws, text: str, result: Result) -> int:
    """Write a title block and return the first free row."""
    ws.cell(1, 1, text).font = Font(bold=True, size=16, color=NAVY)
    row = 2
    for label, value in header_lines(result):
        ws.cell(row, 1, label).font = Font(bold=True)
        ws.cell(row, 3, safe_text(value))
        row += 1
    return row + 1


def _page_setup(ws, header_row: int | None = None):
    ws.page_setup.orientation = "landscape"
    ws.page_setup.paperSize = ws.PAPERSIZE_A4
    ws.page_setup.fitToWidth = 1
    ws.page_setup.fitToHeight = 0
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws.print_options.horizontalCentered = True
    ws.page_margins.left = ws.page_margins.right = 0.3
    ws.oddFooter.center.text = "Page &P of &N"
    if header_row:
        ws.print_title_rows = f"{header_row}:{header_row}"


def _widths(ws, widths: list[int]):
    for i, width in enumerate(widths, 1):
        ws.column_dimensions[get_column_letter(i)].width = width


def _column_values(columns: list[Column], p, ctx):
    values = []
    for c in columns:
        value = c.value(p, ctx)
        values.append(round(value, 3) if isinstance(value, float) else value)
    return values


def export_excel(result: Result, path: str | Path) -> None:
    track_rows = sum(len(p.track) for p in result.passes)
    if track_rows > EXCEL_MAX_ROWS:
        raise ExportError(
            f"The pointing table has {track_rows:,} rows, more than Excel can hold. "
            "Use a larger time step or fewer days."
        )
    ctx = context(result)
    wb = Workbook()

    # 1. Schedule: grouped by day, ready to print
    ws = wb.active
    ws.title = "Schedule"
    columns = schedule_columns()
    head = _title(ws, "Satellite Overpass Schedule", result)
    _header_row(ws, head, [c.title for c in columns])
    ws.freeze_panes = ws.cell(head + 1, 1)
    kinds = [c.kind for c in columns]
    quality_col = [c.title for c in columns].index("Quality") + 1
    row = head + 1
    for day, items in result.by_day().items():
        label = f"{day:%A, %d %B %Y}  -  {len(items)} overpass{'es' if len(items) != 1 else ''}"
        ws.cell(row, 1, label).font = Font(bold=True, color=NAVY)
        for col in range(1, len(columns) + 1):
            ws.cell(row, col).fill = _fill(BAND)
        ws.merge_cells(start_row=row, start_column=1, end_row=row, end_column=len(columns))
        row += 1
        for n, p in enumerate(items):
            _data_row(ws, row, _column_values(columns, p, ctx), kinds, STRIPE if n % 2 else None)
            ws.cell(row, quality_col).fill = _fill(QUALITY_FILL[p.quality])
            row += 1
    _widths(ws, [max(c.width, 11 if i == 0 else 0) for i, c in enumerate(columns)])
    _page_setup(ws, head)

    # 2. All pass data: one flat table for sorting and filtering
    ws = wb.create_sheet("All pass data")
    _header_row(ws, 1, [c.title for c in COLUMNS])
    kinds = [c.kind for c in COLUMNS]
    for r, p in enumerate(result.passes, 2):
        _data_row(ws, r, _column_values(COLUMNS, p, ctx), kinds, STRIPE if r % 2 else None)
    ws.freeze_panes = "F2"
    ws.auto_filter.ref = f"A1:{get_column_letter(len(COLUMNS))}{max(len(result.passes) + 1, 1)}"
    _widths(ws, [c.width + 2 for c in COLUMNS])
    _page_setup(ws, 1)

    # 3. Daily summary
    ws = wb.create_sheet("Daily summary")
    titles = ["Date", "Day", "Overpasses", "Passes >= 30 deg", "Visible passes", "First AOS",
              "Last LOS", "Best elevation (deg)", "Best pass", "Total contact (h:mm:ss)"]  # fmt: skip
    _header_row(ws, 1, titles)
    for r, d in enumerate(daily_summary(result), 2):
        _data_row(
            ws, r,
            [d["date"], d["day"], d["passes"], d["good"], d["visible"], d["first_aos"], d["last_los"],
             None if d["best_elevation"] is None else round(d["best_elevation"], 1), d["best_pass"],
             duration_text(d["contact"])],
            ["date", "text", "int", "int", "int", "time", "time", "f1", "text", "text"],
            STRIPE if r % 2 else None,
        )  # fmt: skip
    ws.freeze_panes = "B2"
    ws.auto_filter.ref = f"A1:J{result.options.days + 1}"
    _widths(ws, [12, 6, 12, 12, 10, 11, 11, 12, 30, 14])
    _page_setup(ws, 1)

    # 4. Pointing table
    if track_rows:
        ws = wb.create_sheet("Pointing table")
        titles = ["Date", "Time (local)", "Time (UTC)", "Satellite", "Pass # of day",
                  "Azimuth (deg)", "Elevation (deg)", "Range (km)", "Range rate (km/s)",
                  "Doppler (kHz)", "Sunlit"]  # fmt: skip
        ws.append(titles)
        _header_row(ws, 1, titles)
        r = 2
        formats = {1: "yyyy-mm-dd", 2: "hh:mm:ss", 3: "yyyy-mm-dd hh:mm:ss", 6: "0.0", 7: "0.0",
                   8: "0", 9: "0.000", 10: "0.000"}  # fmt: skip
        for p in result.passes:
            for t in p.track:
                ws.append(
                    [t.time.date(), _excel_value(t.time), _excel_value(utc(t.time)),
                     safe_text(p.satellite), p.number, round(t.azimuth, 2), round(t.elevation, 2),
                     round(t.range_km, 1), round(t.range_rate, 3), round(t.doppler_khz, 3),
                     "Yes" if t.sunlit else "No"]
                )  # fmt: skip
                for col, fmt in formats.items():
                    ws.cell(r, col).number_format = fmt
                r += 1
        ws.freeze_panes = "A2"
        ws.auto_filter.ref = f"A1:K{r - 1}"
        _widths(ws, [12, 12, 20, 22, 9, 11, 11, 10, 11, 11, 8])
        _page_setup(ws, 1)

    # 5. Orbital elements
    ws = wb.create_sheet("Satellites")
    elements = [s.elements() for s in result.satellites]
    _header_row(ws, 1, ["Parameter"] + [safe_text(s.name) for s in result.satellites])
    for r, key in enumerate(elements[0], 2):
        ws.cell(r, 1, key).font = Font(bold=True)
        ws.cell(r, 1).border = _BORDER
        for c, data in enumerate(elements, 2):
            cell = ws.cell(r, c, _excel_value(data[key]))
            cell.border = _BORDER
            cell.alignment = Alignment(horizontal="left")
    ws.freeze_panes = "B2"
    _widths(ws, [28] + [74 if len(elements) == 1 else 40] * len(elements))
    _page_setup(ws)

    # 6. Read me
    ws = wb.create_sheet("Read me")
    ws.cell(1, 1, "What the columns mean").font = Font(bold=True, size=14, color=NAVY)
    _header_row(ws, 2, ["Column", "Meaning"])
    for r, c in enumerate(COLUMNS, 3):
        _data_row(ws, r, [c.title, c.help], ["text", "text"])
        ws.cell(r, 2).alignment = Alignment(wrap_text=True, vertical="center")
    r = len(COLUMNS) + 4
    ws.cell(r, 1, "Accuracy").font = Font(bold=True)
    ws.cell(r, 2, ACCURACY_NOTE).alignment = Alignment(wrap_text=True, vertical="top")
    ws.row_dimensions[r].height = 80
    for warning in result.warnings:
        r += 1
        ws.cell(r, 1, "Warning").font = Font(bold=True, color="C00000")
        ws.cell(r, 2, safe_text(warning)).alignment = Alignment(wrap_text=True, vertical="top")
    _widths(ws, [30, 100])
    _page_setup(ws)

    wb.save(path)


# ---------------------------------------------------------------- PDF

_PDF_TITLES = {
    "Pass # of day": "#", "Max elevation time": "Max at", "Duration (m:ss)": "Length",
    "Max elevation (deg)": "Max deg", "AOS azimuth (deg)": "AOS az", "LOS azimuth (deg)": "LOS az",
    "AOS dir": "from", "LOS dir": "to", "Visible to eye": "Visible", "Time reliability": "Reliability",
}  # fmt: skip
_PDF_WIDTHS = [21, 8, 42, 18, 18, 18, 13, 14, 16, 13, 10, 13, 10, 13, 30]  # mm, total 257+


def _table_style(extra: list) -> TableStyle:
    return TableStyle(
        [
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#" + NAVY)),
            ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
            ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
            ("FONTSIZE", (0, 0), (-1, -1), 7.5),
            ("ALIGN", (0, 0), (-1, -1), "CENTER"),
            ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
            ("GRID", (0, 0), (-1, -1), 0.25, colors.HexColor("#C9D2DE")),
            ("TOPPADDING", (0, 0), (-1, -1), 1.5),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 1.5),
        ]
        + extra
    )


def _fit(text: str, limit: int) -> str:
    return text if len(text) <= limit else text[: limit - 1] + "…"


def export_pdf(result: Result, path: str | Path, detailed: bool = True) -> None:
    ctx = context(result)
    styles = getSampleStyleSheet()
    styles["Title"].textColor = colors.HexColor("#" + NAVY)
    styles["Heading2"].textColor = colors.HexColor("#" + NAVY)
    small = ParagraphStyle("small", parent=styles["BodyText"], fontSize=8, leading=10)

    def footer(canvas, doc):
        canvas.saveState()
        canvas.setFont("Helvetica", 7)
        canvas.setFillColor(colors.grey)
        canvas.drawString(12 * mm, 7 * mm, f"{APP_NAME} - {result.station.name}")
        canvas.drawRightString(landscape(A4)[0] - 12 * mm, 7 * mm, f"Page {doc.page}")
        canvas.restoreState()

    doc = SimpleDocTemplate(
        str(path), pagesize=landscape(A4), leftMargin=12 * mm, rightMargin=12 * mm,
        topMargin=10 * mm, bottomMargin=13 * mm, title="Satellite Overpass Schedule",
    )  # fmt: skip
    story = [Paragraph("Satellite Overpass Schedule", styles["Title"])]
    info = [[label, Paragraph(escape(value), small)] for label, value in header_lines(result)]
    story.append(Table(info, colWidths=[38 * mm, 235 * mm], hAlign="LEFT", style=[
        ("FONTNAME", (0, 0), (0, -1), "Helvetica-Bold"), ("FONTSIZE", (0, 0), (0, -1), 8),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("TOPPADDING", (0, 0), (-1, -1), 0), ("BOTTOMPADDING", (0, 0), (-1, -1), 1),
    ]))  # fmt: skip
    story.append(Spacer(1, 3 * mm))
    story.append(Paragraph(escape(ACCURACY_NOTE), small))
    for warning in result.warnings[:10]:
        story.append(Paragraph(f'<font color="#C00000">Warning: {escape(warning)}</font>', small))

    # Daily schedule
    story.append(Paragraph("Daily schedule", styles["Heading2"]))
    columns = schedule_columns()
    data = [[_PDF_TITLES.get(c.title, c.title) for c in columns]]
    extra = []
    quality_col = [c.title for c in columns].index("Quality")
    for day, items in result.by_day().items():
        row = len(data)
        data.append([f"{day:%A, %d %B %Y}  -  {len(items)} overpass{'es' if len(items) != 1 else ''}"]
                    + [""] * (len(columns) - 1))
        extra += [("SPAN", (0, row), (-1, row)), ("ALIGN", (0, row), (-1, row), "LEFT"),
                  ("BACKGROUND", (0, row), (-1, row), colors.HexColor("#" + BAND)),
                  ("FONTNAME", (0, row), (-1, row), "Helvetica-Bold"),
                  ("NOSPLIT", (0, row), (-1, min(row + 1, row + len(items))))]  # fmt: skip
        for p in items:
            row = len(data)
            cells = [text_value(c, p, ctx) for c in columns]
            cells[2] = _fit(cells[2], 26)
            cells[-1] = p.reliability.replace(" - refresh TLE", "")
            data.append(cells)
            extra.append(("BACKGROUND", (quality_col, row), (quality_col, row),
                          colors.HexColor("#" + QUALITY_FILL[p.quality])))
    scale = 273 / sum(_PDF_WIDTHS)
    story.append(LongTable(data, colWidths=[w * scale * mm for w in _PDF_WIDTHS], repeatRows=1,
                           style=_table_style(extra)))

    if detailed and len(result.passes) > PDF_DETAIL_LIMIT:
        detailed = False  # would add hundreds of pages
        story.append(Paragraph("Pass details are left out of this PDF because the period is very "
                               "long. They are all in the Excel export.", small))
    if detailed and result.passes:
        story.append(Paragraph("Pass details (UTC, range, Doppler, antenna, lighting)", styles["Heading2"]))
        heads = ["Date", "Satellite", "AOS UTC", "LOS UTC", "Range km\nAOS / min / LOS",
                 "Alt km", "Sub-point\nlat, lon", "Doppler kHz\nAOS / LOS", "Az / El speed\ndeg/s",
                 "Travel", "Sunlit", "Sun el", "TLE age\ndays"]  # fmt: skip
        rows = [heads]
        for p in result.passes:
            rows.append([
                p.aos.date().isoformat(), _fit(p.satellite, 22),
                f"{utc(p.aos):%H:%M:%S}", f"{utc(p.los):%H:%M:%S}",
                f"{p.aos_range:.0f} / {p.tca_range:.0f} / {p.los_range:.0f}", f"{p.altitude_km:.0f}",
                f"{p.sub_latitude:.1f}, {p.sub_longitude:.1f}",
                f"{p.aos_doppler_khz:+.2f} / {p.los_doppler_khz:+.2f}",
                f"{p.max_az_rate:.2f} / {p.max_el_rate:.2f}", p.direction,
                "Yes" if p.sunlit else "No", f"{p.sun_elevation:.0f}", f"{p.tle_age_days:.1f}",
            ])  # fmt: skip
        widths = [19, 37, 16, 16, 34, 12, 24, 29, 24, 19, 11, 11, 13]
        scale = 273 / sum(widths)
        story.append(LongTable(rows, colWidths=[w * scale * mm for w in widths], repeatRows=1,
                               style=_table_style([("ROWBACKGROUNDS", (0, 1), (-1, -1),
                                                    [colors.white, colors.HexColor("#" + STRIPE)])])))

    story.append(Paragraph("Orbital elements", styles["Heading2"]))
    elements = [s.elements() for s in result.satellites]
    for start in range(0, len(elements), 5):
        group = elements[start : start + 5]
        keys = [k for k in group[0] if k not in ("Satellite", "TLE line 1", "TLE line 2")]
        rows = [["Parameter"] + [_fit(e["Satellite"], 28) for e in group]]
        rows += [[k] + [str(e[k]) for e in group] for k in keys]
        story.append(Table(rows, colWidths=[55 * mm] + [218 / max(len(group), 3) * mm] * len(group),
                           repeatRows=1, style=_table_style([("ALIGN", (0, 0), (0, -1), "LEFT")])))
        story.append(Spacer(1, 4 * mm))

    doc.build(story, onFirstPage=footer, onLaterPages=footer)


# ---------------------------------------------------------------- CSV


def export_csv_simple(result: Result, path: str | Path) -> None:
    """Compact machine friendly layout: one row per pass, ISO 8601 times with offset."""
    with open(path, "w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(["satellite", "norad", "aos_local", "los_local", "duration_s",
                         "max_elevation_deg", "max_elevation_local", "aos_azimuth_deg",
                         "los_azimuth_deg"])  # fmt: skip
        for p in result.passes:
            writer.writerow([
                safe_text(p.satellite), p.norad, p.aos.isoformat(), p.los.isoformat(), p.duration,
                f"{p.max_elevation:.1f}", p.tca.isoformat(), f"{p.aos_azimuth:.1f}",
                f"{p.los_azimuth:.1f}",
            ])  # fmt: skip


def export_csv_full(result: Result, path: str | Path) -> None:
    ctx = context(result)
    # utf-8-sig so Excel on Windows detects the encoding
    with open(path, "w", newline="", encoding="utf-8-sig") as handle:
        writer = csv.writer(handle)
        writer.writerow([c.title for c in COLUMNS])
        for p in result.passes:
            row = []
            for c in COLUMNS:
                if c.kind == "time":
                    value = c.value(p, ctx).isoformat()
                else:
                    value = text_value(c, p, ctx)
                row.append(safe_text(value) if c.kind == "text" else value)
            writer.writerow(row)


def export_csv_track(result: Result, path: str | Path) -> None:
    if not any(p.track for p in result.passes):
        raise ExportError("There is no pointing table. Turn it on in step 3 and calculate again.")
    with open(path, "w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(["satellite", "norad", "time_local", "time_utc", "azimuth_deg",
                         "elevation_deg", "range_km", "range_rate_km_s", "doppler_khz", "sunlit"])  # fmt: skip
        for p in result.passes:
            for t in p.track:
                writer.writerow([
                    safe_text(p.satellite), p.norad, t.time.isoformat(), utc(t.time).isoformat(),
                    f"{t.azimuth:.2f}", f"{t.elevation:.2f}", f"{t.range_km:.1f}",
                    f"{t.range_rate:.3f}", f"{t.doppler_khz:.3f}", int(t.sunlit),
                ])  # fmt: skip
