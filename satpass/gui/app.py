"""Application start-up."""

from __future__ import annotations

import sys
import tempfile
import traceback
from datetime import date
from pathlib import Path
from zoneinfo import ZoneInfo

from PyQt6.QtCore import QCoreApplication
from PyQt6.QtGui import QGuiApplication, QIcon
from PyQt6.QtWidgets import QApplication, QMessageBox

from .. import APP_NAME, __version__, export
from ..orbit import GroundStation
from ..passes import Options, predict
from ..tle import parse_tle
from .main_window import MainWindow
from .style import STYLESHEET, palette

SELFTEST_TLE = """ISS (ZARYA)
1 25544U 98067A   24001.50000000  .00016717  00000+0  30000-3 0  9995
2 25544  51.6416 247.4627 0006703 130.5360 325.0288 15.49815000 12340
"""


def resource(name: str) -> Path:
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parents[2]))
    return base / "assets" / name


def selftest() -> int:
    """Used by the build pipeline to prove a packaged program really works."""
    try:
        app = QApplication.instance() or QApplication(sys.argv)
        app.setStyle("Fusion")
        result = predict(parse_tle(SELFTEST_TLE), GroundStation(27.7, 85.3),
                         Options(date(2024, 1, 1), 3, track_step=60), ZoneInfo("Asia/Kathmandu"))
        assert result.passes, "no passes found"
        with tempfile.TemporaryDirectory() as folder:
            for writer, name in ((export.export_excel, "a.xlsx"), (export.export_pdf, "a.pdf"),
                                 (export.export_csv_simple, "a.csv"), (export.export_csv_full, "b.csv"),
                                 (export.export_csv_track, "c.csv")):  # fmt: skip
                writer(result, Path(folder) / name)
                assert (Path(folder) / name).stat().st_size > 100, name
        import certifi

        assert Path(certifi.where()).exists(), "certificates missing"
        MainWindow().close()
        print(f"Self test OK: {len(result.passes)} passes, all exports written.")
        return 0
    except Exception:
        traceback.print_exc()
        return 1


def main() -> int:
    QCoreApplication.setOrganizationName("SatPass")
    QCoreApplication.setApplicationName(APP_NAME)
    QCoreApplication.setApplicationVersion(__version__)
    if "--selftest" in sys.argv:
        return selftest()

    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    app.setPalette(palette())
    app.setStyleSheet(STYLESHEET)
    QGuiApplication.setDesktopFileName("satpass-planner")
    if resource("icon.png").exists():
        app.setWindowIcon(QIcon(str(resource("icon.png"))))

    def crash(kind, value, tb):
        traceback.print_exception(kind, value, tb)
        QMessageBox.critical(None, APP_NAME, f"Something went wrong:\n{kind.__name__}: {value}")

    sys.excepthook = crash
    window = MainWindow()
    window.show()
    return app.exec()
