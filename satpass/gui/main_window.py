"""Main window: sidebar, wizard navigation, background work and exports."""

from __future__ import annotations

import re
from pathlib import Path

from PyQt6.QtCore import QSettings, QStandardPaths, Qt, QThread, QTimer, QUrl, pyqtSignal
from PyQt6.QtGui import QDesktopServices, QKeySequence, QShortcut
from PyQt6.QtWidgets import (
    QDialog, QDialogButtonBox, QFileDialog, QFrame, QHBoxLayout, QLabel, QMainWindow,
    QMessageBox, QPlainTextEdit, QProgressBar, QPushButton, QStackedWidget, QTextBrowser,
    QVBoxLayout, QWidget,
)  # fmt: skip

from .. import APP_NAME, __version__
from .. import export as exporters
from ..passes import Cancelled, predict
from ..tle import TLEError, fetch_tle, load_tle_file, parse_tle
from .help_text import HELP_HTML
from .pages import OptionsPage, ResultsPage, SatellitePage, StationPage
from .widgets import Tour, TourStep

EXPORTS = {
    # kind: (writer, file name suffix, extension, dialog filter)
    "xlsx": (exporters.export_excel, "", "xlsx", "Excel workbook (*.xlsx)"),
    "pdf": (exporters.export_pdf, "", "pdf", "PDF document (*.pdf)"),
    "csv": (exporters.export_csv_simple, "", "csv", "CSV file (*.csv)"),
    "csv_full": (exporters.export_csv_full, "_all_columns", "csv", "CSV file (*.csv)"),
    "csv_track": (exporters.export_csv_track, "_pointing", "csv", "CSV file (*.csv)"),
}


class Job(QThread):
    """Run a function off the GUI thread so the window stays responsive."""

    done = pyqtSignal(object)
    failed = pyqtSignal(str)
    progress = pyqtSignal(int, str)

    def __init__(self, work, parent):
        super().__init__(parent)
        self.work = work
        self.last = -1

    def report(self, fraction: float, text: str):
        percent = int(fraction * 100)
        if percent != self.last:
            self.last = percent
            self.progress.emit(percent, text)

    def run(self):
        try:
            self.done.emit(self.work(self))
        except Cancelled:
            self.failed.emit("")
        except (TLEError, ValueError, exporters.ExportError) as exc:
            self.failed.emit(str(exc))
        except PermissionError:
            self.failed.emit("Cannot write the file. Close it if it is open in another program, "
                             "or choose another folder.")
        except Exception as exc:  # anything else must still reach the user
            self.failed.emit(f"Unexpected error: {type(exc).__name__}: {exc}")


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle(f"{APP_NAME} {__version__}")
        self.setMinimumSize(1040, 680)
        self.resize(1280, 820)
        self.job: Job | None = None

        root = QWidget()
        outer = QHBoxLayout(root)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        self.setCentralWidget(root)

        self.sidebar = QFrame()
        self.sidebar.setObjectName("sidebar")
        self.sidebar.setFixedWidth(215)
        side = QVBoxLayout(self.sidebar)
        brand = QLabel("SatPass Planner")
        brand.setObjectName("brand")
        side.addWidget(brand)
        self.nav: list[QPushButton] = []
        for i, text in enumerate(("1  Satellites", "2  Ground station", "3  Period and filters", "4  Results")):
            button = QPushButton(text)
            button.setCheckable(True)
            button.clicked.connect(lambda _=False, n=i: self.go(n))
            side.addWidget(button)
            self.nav.append(button)
        side.addStretch()
        self.tour_button = QPushButton("Show tutorial")
        self.tour_button.clicked.connect(self.start_tour)
        help_button = QPushButton("Help  (F1)")
        help_button.clicked.connect(self.show_help)
        side.addWidget(self.tour_button)
        side.addWidget(help_button)
        outer.addWidget(self.sidebar)

        right = QVBoxLayout()
        right.setContentsMargins(0, 0, 0, 0)
        outer.addLayout(right, 1)
        self.satellites = SatellitePage()
        self.station = StationPage()
        self.options = OptionsPage()
        self.results = ResultsPage()
        self.stack = QStackedWidget()
        for page in (self.satellites, self.station, self.options, self.results):
            self.stack.addWidget(page)
        right.addWidget(self.stack, 1)

        bar = QHBoxLayout()
        bar.setContentsMargins(24, 4, 24, 14)
        self.back = QPushButton("Back")
        self.back.clicked.connect(lambda: self.go(self.stack.currentIndex() - 1))
        self.progress = QProgressBar()
        self.progress.hide()
        self.progress_text = QLabel()
        self.cancel = QPushButton("Cancel")
        self.cancel.hide()
        self.cancel.clicked.connect(lambda: self.job and self.job.requestInterruption())
        self.forward = QPushButton("Next")
        self.forward.setObjectName("primary")
        self.forward.clicked.connect(self._forward)
        bar.addWidget(self.back)
        bar.addWidget(self.progress_text)
        bar.addWidget(self.progress, 1)
        bar.addWidget(self.cancel)
        bar.addStretch()
        bar.addWidget(self.forward)
        right.addLayout(bar)

        self.satellites.load_url.connect(self.load_url)
        self.satellites.load_file.connect(self.load_file)
        self.satellites.paste_text.connect(self.paste_tle)
        self.satellites.changed.connect(self._update_buttons)
        self.results.export.connect(self.export)
        QShortcut(QKeySequence.StandardKey.HelpContents, self, self.show_help)

        self.go(0)
        if QSettings().value("tour_seen", "false") != "true":
            QTimer.singleShot(400, self.start_tour)

    # ---- navigation

    def go(self, index: int):
        if index == 3 and self.results.result is None:
            index = self.stack.currentIndex()
        self.stack.setCurrentIndex(index)
        self._update_buttons()

    def _update_buttons(self):
        index = self.stack.currentIndex()
        busy = self.job is not None
        for i, button in enumerate(self.nav):
            button.setChecked(i == index)
            button.setEnabled(not busy and (i < 3 or self.results.result is not None))
        self.back.setEnabled(index > 0 and not busy)
        self.forward.setText({2: "Calculate passes", 3: "Recalculate"}.get(index, "Next"))
        self.forward.setEnabled(not busy and bool(self.satellites.selected()))
        self.satellites.load_button.setEnabled(not busy)

    def _forward(self):
        index = self.stack.currentIndex()
        if index == 1:
            try:
                self.station.station()
                self.station.timezone()
            except ValueError as exc:
                self.error(str(exc))
                return
        if index < 2:
            self.go(index + 1)
        else:
            self.calculate()

    # ---- background work

    def _start(self, work, done, message: str, cancellable: bool = False):
        if self.job:
            return
        self.job = job = Job(work, self)
        self.progress.setRange(0, 100 if cancellable else 0)
        self.progress.setValue(0)
        self.progress.show()
        self.progress_text.setText(message)
        self.cancel.setVisible(cancellable)
        job.progress.connect(lambda percent, text: (self.progress.setValue(percent),
                                                    self.progress_text.setText(text)))

        def finish(handler, payload):
            self.job = None
            self.progress.hide()
            self.cancel.hide()
            self.progress_text.clear()
            job.wait()
            job.deleteLater()
            handler(payload)
            self._update_buttons()

        job.done.connect(lambda payload: finish(done, payload))
        job.failed.connect(lambda text: finish(lambda t: t and self.error(t), text))
        self._update_buttons()
        job.start()

    def error(self, text: str):
        QMessageBox.warning(self, APP_NAME, text)

    # ---- loading TLEs

    def _cache_dir(self) -> Path | None:
        path = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.CacheLocation)
        return Path(path) if path else None

    def load_url(self, source: str):
        def done(payload):
            QSettings().setValue("source", source)
            self.satellites.set_satellites(*payload)

        cache = self._cache_dir()
        self._start(lambda _: fetch_tle(source, cache), done, "Downloading TLE data...")

    def load_file(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "Open a TLE file", str(Path.home()), "TLE files (*.tle *.txt *.3le);;All files (*)")
        if not path:
            return
        try:
            self.satellites.set_satellites(load_tle_file(path), f"Loaded from {Path(path).name}.")
        except TLEError as exc:
            self.error(str(exc))

    def paste_tle(self):
        dialog = QDialog(self)
        dialog.setWindowTitle("Paste TLE text")
        dialog.resize(640, 340)
        layout = QVBoxLayout(dialog)
        layout.addWidget(QLabel("Paste one or more TLE sets (name line optional, then lines 1 and 2):"))
        box = QPlainTextEdit()
        box.setStyleSheet("font-family: Menlo, Consolas, 'DejaVu Sans Mono', monospace;")
        box.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        layout.addWidget(box)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        layout.addWidget(buttons)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            try:
                self.satellites.set_satellites(parse_tle(box.toPlainText()), "Loaded from pasted text.")
            except TLEError as exc:
                self.error(str(exc))

    # ---- calculating and exporting

    def calculate(self):
        satellites = self.satellites.selected()
        if not satellites:
            self.error("Tick at least one satellite in step 1.")
            return
        try:
            station, zone = self.station.station(), self.station.timezone()
            options = self.options.options()
        except ValueError as exc:
            self.error(str(exc))
            return
        self.station.remember()
        self.options.remember()

        def work(job):
            return predict(satellites, station, options, zone, job.report, job.isInterruptionRequested)

        def done(result):
            self.results.show_result(result)
            self.go(3)

        self._start(work, done, "Calculating...", cancellable=True)

    def export(self, kind: str):
        result = self.results.result
        if result is None:
            return
        writer, suffix, extension, pattern = EXPORTS[kind]
        station = re.sub(r"[^A-Za-z0-9]+", "_", result.station.name).strip("_") or "station"
        name = f"passes_{station}_{result.options.start_date}_{result.options.days}d{suffix}.{extension}"
        documents = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.DocumentsLocation)
        folder = QSettings().value("folder", documents or str(Path.home()))
        path, _ = QFileDialog.getSaveFileName(self, "Save", str(Path(folder) / name), pattern)
        if not path:
            return
        if not path.lower().endswith("." + extension):
            path += "." + extension

        def done(_):
            QSettings().setValue("folder", str(Path(path).parent))
            box = QMessageBox(QMessageBox.Icon.Information, APP_NAME, f"Saved:\n{path}", parent=self)
            open_file = box.addButton("Open file", QMessageBox.ButtonRole.AcceptRole)
            open_folder = box.addButton("Open folder", QMessageBox.ButtonRole.ActionRole)
            box.addButton(QMessageBox.StandardButton.Close)
            box.exec()
            if box.clickedButton() in (open_file, open_folder):
                target = path if box.clickedButton() is open_file else str(Path(path).parent)
                QDesktopServices.openUrl(QUrl.fromLocalFile(target))

        self._start(lambda _: writer(result, path), done, "Saving...")

    # ---- help

    def show_help(self):
        dialog = QDialog(self)
        dialog.setWindowTitle("Help")
        dialog.resize(700, 620)
        layout = QVBoxLayout(dialog)
        browser = QTextBrowser()
        browser.setOpenExternalLinks(True)
        browser.setHtml(HELP_HTML)
        layout.addWidget(browser)
        close = QPushButton("Close")
        close.clicked.connect(dialog.accept)
        layout.addWidget(close, alignment=Qt.AlignmentFlag.AlignRight)
        dialog.exec()

    def start_tour(self):
        if self.job or self.findChild(Tour):
            return
        QSettings().setValue("tour_seen", "true")
        here = self.stack.currentIndex()

        def page(index):
            return lambda: (self.stack.setCurrentIndex(index), self._update_buttons())

        def results():
            # Shown even before a calculation so the tutorial can explain it.
            self.stack.setCurrentIndex(3)
            self._update_buttons()

        steps = [
            TourStep("Welcome!",
                     "This tool tells you when satellites pass over your ground station, and saves "
                     "that schedule as Excel, PDF or CSV.\n\nThere are 4 steps. Use Next, or press Esc "
                     "to close at any time.", lambda: None, page(0)),
            TourStep("The four steps",
                     "Work from top to bottom. You can click back to any step to change something.",
                     lambda: self.sidebar, page(0)),
            TourStep("1. Paste a TLE link",
                     "A CelesTrak link is already filled in. You can also type just a NORAD number "
                     "(67001) or a launch ID (2025-292). Then press Load.",
                     lambda: self.satellites.url, page(0)),
            TourStep("1. Tick your satellites",
                     "Every satellite found appears here. Untick the ones you do not want. Click one "
                     "to see all its orbit numbers.", lambda: self.satellites.list, page(0)),
            TourStep("2. Your ground station",
                     "Enter latitude, longitude, altitude and time zone. 'Quick paste' accepts "
                     "coordinates copied from a map. Save the station to reuse it.",
                     lambda: self.station.lat.parentWidget(), page(1)),
            TourStep("3. Period and filters",
                     "Choose the start date and how many days. The filters and radio options are "
                     "optional - the defaults work.", lambda: self.options.days.parentWidget(), page(2)),
            TourStep("Calculate",
                     "Press this button on step 3 to build the schedule.",
                     lambda: self.forward, page(2)),
            TourStep("4. Results",
                     "Every pass with AOS, LOS, maximum elevation and direction. Click a row to see "
                     "its path across the sky.", lambda: self.results.tabs, results),
            TourStep("Save your schedule",
                     "Excel gives you the most detail. PDF is ready to print. That's it!",
                     lambda: self.results.export_bar, results),
        ]  # fmt: skip
        tour = Tour(self, steps)
        tour.finished.connect(lambda: self.go(here))
        tour.start()

    def closeEvent(self, event):
        if self.job:
            self.job.requestInterruption()
            self.job.wait()  # destroying a running thread would crash
        super().closeEvent(event)
