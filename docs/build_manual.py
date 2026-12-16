"""Build manual.pdf.  Run from the project folder:  python docs/build_manual.py

Screenshots come from docs/make_screenshots.py. The column reference is read from
satpass.report so it always matches the program.
"""

import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
IMG = Path(__file__).parent / "img"

from PIL import Image
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import (BaseDocTemplate, Frame, Image as RLImage, KeepTogether, PageBreak,
                                PageTemplate, Paragraph, Preformatted, Spacer, Table, TableStyle)
from reportlab.platypus.tableofcontents import TableOfContents

from satpass import __version__
from satpass.report import COLUMNS

NAVY, BLUE, STRIPE, TIPBG, WARNBG = "#1f3a5f", "#2563eb", "#f2f6fa", "#eaf1fc", "#fff4d6"
WIDTH = A4[0] - 40 * mm

base = getSampleStyleSheet()
BODY = ParagraphStyle("body", parent=base["BodyText"], fontSize=10, leading=14.5, spaceAfter=5)
H1 = ParagraphStyle("h1", parent=base["Heading1"], fontSize=20, textColor=colors.HexColor(NAVY),
                    spaceBefore=0, spaceAfter=8)
H2 = ParagraphStyle("h2", parent=base["Heading2"], fontSize=13.5, textColor=colors.HexColor(NAVY),
                    spaceBefore=12, spaceAfter=4)
SMALL = ParagraphStyle("small", parent=BODY, fontSize=8.5, leading=11.5, textColor=colors.HexColor("#55657c"))
CELL = ParagraphStyle("cell", parent=BODY, fontSize=9, leading=12, spaceAfter=0)
CELLB = ParagraphStyle("cellb", parent=CELL, fontName="Helvetica-Bold")
BULLET = ParagraphStyle("bullet", parent=BODY, leftIndent=14, bulletIndent=3, spaceAfter=2)
CODE = ParagraphStyle("code", fontName="Courier", fontSize=8, leading=10.5,
                      backColor=colors.HexColor("#f1f3f6"), borderPadding=5, leftIndent=4, spaceAfter=8)


CSVCODE = ParagraphStyle("csvcode", parent=CODE, fontSize=5.9, leading=8)


def p(text, style=BODY):
    return Paragraph(text, style)


def bullets(*items):
    return [Paragraph(t, BULLET, bulletText="•") for t in items]


def numbered(*items):
    return [Paragraph(t, BULLET, bulletText=f"{i}.") for i, t in enumerate(items, 1)]


def box(text, kind="tip"):
    fill, edge, label = ((TIPBG, BLUE, "Tip") if kind == "tip" else (WARNBG, "#d97706", "Important"))
    cell = Paragraph(f"<b>{label}.</b> {text}", CELL)
    table = Table([[cell]], colWidths=[WIDTH])
    table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor(fill)),
        ("LINEBEFORE", (0, 0), (0, -1), 3, colors.HexColor(edge)),
        ("LEFTPADDING", (0, 0), (-1, -1), 9), ("RIGHTPADDING", (0, 0), (-1, -1), 9),
        ("TOPPADDING", (0, 0), (-1, -1), 6), ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
    ]))  # fmt: skip
    return [table, Spacer(1, 6)]


def grid(rows, widths, header=True, size=9):
    data = []
    for r, row in enumerate(rows):
        style = CELLB if header and r == 0 else CELL
        data.append([c if not isinstance(c, str) else Paragraph(c, style) for c in row])
    table = Table(data, colWidths=widths, repeatRows=1 if header else 0)
    commands = [
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("GRID", (0, 0), (-1, -1), 0.25, colors.HexColor("#c9d2de")),
        ("TOPPADDING", (0, 0), (-1, -1), 3), ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
        ("ROWBACKGROUNDS", (0, 1 if header else 0), (-1, -1), [colors.white, colors.HexColor(STRIPE)]),
    ]  # fmt: skip
    if header:
        commands += [("BACKGROUND", (0, 0), (-1, 0), colors.HexColor(NAVY))]
        for c in range(len(data[0])):
            if isinstance(rows[0][c], str):
                data[0][c] = Paragraph(f'<font color="white">{rows[0][c]}</font>', CELLB)
    table.setStyle(TableStyle(commands))
    return table


def picture(name, width=WIDTH, crop=None):
    path = IMG / name
    with Image.open(path) as im:
        if crop:
            im = im.crop(crop)
            path = Path(tempfile.gettempdir()) / ("satpass_manual_crop_" + name)
            im.save(path)
        w, h = im.size
    flow = RLImage(str(path), width=width, height=width * h / w)
    flow.hAlign = "CENTER"
    frame = Table([[flow]], colWidths=[width + 2])
    frame.setStyle(TableStyle([("BOX", (0, 0), (-1, -1), 0.6, colors.HexColor("#b9c6d8")),
                               ("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 0),
                               ("TOPPADDING", (0, 0), (-1, -1), 0), ("BOTTOMPADDING", (0, 0), (-1, -1), 0)]))  # fmt: skip
    return frame


def legend(*items):
    """Numbered list matching the red circles on a screenshot."""
    rows = [[Paragraph(f"<b>{i}</b>", ParagraphStyle("n", parent=CELL, alignment=TA_CENTER, textColor=colors.white)),
             Paragraph(text, CELL)] for i, text in enumerate(items, 1)]
    table = Table(rows, colWidths=[7 * mm, WIDTH - 9 * mm])
    commands = [("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("TOPPADDING", (0, 0), (-1, -1), 2), ("BOTTOMPADDING", (0, 0), (-1, -1), 2)]  # fmt: skip
    for i in range(len(rows)):
        commands.append(("BACKGROUND", (0, i), (0, i), colors.HexColor("#dc2626")))
        commands.append(("LINEBELOW", (0, i), (-1, i), 3, colors.white))
    table.setStyle(TableStyle(commands))
    return table


class Manual(BaseDocTemplate):
    def __init__(self, path):
        super().__init__(str(path), pagesize=A4, leftMargin=20 * mm, rightMargin=20 * mm,
                         topMargin=18 * mm, bottomMargin=20 * mm,
                         title="SatPass Planner - User Manual", author="SatPass Planner")  # fmt: skip
        frame = Frame(self.leftMargin, self.bottomMargin, self.width, self.height, id="f")
        self.addPageTemplates([
            PageTemplate("cover", [frame], onPage=lambda c, d: None),
            PageTemplate("body", [frame], onPage=self.decorate),
        ])  # fmt: skip

    def decorate(self, canvas, doc):
        canvas.saveState()
        canvas.setFont("Helvetica", 8)
        canvas.setFillColor(colors.HexColor("#8b98ab"))
        canvas.drawString(20 * mm, 10 * mm, f"SatPass Planner {__version__} - User manual")
        canvas.drawRightString(A4[0] - 20 * mm, 10 * mm, f"Page {doc.page}")
        canvas.setStrokeColor(colors.HexColor("#d5deea"))
        canvas.line(20 * mm, 14 * mm, A4[0] - 20 * mm, 14 * mm)
        canvas.restoreState()

    def afterFlowable(self, flowable):
        if isinstance(flowable, Paragraph) and flowable.style.name in ("h1", "h2"):
            text = flowable.getPlainText()
            if flowable.style.name == "h1" and text != "Contents":
                self.notify("TOCEntry", (0, text, self.page))


def cover():
    title = ParagraphStyle("title", parent=H1, fontSize=34, leading=40, textColor=colors.HexColor(NAVY))
    sub = ParagraphStyle("sub", parent=BODY, fontSize=15, leading=21, textColor=colors.HexColor("#55657c"))
    from reportlab.platypus import NextPageTemplate

    return [
        Spacer(1, 70 * mm),
        p("SatPass Planner", title),
        p("User manual", ParagraphStyle("t2", parent=title, fontSize=22, leading=28, textColor=colors.HexColor(BLUE))),
        Spacer(1, 8 * mm),
        p("Turn a TLE link and your antenna position into a ready-to-use list of satellite "
          "overpasses, saved as Excel, PDF or CSV.", sub),
        Spacer(1, 90 * mm),
        p(f"Version {__version__}  |  Windows, macOS and Linux", SMALL),
        p("https://github.com/gtpropy/satpass-planner", SMALL),
        NextPageTemplate("body"),
        PageBreak(),
    ]


def contents():
    toc = TableOfContents()
    toc.levelStyles = [
        ParagraphStyle("t0", parent=BODY, fontSize=11, leading=17, fontName="Helvetica-Bold"),
        ParagraphStyle("t1", parent=BODY, fontSize=9.5, leading=14, leftIndent=14),
    ]
    return [p("Contents", H1), toc, PageBreak()]


def story():
    s = []
    s += cover() + contents()

    # ---------------------------------------------------------------- 1
    s += [p("1. What this program does", H1),
          p("When a satellite flies over your location it rises above the horizon, climbs to a highest "
            "point and sets again. This is called a <b>pass</b> or <b>overpass</b>. SatPass Planner "
            "calculates every pass for every satellite you choose, for as many days as you like, and "
            "gives you a table you can print or open in Excel."),
          p("For each pass you get the rise time (<b>AOS</b>), highest point, set time (<b>LOS</b>), how "
            "high it gets, compass directions, distance, radio Doppler shift, whether the satellite is "
            "in sunlight, and a rating of how far you can trust the time."),
          p("You need two things:", BODY)]
    s += bullets("A <b>TLE</b> (Two-Line Element set): a few lines of numbers that describe the satellite's "
                 "orbit. The program downloads it from a web link such as CelesTrak, or reads it from a file.",
                 "The <b>latitude, longitude and altitude</b> of your ground station (your antenna or "
                 "observing spot).")
    s += [Spacer(1, 4), p("An internet connection is only needed to download TLE data. Everything else works offline.")]

    s += [p("2. Install", H1),
          p("Download the file for your system from the Releases page "
            "(https://github.com/gtpropy/satpass-planner/releases/latest). Nothing else needs to be "
            "installed. The programs are not code-signed, so your system shows a warning the first time. "
            "This is normal."),
          grid([
              ["System", "File", "How to start it"],
              ["Windows 10 / 11", "SatPassPlanner-Windows-x64.exe",
               "Double-click. If you see <i>Windows protected your PC</i>, click <b>More info</b>, then "
               "<b>Run anyway</b>."],
              ["Mac with Apple chip (M1 or newer)", "SatPassPlanner-macOS-AppleSilicon.zip",
               "Double-click the zip, drag <b>SatPass Planner</b> to Applications, open it. If it is "
               "blocked: <b>System Settings > Privacy and Security</b>, scroll down, click <b>Open "
               "Anyway</b>."],
              ["Mac with Intel chip", "SatPassPlanner-macOS-Intel.zip", "Same as above."],
              ["Linux (64-bit)", "SatPassPlanner-Linux-x64.tar.gz",
               "Extract, then run <font face='Courier'>./SatPassPlanner/SatPassPlanner</font>. For a menu "
               "entry run <font face='Courier'>./SatPassPlanner/install-linux.sh</font>."],
          ], [38 * mm, 55 * mm, WIDTH - 93 * mm]),
          Spacer(1, 6)]
    s += box("Not sure which Mac you have? Apple menu > About This Mac. It says <i>Chip: Apple M...</i> or "
             "<i>Processor: Intel</i>.")
    s += box("On Linux, if the program does not start and mentions <i>xcb</i>, install one library: "
             "<font face='Courier'>sudo apt install libxcb-cursor0</font> (Debian / Ubuntu).", "warn")
    s.append(PageBreak())

    # ---------------------------------------------------------------- Quick start
    s += [p("3. Quick start (5 minutes)", H1),
          p("The program is a wizard with four steps shown on the left. Work from top to bottom.")]
    s += numbered(
        "<b>Satellites.</b> Leave the example link in place and press <b>Load</b>. A list of satellites "
        "appears with every box ticked.",
        "Press <b>Next</b>. <b>Ground station:</b> type your latitude and longitude (or paste them into "
        "<i>Quick paste</i>) and choose your time zone.",
        "Press <b>Next</b>. <b>Period:</b> keep the defaults (today, 7 days).",
        "Press <b>Calculate passes</b>. After a few seconds the results appear.",
        "Press <b>Excel (.xlsx)</b> or <b>PDF</b>, choose where to save, done.")
    s += [Spacer(1, 4)] + box("The first time you start the program a short <b>guided tutorial</b> highlights "
                              "each control. Press <b>Show tutorial</b> (bottom left) to see it again, "
                              "<b>Esc</b> to close it, and <b>F1</b> for a help page.")
    s += [picture("tour.png", WIDTH * 0.9),
          p("The tutorial dims the window and explains one control at a time.", SMALL)]
    s.append(PageBreak())

    # ---------------------------------------------------------------- Step 1
    s += [p("4. Step 1 - Choose satellites", H1),
          p("Tell the program which satellites to track. There are three ways to supply TLE data."),
          picture("step1.png", WIDTH * 0.92), Spacer(1, 4),
          legend("<b>Link box.</b> Paste a web link, or type a NORAD number (for example <b>67001</b>) or a "
                 "launch ID (for example <b>2025-292</b>). Typing a number or ID builds the CelesTrak link for you.",
                 "<b>Load</b> downloads the data. The status line shows how many satellites were found.",
                 "<b>Open a TLE file</b> reads a saved .tle or .txt file. Use this when you have no internet.",
                 "<b>Paste TLE text</b> opens a box where you paste TLE lines copied from anywhere.",
                 "<b>Search</b> narrows a long list. <b>Tick all</b> and <b>Untick all</b> apply to what is shown.",
                 "<b>Satellite list.</b> Only ticked satellites are calculated.",
                 "<b>Details.</b> Click a satellite to see its orbit: inclination, period, height, TLE date."),
          p("Useful CelesTrak links", H2),
          grid([
              ["You want", "Paste this"],
              ["One satellite", "<font face='Courier'>67001</font>"],
              ["All satellites of one launch", "<font face='Courier'>2025-292</font>"],
              ["Amateur radio satellites",
               "<font face='Courier'>https://celestrak.org/NORAD/elements/gp.php?GROUP=amateur&amp;FORMAT=tle</font>"],
              ["Space stations",
               "<font face='Courier'>https://celestrak.org/NORAD/elements/gp.php?GROUP=stations&amp;FORMAT=tle</font>"],
              ["Weather satellites",
               "<font face='Courier'>https://celestrak.org/NORAD/elements/gp.php?GROUP=weather&amp;FORMAT=tle</font>"],
          ], [55 * mm, WIDTH - 55 * mm]), Spacer(1, 6)]
    s += box("CelesTrak only updates data every 2 hours and blocks repeated downloads of the same link. The "
             "program keeps a copy and re-uses it for 2 hours, and falls back to the saved copy if the "
             "internet is down. If you see <i>HTTP 403</i>, wait a while or use a saved file. Avoid huge groups "
             "(thousands of satellites): tick only what you need.")
    s.append(PageBreak())

    # ---------------------------------------------------------------- Step 2
    s += [p("5. Step 2 - Ground station", H1),
          p("Enter where your antenna or observing spot is. The calculation uses this position and shows "
            "all times in the time zone you choose."),
          picture("step2.png"), Spacer(1, 4),
          legend("<b>Saved stations.</b> Pick a station you saved earlier.",
                 "<b>Save this station</b> stores the current values under a name. Delete removes it.",
                 "<b>Quick paste.</b> Paste both numbers copied from a map, for example "
                 "<font face='Courier'>27.7172, 85.3240</font> or <font face='Courier'>27.7172 N, 85.3240 E</font>. "
                 "The two fields below fill in automatically.",
                 "<b>Latitude and longitude</b> in decimal degrees. North and east are positive; south and "
                 "west are negative.",
                 "<b>Altitude</b> above sea level in metres. A rough value is fine; it changes times by "
                 "well under a second.",
                 "<b>Time zone.</b> Click the box and type part of a city name, for example <i>Kath</i> or "
                 "<i>New_York</i>. Daylight saving changes are handled for you."),
          p("Finding your coordinates", H2)]
    s += bullets("<b>Google Maps:</b> right-click your spot, click the two numbers at the top of the menu "
                 "(they are copied), paste into <i>Quick paste</i>.",
                 "<b>Phone:</b> any compass or maps app shows latitude and longitude.",
                 "<b>Degrees-minutes-seconds</b> (27°42'18\"): convert to decimal first: "
                 "degrees + minutes/60 + seconds/3600.")
    s += [Spacer(1, 4)] + box("The program remembers the last station you used and starts with it next time.")
    s.append(PageBreak())

    # ---------------------------------------------------------------- Step 3
    s += [p("6. Step 3 - Period and filters", H1),
          p("Choose what time span to calculate. The defaults suit most uses."),
          picture("step3.png"), Spacer(1, 4),
          legend("<b>Start date.</b> First local day of the schedule. Click the arrow for a calendar.",
                 "<b>Length.</b> Number of days, 1 to 370.",
                 "<b>Quick buttons</b> set the length to 1 day, 1 week, 2 weeks, 1 month or 3 months.",
                 "<b>Horizon (AOS/LOS angle).</b> A pass starts and ends when the satellite crosses this angle "
                 "above the flat horizon. Use 0 for a clear horizon, 5 to 10 if hills, trees or buildings "
                 "block low angles.",
                 "<b>Only passes reaching.</b> Hides passes that never climb this high. Setting 20 removes "
                 "short, weak passes.",
                 "<b>Visible to the eye only.</b> Keeps passes where the satellite is lit by the Sun, the "
                 "sky is dark (Sun more than 6 degrees below the horizon) and the satellite gets above 10 "
                 "degrees. Small satellites may still be too faint to see.",
                 "<b>Downlink frequency.</b> Your satellite's radio frequency in MHz. Used to calculate the "
                 "Doppler shift in kHz.",
                 "<b>Pointing table.</b> Adds an Excel sheet and a CSV with azimuth and elevation every N "
                 "seconds, for antenna rotators or tracking software.",
                 "<b>Calculate passes</b> starts the work. A progress bar appears with a <b>Cancel</b> button.")]
    s += box("A period longer than about 2 weeks is possible, but TLE accuracy falls with time. See "
             "chapter 9.")
    s += box("A year with nine satellites finds about 15,000 passes and takes roughly 20 seconds to calculate. "
             "The PDF for that is large; very long periods leave the PDF detail section out and keep "
             "everything in Excel.", "warn")
    s.append(PageBreak())

    # ---------------------------------------------------------------- Step 4
    s += [p("7. Step 4 - Results", H1),
          p("Check the schedule on screen, then save it."),
          picture("step4.png", WIDTH * 0.9), Spacer(1, 4),
          legend("<b>Summary cards:</b> total overpasses, average per day, the highest pass and the next "
                 "pass from now.",
                 "<b>Satellite filter.</b> Show one satellite or all.",
                 "<b>Search box.</b> Type anything: a date (<font face='Courier'>2026-12-19</font>), "
                 "<i>Excellent</i>, a direction such as <i>NNE</i>.",
                 "<b>Pass table.</b> Click a heading to sort, click again to reverse. Colours show quality. "
                 "Scroll right for more columns; hover a heading for its meaning.",
                 "<b>Sky plot.</b> The selected pass seen from your station: centre is straight overhead, "
                 "edge is the horizon, N is up. Green dot = rise (AOS), orange = highest, red = set (LOS).",
                 "<b>Pass details.</b> Every value for the selected pass.",
                 "<b>Tabs.</b> <i>Every pass</i> or <i>Daily summary</i>.",
                 "<b>Save buttons.</b> Exports always contain <b>all</b> calculated passes, not just the "
                 "filtered rows.")]
    s += [Spacer(1, 4), p("Daily summary tab", H2),
          p("One row per day: number of overpasses, passes above 30 degrees, visible passes, first AOS, last "
            "LOS, best pass and total time in contact."),
          picture("daily.png", WIDTH * 0.8, crop=(215, 175, 1280, 440))]
    s.append(PageBreak())

    s += [p("Quality colours", H2),
          grid([["Colour", "Meaning", "Highest elevation"],
                ["Excellent", "Almost overhead. Strongest signal, longest pass.", "60 degrees or more"],
                ["Good", "Comfortable pass.", "30 to 60 degrees"],
                ["Fair", "Usable, treetops and buildings may interfere.", "10 to 30 degrees"],
                ["Poor", "Skims the horizon. Weak or blocked.", "below 10 degrees"]],
               [28 * mm, WIDTH - 66 * mm, 38 * mm]),
          Spacer(1, 6)]

    # ---------------------------------------------------------------- Saving
    s += [p("8. Saving: Excel, PDF and CSV", H1),
          p("Press a save button, choose a folder and file name (a sensible name is suggested), and press "
            "Save. A message offers <b>Open file</b> and <b>Open folder</b>. The program remembers the folder.")]
    s += [p("Excel (.xlsx)", H2),
          grid([["Sheet", "What is in it"],
                ["Schedule", "The readable one. Passes grouped under a banner for each day (<i>Monday, 14 December "
                             "2026 - 40 overpasses</i>). Prints on A4 landscape with repeating headings and page numbers."],
                ["All pass data", "Every column (see chapter 12), one row per pass, with filter arrows and a frozen "
                                  "heading. Use this to sort, filter and make your own charts. Dates and times "
                                  "are real Excel values."],
                ["Daily summary", "One row per day with counts and best pass."],
                ["Pointing table", "Only if ticked in step 3. Time, azimuth, elevation, range and Doppler every N seconds."],
                ["Satellites", "All orbit numbers from the TLE and the raw TLE lines."],
                ["Read me", "Meaning of every column, accuracy note and any warnings."]],
               [32 * mm, WIDTH - 32 * mm]),
          Spacer(1, 6)]
    s += box("If Excel shows <font face='Courier'>#####</font> in a cell, the column is too narrow. "
             "Double-click the border between column letters.")
    s += [p("PDF", H2),
          p("A print-ready report: station details, accuracy note, the daily schedule with colours, a detail "
            "table (UTC times, distance, Doppler, antenna speeds, sunlight, TLE age) and the orbit "
            "elements of each satellite. A4 landscape."),
          KeepTogether([picture("pdf_page1.png", WIDTH * 0.85, crop=(0, 0, 1684, 760)), Spacer(1, 4),
                        p("First page of a PDF report.", SMALL)])]
    s.append(PageBreak())
    s += [KeepTogether([picture("pdf_details.png", WIDTH * 0.92, crop=(0, 0, 1684, 1190)),
                        p("The detail table of the PDF.", SMALL)]),
          p("CSV", H2),
          p("Three files are available. Open them in Excel, LibreOffice, a script or any program that reads CSV."),
          grid([["Button", "Use"],
                ["CSV (simple)", "One row per pass, 9 columns, ISO 8601 times with the time-zone offset."],
                ["CSV (all columns)", f"Same {len(COLUMNS)} columns as the Excel sheet <i>All pass data</i>. Opens correctly in Excel."],
                ["Pointing CSV", "Azimuth and elevation table. Needs the pointing table ticked in step 3."]],
               [38 * mm, WIDTH - 38 * mm]),
          Spacer(1, 6),
          p("CSV (simple) looks like this:"),
          Preformatted(open(IMG / "sample_simple.csv").read().strip(), CSVCODE),
          p("A time like <font face='Courier'>2026-12-15T09:49:35+05:45</font> means 09:49:35 local, where "
            "local time is 5 hours 45 minutes ahead of UTC.")]
    s.append(PageBreak())

    # ---------------------------------------------------------------- Accuracy
    s += [p("9. How accurate are the times?", H1),
          p("The calculation uses the standard SGP4 model that satellite trackers use. Its answers were "
            "compared with an independent program (Skyfield) at four places on Earth: rise and set times "
            "agreed within 3 seconds and the highest angle within 0.1 degree."),
          p("The real limit is the TLE itself. It describes the orbit on one date and slowly goes out of date "
            "as drag and manoeuvres change the orbit. Each row has a <b>Time reliability</b> rating:"),
          grid([["Rating", "TLE age at the pass", "What to expect"],
                ["High", "up to 3 days", "Typically right to a few seconds."],
                ["Medium", "3 to 7 days", "Typically right to within 10 to 20 seconds."],
                ["Low", "7 to 14 days", "Can be off by a minute or more."],
                ["Very low - refresh TLE", "over 14 days", "Can be off by several minutes. Download a new TLE."]],
               [42 * mm, 38 * mm, WIDTH - 80 * mm]),
          Spacer(1, 6)]
    s += box("<b>Best practice:</b> download a fresh TLE on the day you plan the schedule, and again before any "
             "important pass. For a long schedule, regenerate it every week.")
    s += [p("What is not included", H2)]
    s += bullets("Elevation is geometric. Atmospheric bending (refraction) is ignored. It matters only "
                 "within about half a degree of the horizon.",
                 "Hills, trees and buildings. Raise the <b>Horizon</b> angle to allow for them.",
                 "Satellite brightness. <i>Visible to eye</i> says the geometry is right, not that the "
                 "satellite is bright enough.",
                 "Satellites that change orbit. Check the TLE date and look for news after a manoeuvre.",
                 "Newly launched objects often have temporary names such as <i>OBJECT J</i>. Confirm which "
                 "NORAD number belongs to your satellite.")
    s += [p("Warnings", H2),
          p("The program shows a yellow banner above the table and repeats it in the Excel <i>Read me</i> sheet "
            "and the PDF when: the TLE is more than 14 days from part of your period, the orbit model "
            "fails (satellite re-entered), a TLE checksum is wrong, a satellite never rises at your "
            "location, or a satellite is always above the horizon (geostationary; the 'AOS' and 'LOS' are then "
            "just the start and end of your period).")]

    # ---------------------------------------------------------------- Reading a pass
    s += [PageBreak(), p("10. Reading a pass", H1),
          p("Example: <b>OBJECT J, 21 December, AOS 10:43:19, max 10:49:17, LOS 10:55:15, max elevation 66.5, "
            "AOS azimuth 14.6, LOS azimuth 186.8.</b>"),
          picture("sky.png", WIDTH * 0.4), Spacer(1, 4)]
    s += bullets("At 10:43:19 the satellite appears just <b>east of north</b> (14.6 degrees from north) at the horizon.",
                 "It climbs for about 6 minutes and is highest at 10:49:17, 66.5 degrees up, almost overhead.",
                 "At 10:55:15 it sets in the <b>south</b> (186.8 degrees). The pass lasted 11 minutes 56 seconds.",
                 "Azimuth: 0 = north, 90 = east, 180 = south, 270 = west. Elevation: 0 = horizon, 90 = straight up.",
                 "If your antenna is fixed, point it at the AOS direction a minute early. If it tracks, use the "
                 "pointing table.")
    s.append(PageBreak())

    # ---------------------------------------------------------------- Use cases
    s += [p("11. Typical jobs", H1),
          p("Plan a month of ground-station contacts", H2),
          p("Step 1: load your satellite. Step 2: your station. Step 3: start date = first day, length = 30 "
            "days, <i>Only passes reaching</i> = 20. Save as Excel and give the <b>Schedule</b> sheet to "
            "your operators. Re-run every week with a fresh TLE."),
          p("Radio contacts with Doppler correction", H2),
          p("Enter the satellite's downlink frequency in step 3 and tick the pointing table with a "
            "10 or 30 second step. The <i>Pointing table</i> sheet gives azimuth, elevation, range and "
            "Doppler shift (kHz) for every instant; the <b>Doppler at AOS / LOS</b> columns give the extremes."),
          p("Several satellites, one antenna", H2),
          p("Tick several satellites. The column <b>Overlaps with</b> lists other satellites that are up at the "
            "same time, so you can see conflicts. Sort <b>All pass data</b> by AOS to see the order."),
          p("Naked-eye observing", H2),
          p("Tick <i>Visible to the eye only</i>. For low-orbit satellites passes are only visible shortly after "
            "sunset or before sunrise. Satellites smaller than a cubesat are usually too faint; the "
            "International Space Station is easy."),
          p("Work without internet", H2),
          p("On a computer with internet download the TLE link in a browser, save it as <i>sats.tle</i>, copy "
            "it to the other computer and use <b>Open a TLE file</b>."),
          p("Other time zones", H2),
          p("Choose any time zone in step 2. The station position and the time zone are independent: use "
            "UTC if your team works in UTC. The Excel file always also contains UTC columns.")]
    s.append(PageBreak())

    # ---------------------------------------------------------------- Column reference
    s += [p("12. Column reference", H1),
          p("These are the columns of the Excel sheet <i>All pass data</i> and the CSV (all columns). All times "
            "are in the chosen time zone unless marked UTC. The on-screen table shows the first 15.")]
    rows = [["Column", "Meaning"]] + [[f"<b>{c.title}</b>", c.help] for c in COLUMNS]
    s.append(grid(rows, [52 * mm, WIDTH - 52 * mm]))
    s.append(PageBreak())

    # ---------------------------------------------------------------- Troubleshooting
    s += [p("13. Fixing problems", H1),
          grid([
              ["What you see", "What to do"],
              ["<i>The server refused the download (HTTP 403)</i>",
               "CelesTrak blocks the same link twice within 2 hours. Wait, or use a saved TLE file."],
              ["<i>Could not download the TLE data</i>",
               "Check your internet connection and the link. A firewall may block it. As a workaround "
               "download the link in a browser and use <b>Open a TLE file</b>."],
              ["<i>No TLE data found</i>",
               "The link returned a web page or an error instead of TLE lines. Make sure it ends with "
               "<font face='Courier'>FORMAT=tle</font>, or just type a NORAD number."],
              ["Zero passes", "The period may be too short, the horizon angle too high, <i>Only passes reaching</i> "
                              "too strict, or <i>Visible to the eye only</i> ticked. Loosen the filters."],
              ["Times are an hour or more different from my watch",
               "Wrong time zone in step 2, or daylight saving. Check the time zone name."],
              ["Times are a few minutes wrong at the real pass",
               "The TLE is old. Download a new one and calculate again (chapter 9)."],
              ["The satellite is not the one I expected",
               "New launches carry temporary names. Compare the <b>NORAD ID</b> shown in step 1 with the "
               "number published by the satellite's operator."],
              ["<i>Cannot write the file</i>",
               "The file is open in Excel, or the folder is protected. Close the file or choose another folder."],
              ["<font face='Courier'>#####</font> in Excel", "Widen the column."],
              ["Mac: <i>cannot be opened because the developer cannot be verified</i>",
               "System Settings > Privacy and Security > <b>Open Anyway</b>."],
              ["Windows: <i>Windows protected your PC</i>", "<b>More info</b>, then <b>Run anyway</b>."],
              ["Linux: no window / <i>xcb</i> error", "<font face='Courier'>sudo apt install libxcb-cursor0</font>, then try again."],
              ["Calculation is slow", "Many satellites over many months. Untick satellites you do not need or "
                                      "shorten the period. Press <b>Cancel</b> to stop."],
          ], [58 * mm, WIDTH - 58 * mm]),
          Spacer(1, 6)]

    s += [p("Settings and shortcuts", H2),
          grid([
              ["Key", "Action"],
              ["F1", "Open the help page"],
              ["Esc", "Close the tutorial"],
              ["Right / Left arrow, Enter", "Next / previous tutorial step"],
              ["Click a column heading", "Sort the table"],
          ], [55 * mm, WIDTH - 55 * mm]),
          Spacer(1, 6),
          p("The program remembers your last station, filter values, TLE link, save folder and saved stations. "
            "They are stored in your user profile (the registry on Windows, a preferences file on Mac, "
            "<font face='Courier'>~/.config/SatPass</font> on Linux). Downloaded TLE copies are kept in the "
            "system cache folder and are safe to delete.")]

    # ---------------------------------------------------------------- Glossary
    s += [PageBreak(), p("14. Glossary", H1),
          grid([
              ["Term", "Meaning"],
              ["<b>AOS</b>", "Acquisition of Signal. The moment the satellite rises above your horizon angle."],
              ["<b>LOS</b>", "Loss of Signal. The moment it sets."],
              ["<b>TCA / Max elevation time</b>", "Time of closest approach: the satellite is highest and nearest."],
              ["<b>Azimuth</b>", "Compass direction, degrees clockwise from true north."],
              ["<b>Elevation</b>", "Angle above the horizon. 0 is the horizon, 90 is straight up."],
              ["<b>Range</b>", "Straight-line distance from your station to the satellite, km."],
              ["<b>Doppler shift</b>", "Radio frequency change caused by the satellite's motion. Higher while approaching, lower while receding."],
              ["<b>TLE</b>", "Two-Line Element set: standard text format describing a satellite orbit on a date."],
              ["<b>NORAD ID</b>", "Unique catalog number of a satellite."],
              ["<b>International designator</b>", "Launch year, launch number and piece letter, e.g. 2025-292J."],
              ["<b>SGP4</b>", "The mathematical model that turns a TLE into a position at any time."],
              ["<b>Sub-point</b>", "The point on Earth directly below the satellite."],
              ["<b>Sunlit</b>", "The satellite is in sunshine, not Earth's shadow (eclipse)."],
              ["<b>UTC</b>", "Coordinated Universal Time, the world reference time."],
          ], [48 * mm, WIDTH - 48 * mm]),
          Spacer(1, 10),
          p("SatPass Planner is free software under the GNU GPL v3. Orbit data are supplied by you; "
            "CelesTrak (celestrak.org) is a common source.", SMALL)]
    return s


def main():
    out = ROOT / "manual.pdf"
    doc = Manual(out)
    doc.multiBuild(story())
    print(out, out.stat().st_size // 1024, "KB")


if __name__ == "__main__":
    main()
