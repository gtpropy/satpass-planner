"""One light theme on every platform (independent of the OS dark mode)."""

from PyQt6.QtGui import QColor, QPalette

NAVY = "#1f3a5f"
ACCENT = "#2563eb"

STYLESHEET = f"""
QWidget {{ font-size: 13px; }}
#sidebar {{ background: {NAVY}; }}
#sidebar QLabel {{ color: white; }}
#brand {{ font-size: 19px; font-weight: 700; padding: 6px 4px 14px 4px; }}
#sidebar QPushButton {{
    color: #dbe6f5; background: transparent; border: none; border-radius: 8px;
    padding: 11px 12px; text-align: left; font-size: 14px;
}}
#sidebar QPushButton:hover {{ background: #2c4d7a; }}
#sidebar QPushButton:checked {{ background: {ACCENT}; color: white; font-weight: 600; }}
#sidebar QPushButton:disabled {{ color: #6f84a3; background: transparent; }}
#title {{ font-size: 22px; font-weight: 700; color: {NAVY}; }}
#subtitle {{ color: #55657c; }}
#hint {{ color: #55657c; background: #eaf1fc; border-radius: 8px; padding: 10px; }}
#warning {{ color: #8a5200; background: #fff4d6; border-radius: 8px; padding: 8px 10px; }}
#card {{ background: white; border: 1px solid #d5deea; border-radius: 10px; }}
#cardValue {{ font-size: 20px; font-weight: 700; color: {NAVY}; }}
#cardLabel {{ color: #66758c; font-size: 12px; }}
QGroupBox {{
    background: white; border: 1px solid #d5deea; border-radius: 10px;
    margin-top: 18px; padding: 14px 12px 12px 12px; font-weight: 600;
}}
QGroupBox::title {{ subcontrol-origin: margin; left: 10px; top: 2px; color: {NAVY}; }}
QPushButton {{
    background: white; border: 1px solid #b9c6d8; border-radius: 7px; padding: 7px 14px;
}}
QPushButton:hover {{ border-color: {ACCENT}; }}
QPushButton:disabled {{ color: #9aa7b8; background: #eef1f5; }}
QPushButton#primary {{ background: {ACCENT}; color: white; border: none; font-weight: 600; padding: 9px 22px; }}
QPushButton#primary:hover {{ background: #1d4fd1; }}
QPushButton#primary:disabled {{ background: #a9bdea; }}
QLineEdit, QPlainTextEdit {{
    background: white; border: 1px solid #b9c6d8; border-radius: 7px; padding: 6px;
    selection-background-color: {ACCENT};
}}
QDoubleSpinBox, QSpinBox, QDateEdit, QComboBox {{ min-height: 28px; }}
QPushButton#chip {{ padding: 5px 6px; font-size: 12px; }}
QLineEdit:focus {{
    border: 2px solid {ACCENT}; padding: 5px;
}}
QListWidget, QTableView, QTextBrowser {{
    background: white; border: 1px solid #d5deea; border-radius: 8px;
    alternate-background-color: #f4f7fb;
}}
QHeaderView::section {{
    background: {NAVY}; color: white; border: none; border-right: 1px solid #3b5a85;
    padding: 6px 4px; font-weight: 600;
}}
QProgressBar {{ border: 1px solid #b9c6d8; border-radius: 7px; text-align: center; background: white; }}
QProgressBar::chunk {{ background: #7aa2f7; border-radius: 6px; }}
#bubble {{ background: white; border: 2px solid {ACCENT}; border-radius: 12px; }}
#bubbleTitle {{ font-size: 16px; font-weight: 700; color: {NAVY}; }}
"""


def palette() -> QPalette:
    pal = QPalette()
    for role, color in {
        QPalette.ColorRole.Window: "#f3f6fa",
        QPalette.ColorRole.WindowText: "#1b2533",
        QPalette.ColorRole.Base: "#ffffff",
        QPalette.ColorRole.AlternateBase: "#f4f7fb",
        QPalette.ColorRole.Text: "#1b2533",
        QPalette.ColorRole.Button: "#ffffff",
        QPalette.ColorRole.ButtonText: "#1b2533",
        QPalette.ColorRole.Highlight: ACCENT,
        QPalette.ColorRole.HighlightedText: "#ffffff",
        QPalette.ColorRole.ToolTipBase: "#ffffff",
        QPalette.ColorRole.ToolTipText: "#1b2533",
        QPalette.ColorRole.PlaceholderText: "#8b98ab",
    }.items():
        pal.setColor(role, QColor(color))
    return pal
