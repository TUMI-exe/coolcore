"""CoolCore visual identity: palette, gradients, typography and global stylesheet."""
from __future__ import annotations

import logging

from PySide6.QtGui import QColor, QFont, QFontDatabase, QLinearGradient

from ..paths import resource_path

log = logging.getLogger(__name__)

BG = "#101010"
BG2 = "#171717"
BG3 = "#1F1F1F"        # hover / input fill (lighter step of the same neutral)
TEXT = "#FFFFFF"
TEXT2 = "#777777"
TEXT3 = "#A0A0A0"      # secondary text on dark that needs a bit more contrast
LINE = "rgba(255,255,255,0.06)"

CYAN = ("#08B8D4", "#1879C4")      # CPU usage
CORAL = ("#FF5145", "#FF9800")     # CPU temperature
PINK = ("#F33478", "#C94BCB")      # RAM
TURQ = ("#08C9B5", "#25D36B")      # GPU
LIME = ("#D9ED15", "#59D348")      # battery / efficiency / primary action

OK = "#59D348"
WARN = "#FF9800"
CRIT = "#FF5145"
ACCENT = "#08B8D4"

MODE_GRADIENTS = {"smart": CYAN, "cooling": TURQ, "performance": CORAL, "battery": LIME}

DISPLAY = "Inter Display"
BODY = "Inter"


def load_fonts() -> None:
    global DISPLAY, BODY
    families = set()
    folder = resource_path("fonts")
    for f in sorted(folder.glob("*.ttf")):
        fid = QFontDatabase.addApplicationFont(str(f))
        if fid >= 0:
            families.update(QFontDatabase.applicationFontFamilies(fid))
    if "Inter Display" not in families:
        DISPLAY = "Inter" if "Inter" in families else "Segoe UI Variable Display"
    if "Inter" not in families:
        BODY = "Segoe UI Variable Text"
    log.debug("Loaded font families: %s", families)


def font(size: float, weight=QFont.Normal, display=False, spacing: float = 0.0) -> QFont:
    f = QFont(DISPLAY if display else BODY)
    f.setPixelSize(int(size))
    f.setWeight(weight)
    f.setHintingPreference(QFont.PreferNoHinting)
    if spacing:
        f.setLetterSpacing(QFont.PercentageSpacing, 100 + spacing)
    return f


def gradient(rect, colors, horizontal=True) -> QLinearGradient:
    g = QLinearGradient(rect.topLeft(), rect.topRight() if horizontal else rect.bottomLeft())
    g.setColorAt(0.0, QColor(colors[0]))
    g.setColorAt(1.0, QColor(colors[1]))
    return g


def status_color(value, warn, crit) -> str:
    if value is None:
        return TEXT2
    if value >= crit:
        return CRIT
    if value >= warn:
        return WARN
    return OK


def qss() -> str:
    return f"""
* {{
    font-family: "{BODY}";
    color: {TEXT};
    outline: 0;
}}
QMainWindow, QWidget#Root, QStackedWidget, QScrollArea, QScrollArea > QWidget > QWidget {{
    background: {BG};
}}
QWidget#Sidebar {{ background: {BG}; }}
QLabel {{ background: transparent; }}
QLabel[role="muted"] {{ color: {TEXT2}; font-size: 13px; }}
QLabel[role="muted2"] {{ color: {TEXT3}; font-size: 13px; }}
QLabel[role="section"] {{ color: {TEXT}; font-family: "{DISPLAY}"; font-size: 20px; font-weight: 700; }}
QLabel[role="h1"] {{ font-family: "{DISPLAY}"; font-size: 40px; font-weight: 800; letter-spacing: -1px; }}
QFrame[card="true"] {{ background: {BG2}; border-radius: 28px; border: none; }}

QPushButton {{
    background: {BG2}; color: {TEXT}; border: none; border-radius: 22px;
    padding: 12px 22px; font-size: 14px; font-weight: 600;
}}
QPushButton:hover {{ background: {BG3}; }}
QPushButton:disabled {{ color: {TEXT2}; }}
QPushButton[kind="primary"] {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 {LIME[0]}, stop:1 {LIME[1]});
    color: {BG}; font-family: "{DISPLAY}"; font-weight: 700; font-size: 16px;
    padding: 16px 32px; border-radius: 28px;
}}
QPushButton[kind="primary"]:hover {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #E4F53A, stop:1 #6BDD5B);
}}
QPushButton[kind="primary"]:disabled {{ background: {BG3}; color: {TEXT2}; }}
QPushButton[kind="cyan"] {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 {CYAN[0]}, stop:1 {CYAN[1]});
    color: {TEXT};
}}
QPushButton[kind="danger"] {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 {CORAL[0]}, stop:1 {CORAL[1]});
    color: {TEXT};
}}
QPushButton[kind="cyan"]:disabled, QPushButton[kind="danger"]:disabled {{
    background: {BG2}; color: {TEXT2};
}}
QPushButton[kind="ghost"] {{ background: transparent; color: {TEXT3}; }}
QPushButton[kind="ghost"]:hover {{ background: {BG2}; color: {TEXT}; }}
QPushButton[kind="small"] {{ padding: 8px 16px; border-radius: 17px; font-size: 13px; background: {BG3}; }}
QPushButton[kind="small"]:hover {{ background: #2A2A2A; }}

QLineEdit, QSpinBox, QComboBox {{
    background: {BG3}; border: none; border-radius: 18px; padding: 9px 16px;
    font-size: 14px; selection-background-color: {CYAN[1]};
}}
QSpinBox::up-button, QSpinBox::down-button {{ width: 0; border: none; }}
QComboBox::drop-down {{ border: none; width: 26px; }}
QComboBox QAbstractItemView {{
    background: {BG2}; border: none; border-radius: 12px; padding: 6px;
    selection-background-color: {BG3};
}}

QTableView, QListWidget, QTreeWidget {{
    background: transparent; border: none; gridline-color: transparent;
    selection-background-color: {BG3}; selection-color: {TEXT}; font-size: 13px;
    alternate-background-color: transparent;
}}
QTableView::item, QListWidget::item {{ padding: 6px 8px; border: none; }}
QTableView::item:selected, QListWidget::item:selected {{ background: {BG3}; border-radius: 12px; }}
QHeaderView {{ background: transparent; }}
QHeaderView::section {{
    background: transparent; color: {TEXT2}; border: none; padding: 10px 8px;
    font-size: 12px; font-weight: 600; text-transform: uppercase;
}}
QTableCornerButton::section {{ background: transparent; border: none; }}

QScrollBar:vertical {{ background: transparent; width: 10px; margin: 4px; }}
QScrollBar::handle:vertical {{ background: #2A2A2A; border-radius: 3px; min-height: 40px; }}
QScrollBar::handle:vertical:hover {{ background: #3A3A3A; }}
QScrollBar:horizontal {{ background: transparent; height: 10px; margin: 4px; }}
QScrollBar::handle:horizontal {{ background: #2A2A2A; border-radius: 3px; min-width: 40px; }}
QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}

QToolTip {{ background: {BG2}; color: {TEXT}; border: none; padding: 8px 12px; border-radius: 10px; }}
QMenu {{ background: {BG2}; border: none; border-radius: 14px; padding: 8px; }}
QMenu::item {{ padding: 8px 22px; border-radius: 10px; }}
QMenu::item:selected {{ background: {BG3}; }}
QMenu::separator {{ height: 1px; background: {LINE}; margin: 6px 10px; }}
QMessageBox, QDialog {{ background: {BG2}; }}
QMessageBox QLabel {{ font-size: 14px; }}
QCheckBox {{ font-size: 13px; spacing: 10px; }}
QCheckBox::indicator {{ width: 18px; height: 18px; border-radius: 9px; background: {BG3}; }}
QCheckBox::indicator:checked {{ background: {LIME[1]}; }}
"""
