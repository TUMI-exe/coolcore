from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QBrush, QColor, QFont, QIcon, QPainter, QPixmap
from PySide6.QtWidgets import (QAbstractButton, QButtonGroup, QHBoxLayout, QMainWindow,
                               QPushButton, QStackedWidget, QVBoxLayout, QWidget)

from .. import APP_NAME, DEVELOPER
from . import icons, theme
from .pages.dashboard import DashboardPage
from .pages.history import HistoryPage
from .pages.optimiser import OptimiserPage
from .pages.processes import ProcessesPage
from .pages.protected import ProtectedPage
from .pages.recovery import RecoveryPage
from .pages.safetest import SafeTestPage
from .pages.settings import SettingsPage
from .pages.startup import StartupPage
from .pages.temperature import TemperaturePage
from .widgets import label

NAV = [
    ("dashboard", "Dashboard", "dashboard", DashboardPage),
    ("safetest", "Safe Test Mode", "shield_lock", SafeTestPage),
    ("optimiser", "Smart Optimiser", "optimiser", OptimiserPage),
    ("processes", "Process Manager", "processes", ProcessesPage),
    ("temperature", "Temperature Monitor", "temperature", TemperaturePage),
    ("startup", "Startup Manager", "startup", StartupPage),
    ("protected", "Protected Apps", "protected", ProtectedPage),
    ("history", "Performance History", "history", HistoryPage),
    ("recovery", "Recovery", "restore", RecoveryPage),
    ("settings", "Settings", "settings", SettingsPage),
]


def make_logo_pixmap(size: int, colors=theme.CYAN, dpr: float = 2.0) -> QPixmap:
    pm = QPixmap(int(size * dpr), int(size * dpr))
    pm.fill(Qt.transparent)
    pm.setDevicePixelRatio(dpr)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    r = QRectF(0, 0, size, size)
    p.setPen(Qt.NoPen)
    p.setBrush(QBrush(theme.gradient(r, colors)))
    p.drawEllipse(r)
    pad = size * 0.24
    icons.paint(p, "snow", r.adjusted(pad, pad, -pad, -pad), "#FFFFFF", 2.4)
    p.end()
    return pm


def make_app_icon(colors=theme.CYAN) -> QIcon:
    ic = QIcon()
    for s in (16, 20, 24, 32, 48, 64, 128, 256):
        ic.addPixmap(make_logo_pixmap(s, colors, dpr=1.0))
    return ic


class Logo(QWidget):
    def __init__(self):
        super().__init__()
        self.setFixedHeight(56)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.drawPixmap(QPointF(8, 8), make_logo_pixmap(40))
        p.setPen(QColor("#FFFFFF"))
        f = theme.font(24, QFont.ExtraBold, display=True)
        f.setLetterSpacing(QFont.AbsoluteSpacing, -0.6)
        p.setFont(f)
        p.drawText(QPointF(60, 37), APP_NAME)
        p.end()


class NavButton(QAbstractButton):
    def __init__(self, text, icon_name):
        super().__init__()
        self.setText(text)
        self.icon_name = icon_name
        self.setCheckable(True)
        self.setCursor(Qt.PointingHandCursor)
        self.setFixedHeight(44)

    def sizeHint(self):
        return QSize(220, 44)

    def enterEvent(self, e):
        self.update()
        super().enterEvent(e)

    def leaveEvent(self, e):
        self.update()
        super().leaveEvent(e)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect())
        on = self.isChecked()
        if on or self.underMouse():
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(theme.BG2 if on else "#141414"))
            p.drawRoundedRect(r, 22, 22)
        circ = QRectF(5, 5, 34, 34)
        if on:
            p.setPen(Qt.NoPen)
            p.setBrush(QBrush(theme.gradient(circ, theme.CYAN)))
            p.drawEllipse(circ)
        icons.paint(p, self.icon_name, circ.adjusted(9, 9, -9, -9),
                    "#FFFFFF" if on else theme.TEXT2)
        p.setPen(QColor("#FFFFFF" if on else theme.TEXT3))
        p.setFont(theme.font(14, QFont.DemiBold if on else QFont.Medium))
        p.drawText(QRectF(54, 0, r.width() - 60, r.height()), Qt.AlignVCenter | Qt.AlignLeft,
                   self.text())
        p.end()


class MainWindow(QMainWindow):
    visibility_changed = Signal(bool)
    close_requested = Signal()

    def __init__(self, ctx):
        super().__init__()
        self.ctx = ctx
        self.setWindowTitle(f"{APP_NAME}")
        self.setWindowIcon(make_app_icon())
        self.resize(1360, 880)
        self.setMinimumSize(1000, 680)

        root = QWidget()
        root.setObjectName("Root")
        h = QHBoxLayout(root)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(0)

        side = QWidget()
        side.setObjectName("Sidebar")
        side.setFixedWidth(256)
        sv = QVBoxLayout(side)
        sv.setContentsMargins(18, 24, 18, 22)
        sv.setSpacing(6)
        sv.addWidget(Logo())
        sv.addSpacing(16)
        self.group = QButtonGroup(self)
        self.buttons = {}
        for key, text, icon_name, _cls in NAV:
            b = NavButton(text, icon_name)
            b.clicked.connect(lambda _=False, k=key: self.navigate(k))
            self.group.addButton(b)
            sv.addWidget(b)
            self.buttons[key] = b
        sv.addStretch(1)
        self.stop_btn = QPushButton("STOP && RESTORE")
        self.stop_btn.setProperty("kind", "danger")
        self.stop_btn.setCursor(Qt.PointingHandCursor)
        self.stop_btn.setMinimumHeight(48)
        self.stop_btn.setToolTip("Stop automatic optimisation and restore everything CoolCore changed")
        self.stop_btn.setStyleSheet("font-family: '%s'; font-weight: 800; font-size: 14px; "
                                    "border-radius: 24px;" % theme.DISPLAY)
        self.stop_btn.clicked.connect(ctx.stop_and_restore)
        sv.addWidget(self.stop_btn)
        sv.addSpacing(12)
        dev = label(f"Developed by {DEVELOPER}", color=theme.TEXT2)
        dev.setFont(theme.font(12, QFont.Medium))
        dev.setAlignment(Qt.AlignLeft)
        dev.setContentsMargins(12, 0, 0, 0)
        sv.addWidget(dev)
        h.addWidget(side)

        self.stack = QStackedWidget()
        h.addWidget(self.stack, 1)
        self.setCentralWidget(root)

        # Pages are created on first use to keep memory low.
        self.pages = {}
        self.current = None
        self.navigate("dashboard")

    def page(self, key):
        if key not in self.pages:
            cls = dict((k, c) for k, _t, _i, c in NAV)[key]
            page = cls(self.ctx)
            self.pages[key] = page
            self.stack.addWidget(page)
        return self.pages[key]

    def rebuild_page(self, key):
        if key not in self.pages:
            return
        cls = dict((k, c) for k, _t, _i, c in NAV)[key]
        old = self.pages[key]
        idx = self.stack.indexOf(old)
        new = cls(self.ctx)
        self.stack.insertWidget(idx, new)
        self.pages[key] = new
        if self.current == key:
            self.stack.setCurrentWidget(new)
            new.on_show()
        self.stack.removeWidget(old)
        old.deleteLater()

    def navigate(self, key):
        if self.current and self.current in self.pages:
            self.pages[self.current].on_hide()
        self.current = key
        self.buttons[key].setChecked(True)
        page = self.page(key)
        self.stack.setCurrentWidget(page)
        self.ctx.monitor.need_processes("ui", page.needs_processes and self.is_shown())
        page.on_show()
        if self.ctx.engine.last_snapshot is not None:
            page.render(self.ctx.engine.last_snapshot)

    def is_shown(self) -> bool:
        return self.isVisible() and not self.isMinimized()

    def current_page(self):
        return self.pages.get(self.current)

    def on_snapshot(self, snap):
        for page in self.pages.values():
            page.ingest(snap)
        if self.is_shown():
            page = self.current_page()
            if page is not None:
                page.render(snap)

    def _vis(self):
        shown = self.is_shown()
        self.visibility_changed.emit(shown)
        page = self.current_page()
        self.ctx.monitor.need_processes("ui", bool(page and page.needs_processes and shown))

    def showEvent(self, e):
        super().showEvent(e)
        self._vis()
        if self.ctx.engine.last_snapshot is not None and self.current_page():
            self.current_page().render(self.ctx.engine.last_snapshot)

    def hideEvent(self, e):
        super().hideEvent(e)
        self._vis()

    def changeEvent(self, e):
        super().changeEvent(e)
        if e.type() == e.Type.WindowStateChange:
            self._vis()

    def closeEvent(self, e):
        e.ignore()
        self.close_requested.emit()
