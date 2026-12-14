"""The four wizard pages."""

from __future__ import annotations

import re
from datetime import datetime
from zoneinfo import ZoneInfo, available_timezones

import numpy as np
from PyQt6.QtCore import QDate, QSettings, QSortFilterProxyModel, Qt, QTimeZone, pyqtSignal
from PyQt6.QtGui import QColor, QStandardItem, QStandardItemModel
from PyQt6.QtWidgets import (
    QAbstractItemView, QCheckBox, QComboBox, QCompleter, QDateEdit, QDoubleSpinBox, QFormLayout,
    QGroupBox, QHBoxLayout, QHeaderView, QInputDialog, QLabel, QLineEdit,
    QListWidget, QListWidgetItem, QPushButton, QSpinBox, QSplitter, QTableView, QTabWidget,
    QTextBrowser, QVBoxLayout, QWidget,
)  # fmt: skip

from ..orbit import GroundStation, look
from ..passes import MAX_DAYS, Options, Result
from ..report import COLUMNS, context, daily_summary, duration_text, schedule_columns, text_value
from ..tle import Satellite
from .widgets import Card, SkyPlot

EXAMPLE_URL = "https://celestrak.org/NORAD/elements/gp.php?INTDES=2025-292&FORMAT=tle"
SORT_ROLE = Qt.ItemDataRole.UserRole + 1
NORAD_ROLE = Qt.ItemDataRole.UserRole + 2
QUALITY_COLOR = {"Excellent": "#c6efce", "Good": "#e2f0d9", "Fair": "#fff2cc", "Poor": "#fce4d6"}


def _label(text: str, name: str = "", wrap: bool = True) -> QLabel:
    label = QLabel(text)
    label.setWordWrap(wrap)
    if name:
        label.setObjectName(name)
    return label


class PassFilter(QSortFilterProxyModel):
    """Filter rows by satellite (drop-down) and by any text (search box) together."""

    def __init__(self):
        super().__init__()
        self.norad = None
        self.text = ""

    def set_filter(self, norad: str | None, text: str):
        self.norad, self.text = norad, text.strip().lower()
        self.invalidate()

    def filterAcceptsRow(self, row, parent):
        model = self.sourceModel()
        first = model.index(row, 0, parent)
        if self.norad and first.data(NORAD_ROLE) != self.norad:
            return False
        if not self.text:
            return True
        return any(self.text in str(model.index(row, c, parent).data()).lower()
                   for c in range(model.columnCount()))


class Page(QWidget):
    def __init__(self, title: str, subtitle: str):
        super().__init__()
        self.body = QVBoxLayout(self)
        self.body.setContentsMargins(24, 18, 24, 8)
        self.body.setSpacing(10)
        self.body.addWidget(_label(title, "title"))
        self.body.addWidget(_label(subtitle, "subtitle"))


class SatellitePage(Page):
    load_url = pyqtSignal(str)
    load_file = pyqtSignal()
    paste_text = pyqtSignal()
    changed = pyqtSignal()

    def __init__(self):
        super().__init__("1. Choose satellites",
                         "Paste a TLE web link, or just type a NORAD number or launch ID, then press Load.")
        row = QHBoxLayout()
        self.url = QLineEdit(QSettings().value("source", EXAMPLE_URL))
        self.url.setPlaceholderText("https://celestrak.org/...   or   67001   or   2025-292")
        self.url.setClearButtonEnabled(True)
        self.load_button = QPushButton("Load")
        self.load_button.setObjectName("primary")
        self.load_button.clicked.connect(lambda: self.load_url.emit(self.url.text()))
        self.url.returnPressed.connect(self.load_button.click)
        row.addWidget(self.url, 1)
        row.addWidget(self.load_button)
        self.body.addLayout(row)

        row = QHBoxLayout()
        open_file = QPushButton("Open a TLE file...")
        open_file.clicked.connect(self.load_file)
        paste = QPushButton("Paste TLE text...")
        paste.clicked.connect(self.paste_text)
        row.addWidget(open_file)
        row.addWidget(paste)
        row.addStretch()
        self.status = _label("No satellites loaded yet.", "subtitle", wrap=False)
        row.addWidget(self.status)
        self.body.addLayout(row)

        split = QSplitter()
        left = QWidget()
        column = QVBoxLayout(left)
        column.setContentsMargins(0, 0, 0, 0)
        row = QHBoxLayout()
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search by name or number")
        self.search.textChanged.connect(self._filter)
        everything, nothing = QPushButton("Tick all"), QPushButton("Untick all")
        everything.clicked.connect(lambda: self._tick_all(True))
        nothing.clicked.connect(lambda: self._tick_all(False))
        row.addWidget(self.search, 1)
        row.addWidget(everything)
        row.addWidget(nothing)
        column.addLayout(row)
        self.list = QListWidget()
        self.list.setAlternatingRowColors(True)
        self.list.itemChanged.connect(lambda _: self._update_status())
        self.list.currentRowChanged.connect(self._show_details)
        column.addWidget(self.list)
        self.details = QTextBrowser()
        self.details.setPlaceholderText("Click a satellite to see its orbit.")
        split.addWidget(left)
        split.addWidget(self.details)
        split.setSizes([520, 380])
        self.body.addWidget(split, 1)
        self.note = ""
        self.satellites: list[Satellite] = []

    def set_satellites(self, satellites: list[Satellite], note: str):
        self.satellites, self.note = satellites, note
        self.search.clear()
        self.list.blockSignals(True)
        self.list.clear()
        for sat in satellites:
            item = QListWidgetItem(f"{sat.name}   (NORAD {sat.norad})")
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            item.setCheckState(Qt.CheckState.Checked)
            self.list.addItem(item)
        self.list.blockSignals(False)
        self.list.setCurrentRow(0)
        self._update_status()

    def selected(self) -> list[Satellite]:
        return [s for i, s in enumerate(self.satellites)
                if self.list.item(i).checkState() == Qt.CheckState.Checked]

    def _tick_all(self, on: bool):
        state = Qt.CheckState.Checked if on else Qt.CheckState.Unchecked
        for i in range(self.list.count()):
            if not self.list.item(i).isHidden():
                self.list.item(i).setCheckState(state)

    def _filter(self, text: str):
        for i in range(self.list.count()):
            self.list.item(i).setHidden(text.lower() not in self.list.item(i).text().lower())

    def _update_status(self):
        self.status.setText(f"{len(self.selected())} of {len(self.satellites)} ticked.  {self.note}")
        self.changed.emit()

    def _show_details(self, row: int):
        if not 0 <= row < len(self.satellites):
            self.details.clear()
            return
        data = self.satellites[row].elements()
        rows = "".join(
            f"<tr><td style='padding:2px 12px 2px 0;color:#66758c'>{k}</td><td><b>{v}</b></td></tr>"
            for k, v in data.items()
            if not k.startswith("TLE line") and k != "Satellite"
        )
        name = self.satellites[row].name.replace("&", "&amp;").replace("<", "&lt;")
        self.details.setHtml(f"<h3>{name}</h3><table>{rows}</table>")


class StationPage(Page):
    changed = pyqtSignal()

    def __init__(self):
        super().__init__("2. Where is your ground station?",
                         "Enter the position of your antenna. Times in the results use the time zone below.")
        settings = QSettings()

        saved = QGroupBox("Saved stations")
        row = QHBoxLayout(saved)
        self.saved = QComboBox()
        self.saved.activated.connect(self._apply_saved)
        save, delete = QPushButton("Save this station"), QPushButton("Delete")
        save.clicked.connect(self._save)
        delete.clicked.connect(self._delete)
        row.addWidget(self.saved, 1)
        row.addWidget(save)
        row.addWidget(delete)
        self.body.addWidget(saved)

        box = QGroupBox("Position")
        form = QFormLayout(box)
        self.paste = QLineEdit()
        self.paste.setPlaceholderText("Optional: paste both numbers here, e.g. 27.7172, 85.3240")
        self.paste.textChanged.connect(self._parse_paste)
        form.addRow("Quick paste", self.paste)
        self.name = QLineEdit()
        form.addRow("Station name", self.name)
        self.lat = self._spin(-90, 90, 5, "°  (north +, south -)")
        self.lon = self._spin(-180, 180, 5, "°  (east +, west -)")
        self.alt = self._spin(-500, 9000, 0, " m above sea level")
        form.addRow("Latitude", self.lat)
        form.addRow("Longitude", self.lon)
        form.addRow("Altitude", self.alt)
        self.zone = QComboBox()
        self.zone.setEditable(True)
        self.zone.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        self.zones = sorted(available_timezones() - {"localtime", "Factory"})
        self.zone.addItems(self.zones)
        completer = self.zone.completer()
        completer.setCompletionMode(QCompleter.CompletionMode.PopupCompletion)
        completer.setFilterMode(Qt.MatchFlag.MatchContains)
        form.addRow("Time zone", self.zone)
        self.body.addWidget(box)
        self.body.addWidget(_label(
            "Tip: in Google Maps, right-click your location and click the numbers to copy them, "
            "then paste into 'Quick paste'. Type part of a city name to find a time zone.", "hint"))
        self.body.addStretch()

        system = bytes(QTimeZone.systemTimeZoneId()).decode() or "UTC"
        self._set(
            settings.value("station/name", "My ground station"),
            float(settings.value("station/lat", 27.7172)),
            float(settings.value("station/lon", 85.3240)),
            float(settings.value("station/alt", 1400)),
            settings.value("station/zone", system),
        )
        self._reload_saved()

    @staticmethod
    def _spin(low, high, decimals, suffix) -> QDoubleSpinBox:
        spin = QDoubleSpinBox()
        spin.setRange(low, high)
        spin.setDecimals(decimals)
        spin.setSuffix(suffix)
        return spin

    def _set(self, name, lat, lon, alt, zone):
        self.name.setText(name)
        self.lat.setValue(lat)
        self.lon.setValue(lon)
        self.alt.setValue(alt)
        self.zone.setCurrentText(zone if zone in self.zones else "UTC")

    def _parse_paste(self, text: str):
        found = re.fullmatch(
            r"\s*\(?\s*(-?\d+(?:\.\d+)?)\s*°?\s*([NSns])?\s*[,; ]\s*(-?\d+(?:\.\d+)?)\s*°?\s*([EWew])?\s*\)?\s*",
            text)
        if not found:
            return
        lat, ns, lon, ew = found.groups()
        lat = -abs(float(lat)) if ns and ns.upper() == "S" else float(lat)
        lon = -abs(float(lon)) if ew and ew.upper() == "W" else float(lon)
        if -90 <= lat <= 90 and -180 <= lon <= 180:
            self.lat.setValue(lat)
            self.lon.setValue(lon)

    def station(self) -> GroundStation:
        return GroundStation(self.lat.value(), self.lon.value(), self.alt.value(),
                             self.name.text().strip() or "Ground station")

    def timezone(self) -> ZoneInfo:
        name = self.zone.currentText().strip()
        if name not in self.zones:
            raise ValueError(f"'{name}' is not a time zone. Pick one from the list.")
        return ZoneInfo(name)

    def remember(self):
        settings = QSettings()
        for key, value in (("name", self.name.text()), ("lat", self.lat.value()),
                           ("lon", self.lon.value()), ("alt", self.alt.value()),
                           ("zone", self.zone.currentText())):
            settings.setValue(f"station/{key}", value)

    def _stations(self) -> dict:
        return dict(QSettings().value("stations", {}) or {})

    def _reload_saved(self):
        self.saved.clear()
        self.saved.addItem("Choose a saved station...")
        self.saved.addItems(sorted(self._stations()))

    def _apply_saved(self, index: int):
        data = self._stations().get(self.saved.itemText(index))
        if data:
            self._set(self.saved.itemText(index), float(data[0]), float(data[1]), float(data[2]), data[3])

    def _save(self):
        name, ok = QInputDialog.getText(self, "Save station", "Name:", text=self.name.text())
        if ok and name.strip():
            stations = self._stations()
            stations[name.strip()] = [self.lat.value(), self.lon.value(), self.alt.value(),
                                      self.zone.currentText()]
            QSettings().setValue("stations", stations)
            self.name.setText(name.strip())
            self._reload_saved()
            self.saved.setCurrentText(name.strip())

    def _delete(self):
        stations = self._stations()
        if stations.pop(self.saved.currentText(), None) is not None:
            QSettings().setValue("stations", stations)
            self._reload_saved()


class OptionsPage(Page):
    def __init__(self):
        super().__init__("3. What period do you need?",
                         "The defaults are fine for most people. Press 'Calculate passes' when ready.")
        settings = QSettings()
        columns = QHBoxLayout()

        box = QGroupBox("Period")
        form = QFormLayout(box)
        self.start = QDateEdit(QDate.currentDate())
        self.start.setCalendarPopup(True)
        self.start.setDisplayFormat("yyyy-MM-dd (ddd)")
        form.addRow("Start date", self.start)
        self.days = QSpinBox()
        self.days.setRange(1, MAX_DAYS)
        self.days.setValue(int(settings.value("days", 7)))
        self.days.setSuffix(" days")
        form.addRow("Length", self.days)
        quick = QHBoxLayout()
        for label, days in (("1 day", 1), ("1 week", 7), ("2 weeks", 14), ("1 month", 30), ("3 months", 90)):
            button = QPushButton(label)
            button.setObjectName("chip")
            button.clicked.connect(lambda _=False, d=days: self.days.setValue(d))
            quick.addWidget(button)
        form.addRow(quick)
        columns.addWidget(box, 1)

        box = QGroupBox("Filters")
        form = QFormLayout(box)
        self.horizon = self._spin(-5, 80, float(settings.value("horizon", 0)), "°")
        self.horizon.setToolTip("AOS and LOS are when the satellite crosses this angle. Raise it if hills or buildings block your horizon.")
        form.addRow("Horizon (AOS/LOS angle)", self.horizon)
        self.peak = self._spin(0, 89, float(settings.value("peak", 0)), "°")
        self.peak.setToolTip("Hide low passes that never climb this high.")
        form.addRow("Only passes reaching", self.peak)
        self.visible = QCheckBox("Visible to the eye only")
        form.addRow(self.visible)
        columns.addWidget(box, 1)
        self.body.addLayout(columns)

        box = QGroupBox("Radio and antenna (optional)")
        form = QFormLayout(box)
        self.mhz = self._spin(1, 100000, float(settings.value("mhz", 437.0)), " MHz")
        self.mhz.setDecimals(3)
        form.addRow("Downlink frequency (for Doppler)", self.mhz)
        row = QHBoxLayout()
        self.track = QCheckBox("Add a pointing table: azimuth and elevation every")
        self.step = QSpinBox()
        self.step.setRange(1, 600)
        self.step.setValue(int(settings.value("step", 30)))
        self.step.setSuffix(" s")
        self.step.setEnabled(False)
        self.track.toggled.connect(self.step.setEnabled)
        self.track.setChecked(settings.value("track", "false") == "true")
        row.addWidget(self.track)
        row.addWidget(self.step)
        row.addStretch()
        form.addRow(row)
        self.body.addWidget(box)
        self.body.addWidget(_label(
            "TLE data gets less accurate with age. Predictions within a few days are good to seconds; "
            "weeks ahead they can be off by minutes. Every row is marked with a reliability rating.",
            "hint"))
        self.body.addStretch()

    @staticmethod
    def _spin(low, high, value, suffix) -> QDoubleSpinBox:
        spin = QDoubleSpinBox()
        spin.setRange(low, high)
        spin.setDecimals(1)
        spin.setValue(value)
        spin.setSuffix(suffix)
        return spin

    def options(self) -> Options:
        d = self.start.date()
        return Options(
            start_date=datetime(d.year(), d.month(), d.day()).date(),
            days=self.days.value(),
            min_elevation=self.horizon.value(),
            min_max_elevation=self.peak.value(),
            visible_only=self.visible.isChecked(),
            downlink_mhz=self.mhz.value(),
            track_step=self.step.value() if self.track.isChecked() else 0,
        )

    def remember(self):
        settings = QSettings()
        for key, value in (("days", self.days.value()), ("horizon", self.horizon.value()),
                           ("peak", self.peak.value()), ("mhz", self.mhz.value()),
                           ("step", self.step.value()),
                           ("track", "true" if self.track.isChecked() else "false")):
            settings.setValue(key, value)


class ResultsPage(Page):
    export = pyqtSignal(str)

    def __init__(self):
        super().__init__("4. Your overpass schedule",
                         "Click a row to see the pass in the sky. Click a column heading to sort.")
        self.result: Result | None = None

        cards = QHBoxLayout()
        self.total, self.average, self.best, self.next_pass = (
            Card("Total overpasses"), Card("Average per day"), Card("Highest pass"), Card("Next pass"))
        for card in (self.total, self.average, self.best, self.next_pass):
            cards.addWidget(card)
        self.body.addLayout(cards)

        self.warning = _label("", "warning")
        self.warning.hide()
        self.body.addWidget(self.warning)

        row = QHBoxLayout()
        self.which = QComboBox()
        self.which.currentIndexChanged.connect(self._apply_filter)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Filter, e.g. 2026-12-15 or Excellent")
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self._apply_filter)
        row.addWidget(self.which)
        row.addWidget(self.search, 1)
        self.body.addLayout(row)

        self.tabs = QTabWidget()
        split = QSplitter()
        self.model = QStandardItemModel()
        self.proxy = PassFilter()
        self.proxy.setSourceModel(self.model)
        self.proxy.setSortRole(SORT_ROLE)
        self.table = self._table(self.proxy)
        self.table.selectionModel().currentRowChanged.connect(lambda current, _: self._show_pass(current))
        split.addWidget(self.table)
        side = QWidget()
        column = QVBoxLayout(side)
        column.setContentsMargins(0, 0, 0, 0)
        self.sky = SkyPlot()
        self.info = QTextBrowser()
        column.addWidget(self.sky, 3)
        column.addWidget(self.info, 2)
        split.addWidget(side)
        split.setStretchFactor(0, 1)
        split.setSizes([700, 270])
        self.tabs.addTab(split, "Every pass")
        self.daily_model = QStandardItemModel()
        self.tabs.addTab(self._table(self.daily_model), "Daily summary")
        self.body.addWidget(self.tabs, 1)

        self.export_bar = QWidget()
        row = QHBoxLayout(self.export_bar)
        row.setContentsMargins(0, 0, 0, 0)
        row.addWidget(_label("Save all results:", wrap=False))
        for text, kind, name in (("Excel (.xlsx)", "xlsx", "primary"), ("PDF", "pdf", "primary"),
                                 ("CSV (simple)", "csv", ""), ("CSV (all columns)", "csv_full", ""),
                                 ("Pointing CSV", "csv_track", "")):
            button = QPushButton(text)
            button.setObjectName(name)
            button.clicked.connect(lambda _=False, k=kind: self.export.emit(k))
            row.addWidget(button)
        row.addStretch()
        self.body.addWidget(self.export_bar)

    @staticmethod
    def _table(model) -> QTableView:
        table = QTableView()
        table.setModel(model)
        table.setAlternatingRowColors(True)
        table.setSortingEnabled(isinstance(model, QSortFilterProxyModel))
        table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        table.verticalHeader().hide()
        table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        return table

    def show_result(self, result: Result):
        self.result = result
        ctx = context(result)
        short = {"Pass # of day": "#", "Max elevation time": "Max at", "Duration (m:ss)": "Length",
                 "Max elevation (deg)": "Max °", "AOS azimuth (deg)": "AOS az", "AOS dir": "From",
                 "LOS azimuth (deg)": "LOS az", "LOS dir": "To", "Visible to eye": "Visible",
                 "Time reliability": "Reliability"}  # fmt: skip
        columns = schedule_columns()
        self.model.clear()
        self.model.setHorizontalHeaderLabels([short.get(c.title, c.title) for c in columns])
        for c, column in enumerate(columns):
            self.model.horizontalHeaderItem(c).setToolTip(column.help)
        for index, p in enumerate(result.passes):
            row = []
            for column in columns:
                item = QStandardItem(text_value(column, p, ctx))
                value = column.value(p, ctx)
                if column.kind in ("time", "datetime", "date"):
                    value = item.text()
                if column.title == "Duration (m:ss)":
                    value = p.duration
                item.setData(value, SORT_ROLE)
                item.setData(index, Qt.ItemDataRole.UserRole)
                item.setData(p.norad, NORAD_ROLE)
                item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                if column.title == "Quality":
                    item.setBackground(QColor(QUALITY_COLOR[p.quality]))
                row.append(item)
            self.model.appendRow(row)
        self.table.sortByColumn(-1, Qt.SortOrder.AscendingOrder)
        self.table.resizeColumnsToContents()

        self.daily_model.clear()
        self.daily_model.setHorizontalHeaderLabels(
            ["Date", "Day", "Overpasses", "Passes ≥ 30°", "Visible", "First AOS", "Last LOS",
             "Best °", "Best pass", "Total contact"])
        for d in daily_summary(result):
            cells = [d["date"].isoformat(), d["day"], d["passes"], d["good"], d["visible"],
                     f"{d['first_aos']:%H:%M:%S}" if d["first_aos"] else "-",
                     f"{d['last_los']:%H:%M:%S}" if d["last_los"] else "-",
                     "-" if d["best_elevation"] is None else f"{d['best_elevation']:.1f}",
                     d["best_pass"], duration_text(d["contact"])]
            items = [QStandardItem(str(v)) for v in cells]
            for item in items:
                item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            self.daily_model.appendRow(items)
        self.tabs.widget(1).resizeColumnsToContents()

        self.which.blockSignals(True)
        self.which.clear()
        self.which.addItem("All satellites", None)
        for name, norad in sorted({(p.satellite, p.norad) for p in result.passes}):
            self.which.addItem(f"{name} ({norad})", norad)
        self.which.blockSignals(False)
        self.search.clear()
        self._apply_filter()

        self.total.value.setText(str(len(result.passes)))
        self.average.value.setText(f"{len(result.passes) / result.options.days:.1f}")
        best = max(result.passes, key=lambda p: p.max_elevation, default=None)
        self.best.value.setText(f"{best.max_elevation:.0f}° on {best.tca:%d %b %H:%M}" if best else "-")
        upcoming = next((p for p in result.passes if p.los > datetime.now(p.los.tzinfo)), None)
        self.next_pass.value.setText(f"{upcoming.aos:%d %b %H:%M}" if upcoming else "-")

        self.warning.setVisible(bool(result.warnings))
        more = f"  (+{len(result.warnings) - 2} more in the export)" if len(result.warnings) > 2 else ""
        self.warning.setText("\n".join(result.warnings[:2]) + more)

        self.sky.clear()
        self.info.clear()
        if self.proxy.rowCount():
            self.table.selectRow(0)
            self._show_pass(self.proxy.index(0, 0))
        else:
            self.info.setText("No passes match. Try a longer period or lower the elevation filters.")

    def _apply_filter(self):
        self.proxy.set_filter(self.which.currentData(), self.search.text())

    def _show_pass(self, proxy_index):
        if not proxy_index.isValid() or not self.result:
            return
        p = self.result.passes[self.proxy.mapToSource(proxy_index).siblingAtColumn(0).data(Qt.ItemDataRole.UserRole)]
        sat = next((s for s in self.result.satellites if s.norad == p.norad and s.name == p.satellite), None)
        if sat:
            times = np.linspace(p.aos.timestamp(), p.los.timestamp(), 120)
            view = look(sat.satrec, self.result.station, times)
            self.sky.set_track(view.azimuth, view.elevation)
        ctx = context(self.result)
        skip = {"Date", "Day", "Satellite"}
        rows = "".join(
            f"<tr><td style='padding:1px 10px 1px 0;color:#66758c'>{c.title}</td>"
            f"<td><b>{text_value(c, p, ctx) or '-'}</b></td></tr>"
            for c in COLUMNS if c.title not in skip)
        name = p.satellite.replace("&", "&amp;").replace("<", "&lt;")
        self.info.setHtml(f"<h3>{name} - {p.aos:%a %d %b}</h3><table>{rows}</table>")
