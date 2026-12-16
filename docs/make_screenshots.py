"""Drive the real app off screen and save annotated screenshots for the manual.

Run from the project folder:  QT_QPA_PLATFORM=offscreen python docs/make_screenshots.py
Needs pypdfium2 (pip install pypdfium2) to picture the exported PDF.
"""

import sys
import tempfile
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
OUT = Path(__file__).parent / "img"
OUT.mkdir(exist_ok=True)

from PyQt6.QtCore import QCoreApplication, QDate, QPoint, QSettings, QStandardPaths, Qt
from PyQt6.QtGui import QColor, QFont, QPainter, QPen
from PyQt6.QtWidgets import QApplication, QPushButton

QStandardPaths.setTestModeEnabled(True)  # keep the user's real settings untouched
QCoreApplication.setOrganizationName("SatPassManual")
QCoreApplication.setApplicationName("SatPassManual")
QSettings.setDefaultFormat(QSettings.Format.IniFormat)
app = QApplication([])
QSettings().clear()
QSettings().setValue("tour_seen", "true")

from satpass import export
from satpass.gui.main_window import MainWindow
from satpass.gui.style import STYLESHEET, palette
from satpass.gui.widgets import Tour
from satpass.tle import load_tle_file

app.setStyle("Fusion")
app.setPalette(palette())
app.setStyleSheet(STYLESHEET)


def pump(done=lambda: True, rounds=2000):
    for _ in range(rounds):
        app.processEvents()
        if w.job:
            w.job.wait(20)
        elif done():
            break


def button(text):
    return next(b for b in w.findChildren(QPushButton) if b.text() == text)


def shot(name, callouts=()):
    pump()
    image = w.grab()
    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    font = QFont(app.font())
    font.setBold(True)
    font.setPixelSize(14)
    painter.setFont(font)
    for number, (widget, dx, dy) in enumerate(callouts, 1):
        top_left = w.mapFromGlobal(widget.mapToGlobal(QPoint(0, 0)))
        x, y = top_left.x() + dx - 14, top_left.y() + dy - 6
        painter.setPen(QPen(QColor("white"), 2))
        painter.setBrush(QColor("#dc2626"))
        painter.drawEllipse(QPoint(x, y), 12, 12)
        painter.drawText(x - 12, y - 12, 24, 24, Qt.AlignmentFlag.AlignCenter, str(number))
    painter.end()
    image.save(str(OUT / f"{name}.png"))


w = MainWindow()
w.resize(1280, 820)
w.show()
sats = load_tle_file(ROOT / "tests" / "data" / "spnex.tle")
w.satellites.set_satellites(sats, "Downloaded fresh data.")
for i in range(w.satellites.list.count()):
    if "67001" not in w.satellites.list.item(i).text():
        w.satellites.list.item(i).setCheckState(Qt.CheckState.Unchecked)
w.satellites.list.setCurrentRow(8)
w.go(0)
shot("step1", [(w.satellites.url, 8, 4), (w.satellites.load_button, 6, 4), (button("Open a TLE file..."), 6, 4),
               (button("Paste TLE text..."), 6, 4), (w.satellites.search, 8, 4),
               (w.satellites.list, 4, 4), (w.satellites.details, 8, 8)])  # fmt: skip

w.go(1)
w.station.zone.setCurrentText("Asia/Kathmandu")
w.station.paste.setText("27.7172, 85.3240")
w.station.name.setText("Kathmandu rooftop")
shot("step2", [(w.station.saved, 8, 4), (button("Save this station"), 6, 4), (w.station.paste, 8, 4),
               (w.station.lat, 8, 4), (w.station.alt, 8, 4), (w.station.zone, 8, 4)])  # fmt: skip

w.go(2)
w.options.start.setDate(QDate(2026, 12, 15))
w.options.track.setChecked(True)
chip = button("1 week")
shot("step3", [(w.options.start, 8, 4), (w.options.days, 8, 4), (chip, 70, -2), (w.options.horizon, 8, 4),
               (w.options.peak, 8, 4), (w.options.visible, -4, 8), (w.options.mhz, 8, 4),
               (w.options.track, -4, 8), (w.forward, 6, 4)])  # fmt: skip

w.calculate()
pump(lambda: w.results.result is not None)
result = w.results.result
best = max(range(len(result.passes)), key=lambda i: result.passes[i].max_elevation if 40 < result.passes[i].max_elevation < 70 else 0)
for row in range(w.results.proxy.rowCount()):
    if w.results.proxy.mapToSource(w.results.proxy.index(row, 0)).row() == best:
        w.results.table.selectRow(row)
        w.results._show_pass(w.results.proxy.index(row, 0))
w.results.table.scrollTo(w.results.proxy.index(w.results.table.currentIndex().row(), 0))
r = w.results
shot("step4", [(r.total, 8, 4), (r.which, 8, 4), (r.search, 8, 4), (r.table, 4, 4), (r.sky, 20, 20),
               (r.info, 4, 4), (r.tabs.tabBar(), 4, 4), (r.export_bar, 0, 14)])  # fmt: skip
r.sky.grab().save(str(OUT / "sky.png"))
r.tabs.setCurrentIndex(1)
shot("daily")
r.tabs.setCurrentIndex(0)

w.go(0)
w.start_tour()
tour = w.findChild(Tour)
tour.show_step(2)
shot("tour")
tour.finish()
pump()

tmp = Path(tempfile.mkdtemp())
export.export_pdf(result, tmp / "sample.pdf")
export.export_csv_simple(result, tmp / "simple.csv")
(OUT / "sample_simple.csv").write_text("".join(open(tmp / "simple.csv").readlines()[:4]))

import pypdfium2

pdf = pypdfium2.PdfDocument(tmp / "sample.pdf")
pdf[0].render(scale=2).to_pil().save(OUT / "pdf_page1.png")
for i in range(len(pdf)):
    if "Pass details" in pdf[i].get_textpage().get_text_range():
        pdf[i].render(scale=2).to_pil().save(OUT / "pdf_details.png")
        break
print("done", len(result.passes), "passes;", len(list(OUT.glob("*.png"))), "images")
