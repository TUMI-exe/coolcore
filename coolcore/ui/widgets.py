"""Reusable, lightweight custom-painted widgets.

All animations are short QVariantAnimations that only run while the widget is
visible; hidden widgets just store the new value (no repaint, no timers).
"""
from __future__ import annotations

import math
import time
from collections import deque

from PySide6.QtCore import (Property, QEasingCurve, QPointF, QPropertyAnimation, QRectF, QSize,
                            Qt, QVariantAnimation, Signal)
from PySide6.QtGui import (QBrush, QColor, QFont, QFontMetrics, QLinearGradient, QPainter,
                           QPainterPath, QPen)
from PySide6.QtWidgets import (QAbstractButton, QFrame, QHBoxLayout, QLabel, QSizePolicy,
                               QVBoxLayout, QWidget)

from . import icons, theme


def _qc(c, a=None) -> QColor:
    q = QColor(c)
    if a is not None:
        q.setAlphaF(a)
    return q


class Card(QFrame):
    def __init__(self, parent=None, margins=24, spacing=14):
        super().__init__(parent)
        self.setProperty("card", True)
        self.lay = QVBoxLayout(self)
        self.lay.setContentsMargins(margins, margins, margins, margins)
        self.lay.setSpacing(spacing)


def label(text="", role=None, size=None, weight=None, display=False, wrap=False, color=None):
    lab = QLabel(text)
    if role:
        lab.setProperty("role", role)
    if size:
        lab.setFont(theme.font(size, weight or QFont.Normal, display=display))
    if color:
        lab.setStyleSheet(f"color: {color};")
    lab.setWordWrap(wrap)
    return lab


def section_header(title: str, subtitle: str = "") -> QWidget:
    w = QWidget()
    lay = QVBoxLayout(w)
    lay.setContentsMargins(0, 0, 0, 0)
    lay.setSpacing(6)
    t = label(title, size=44, weight=QFont.ExtraBold, display=True)
    t.setStyleSheet("letter-spacing: -1px;")
    lay.addWidget(t)
    if subtitle:
        s = label(subtitle, role="muted", wrap=True)
        s.setFont(theme.font(15))
        s.setStyleSheet(f"color: {theme.TEXT2};")
        lay.addWidget(s)
    return w


# ---------------------------------------------------------------------------
class GradientPill(QWidget):
    """Large pill-shaped gradient metric: circular icon, big value, small label.

    ``level`` (0-1) is shown as the brightly lit part of the capsule; the rest
    is gently dimmed, so the pill doubles as a gauge."""

    def __init__(self, title: str, colors, icon_name: str, parent=None, compact=False):
        super().__init__(parent)
        self.title = title
        self.colors = colors
        self.icon_name = icon_name
        self.value_text = "—"
        self.unit = ""
        self.sub_text = ""
        self.status_text = ""
        self._level = 0.0
        self._target = None
        self.compact = compact
        self.setMinimumHeight(96 if compact else 124)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.setFixedHeight(96 if compact else 124)
        self._anim = QVariantAnimation(self)
        self._anim.setDuration(450)
        self._anim.setEasingCurve(QEasingCurve.OutCubic)
        self._anim.valueChanged.connect(self._on_anim)

    def sizeHint(self):
        return QSize(300, self.height())

    def _on_anim(self, v):
        self._level = float(v)
        self.update()

    def set_data(self, value_text: str, level: float | None, sub_text: str = "",
                 status_text: str = "", unit: str = ""):
        changed = (value_text, sub_text, status_text, unit) != (
            self.value_text, self.sub_text, self.status_text, self.unit)
        self.value_text, self.sub_text, self.status_text, self.unit = (
            value_text, sub_text, status_text, unit)
        target = max(0.0, min(1.0, level)) if level is not None else None
        self._target = target
        if target is None:
            target = 1.0
        if self.isVisible() and abs(target - self._level) > 0.002:
            self._anim.stop()
            self._anim.setStartValue(self._level)
            self._anim.setEndValue(target)
            self._anim.start()
        else:
            self._level = target
            if changed and self.isVisible():
                self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect())
        radius = r.height() / 2
        path = QPainterPath()
        path.addRoundedRect(r, radius, radius)
        p.fillPath(path, QBrush(theme.gradient(r, self.colors)))
        # dim the unfilled part of the capsule (gauge effect)
        if self._target is not None and self._level < 0.999:
            p.save()
            p.setClipPath(path)
            x = r.left() + r.width() * self._level
            p.fillRect(QRectF(x, r.top(), r.right() - x, r.height()), _qc("#000000", 0.28))
            p.restore()
        h = r.height()
        d = h - (36 if not self.compact else 28)
        circ = QRectF(r.left() + (h - d) / 2, r.top() + (h - d) / 2, d, d)
        p.setPen(Qt.NoPen)
        p.setBrush(_qc("#FFFFFF", 0.22))
        p.drawEllipse(circ)
        isz = d * 0.46
        icons.paint(p, self.icon_name, QRectF(circ.center().x() - isz / 2,
                                              circ.center().y() - isz / 2, isz, isz))
        tx = circ.right() + 18
        vsize = 40 if not self.compact else 30
        vf = theme.font(vsize, QFont.Bold, display=True)
        vf.setLetterSpacing(QFont.AbsoluteSpacing, -0.8)
        uf = theme.font(vsize * 0.5, QFont.DemiBold, display=True)
        lf = theme.font(13 if not self.compact else 12, QFont.Medium)
        fm_v = QFontMetrics(vf)
        block_h = fm_v.ascent() + 6 + QFontMetrics(lf).height()
        top = r.center().y() - block_h / 2
        p.setPen(_qc("#FFFFFF"))
        p.setFont(vf)
        base = top + fm_v.ascent()
        p.drawText(QPointF(tx, base), self.value_text)
        if self.unit:
            p.setFont(uf)
            p.drawText(QPointF(tx + fm_v.horizontalAdvance(self.value_text) + 3, base), self.unit)
        p.setFont(lf)
        p.setPen(_qc("#FFFFFF", 0.85))
        text = self.title if not self.sub_text else f"{self.title} · {self.sub_text}"
        avail = r.right() - tx - radius * 0.6
        text = QFontMetrics(lf).elidedText(text, Qt.ElideRight, int(avail))
        p.drawText(QPointF(tx, base + 8 + QFontMetrics(lf).ascent()), text)
        if self.status_text:
            sf = theme.font(12, QFont.DemiBold)
            fm = QFontMetrics(sf)
            w = fm.horizontalAdvance(self.status_text) + 24
            chip = QRectF(r.right() - w - radius * 0.55, r.top() + 16, w, 26)
            p.setBrush(_qc("#000000", 0.22))
            p.setPen(Qt.NoPen)
            p.drawRoundedRect(chip, 13, 13)
            p.setPen(_qc("#FFFFFF"))
            p.setFont(sf)
            p.drawText(chip, Qt.AlignCenter, self.status_text)
        p.end()


# ---------------------------------------------------------------------------
class StatTile(QFrame):
    """Borderless dark tile: small icon + grey label + big white value."""

    def __init__(self, title: str, icon_name: str, accent=theme.CYAN, parent=None):
        super().__init__(parent)
        self.setProperty("card", True)
        self.setMinimumHeight(112)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(22, 18, 22, 18)
        lay.setSpacing(6)
        top = QHBoxLayout()
        top.setSpacing(10)
        self.icon = QLabel()
        self.icon.setPixmap(icons.pixmap(icon_name, 18, accent[0]))
        top.addWidget(self.icon)
        self.title = label(title, color=theme.TEXT2)
        self.title.setFont(theme.font(13, QFont.Medium))
        top.addWidget(self.title, 1)
        lay.addLayout(top)
        self.value = label("—")
        self.value.setFont(theme.font(26, QFont.Bold, display=True))
        lay.addWidget(self.value)
        self.sub = label("", color=theme.TEXT2)
        self.sub.setFont(theme.font(12))
        lay.addWidget(self.sub)

    def set(self, value: str, sub: str = "", color: str | None = None):
        if self.value.text() != value:
            self.value.setText(value)
        if self.sub.text() != sub:
            self.sub.setText(sub)
        self.value.setStyleSheet(f"color: {color};" if color else "")


# ---------------------------------------------------------------------------
class LineGraph(QWidget):
    """Smooth real-time line graph with gradient stroke and soft area fill."""

    def __init__(self, y_max: float | None = 100.0, unit: str = "%", window_s: float = 300,
                 parent=None, empty_text="Waiting for data…", min_height=180):
        super().__init__(parent)
        self.series: list[dict] = []
        self.y_max = y_max
        self.y_min = 0.0
        self.unit = unit
        self.window_s = window_s
        self.empty_text = empty_text
        self.fixed_range: tuple[float, float] | None = None
        self.threshold_lines: list[tuple[float, str]] = []
        self.setMinimumHeight(min_height)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)

    def add_series(self, name: str, colors, maxlen=1200) -> int:
        self.series.append({"name": name, "colors": colors, "data": deque(maxlen=maxlen)})
        return len(self.series) - 1

    def append(self, idx: int, ts: float, value: float | None):
        self.series[idx]["data"].append((ts, value))

    def set_data(self, idx: int, points):
        d = self.series[idx]["data"]
        d.clear()
        d.extend(points)

    def refresh(self):
        if self.isVisible():
            self.update()

    def _range(self):
        if self.fixed_range:
            return self.fixed_range
        now = time.time()
        return now - self.window_s, now

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect()).adjusted(44, 26, -8, -24)
        t0, t1 = self._range()
        values = [v for s in self.series for ts, v in s["data"] if v is not None and ts >= t0]
        y_max = self.y_max
        if y_max is None:
            y_max = max(values + [self.y_min + 40.0]) * 1.1
            y_max = math.ceil(y_max / 10) * 10
        y_min = self.y_min
        span = max(1e-6, y_max - y_min)

        # grid + labels
        gf = theme.font(11)
        p.setFont(gf)
        for i in range(4):
            yv = y_min + span * i / 3
            y = r.bottom() - r.height() * i / 3
            p.setPen(QPen(_qc("#FFFFFF", 0.05), 1))
            p.drawLine(QPointF(r.left(), y), QPointF(r.right(), y))
            p.setPen(_qc(theme.TEXT2))
            p.drawText(QRectF(0, y - 8, r.left() - 10, 16), Qt.AlignRight | Qt.AlignVCenter,
                       f"{yv:.0f}{self.unit}")
        for val, color in self.threshold_lines:
            if y_min <= val <= y_max:
                y = r.bottom() - (val - y_min) / span * r.height()
                pen = QPen(_qc(color, 0.55), 1, Qt.DashLine)
                p.setPen(pen)
                p.drawLine(QPointF(r.left(), y), QPointF(r.right(), y))

        # legend
        lx = r.right()
        p.setFont(theme.font(12, QFont.Medium))
        for s in reversed(self.series):
            w = QFontMetrics(p.font()).horizontalAdvance(s["name"])
            lx -= w
            p.setPen(_qc(theme.TEXT3))
            p.drawText(QPointF(lx, 14), s["name"])
            lx -= 16
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(s["colors"][0]))
            p.drawEllipse(QPointF(lx + 6, 10), 4, 4)
            lx -= 14

        if not values:
            p.setPen(_qc(theme.TEXT2))
            p.setFont(theme.font(14, QFont.Medium))
            p.drawText(r, Qt.AlignCenter, self.empty_text)
            p.end()
            return

        tspan = max(1e-6, t1 - t0)
        for s in self.series:
            segments, cur = [], []
            for ts, v in s["data"]:
                if ts < t0:
                    continue
                if v is None:
                    if cur:
                        segments.append(cur)
                    cur = []
                    continue
                x = r.left() + (ts - t0) / tspan * r.width()
                y = r.bottom() - (min(max(v, y_min), y_max) - y_min) / span * r.height()
                cur.append(QPointF(x, y))
            if cur:
                segments.append(cur)
            grad = QLinearGradient(r.topLeft(), r.topRight())
            grad.setColorAt(0, QColor(s["colors"][0]))
            grad.setColorAt(1, QColor(s["colors"][1]))
            for pts in segments:
                if len(pts) == 1:
                    p.setPen(Qt.NoPen)
                    p.setBrush(QColor(s["colors"][1]))
                    p.drawEllipse(pts[0], 3, 3)
                    continue
                line = QPainterPath(pts[0])
                for a, b in zip(pts, pts[1:]):
                    mid = QPointF((a.x() + b.x()) / 2, (a.y() + b.y()) / 2)
                    line.quadTo(a, mid)
                line.lineTo(pts[-1])
                area = QPainterPath(line)
                area.lineTo(pts[-1].x(), r.bottom())
                area.lineTo(pts[0].x(), r.bottom())
                area.closeSubpath()
                fill = QLinearGradient(QPointF(0, r.top()), QPointF(0, r.bottom()))
                fill.setColorAt(0, _qc(s["colors"][0], 0.30))
                fill.setColorAt(1, _qc(s["colors"][1], 0.0))
                p.fillPath(area, fill)
                p.setBrush(Qt.NoBrush)
                p.setPen(QPen(QBrush(grad), 2.6, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
                p.drawPath(line)
                p.setPen(Qt.NoPen)
                p.setBrush(QColor(s["colors"][1]))
                p.drawEllipse(pts[-1], 4, 4)
        p.end()


# ---------------------------------------------------------------------------
class Toggle(QAbstractButton):
    """Modern animated toggle switch."""

    def __init__(self, checked=False, parent=None):
        super().__init__(parent)
        self.setCheckable(True)
        self.setChecked(checked)
        self.setCursor(Qt.PointingHandCursor)
        self.setFixedSize(52, 30)
        self._pos = 1.0 if checked else 0.0
        self._anim = QPropertyAnimation(self, b"pos", self)
        self._anim.setDuration(180)
        self._anim.setEasingCurve(QEasingCurve.OutCubic)
        self.toggled.connect(self._animate)

    def _animate(self, on):
        self._anim.stop()
        self._anim.setStartValue(self._pos)
        self._anim.setEndValue(1.0 if on else 0.0)
        self._anim.start()

    def setCheckedSilently(self, on: bool):
        self.blockSignals(True)
        self.setChecked(on)
        self.blockSignals(False)
        self._pos = 1.0 if on else 0.0
        self.update()

    def get_pos(self):
        return self._pos

    def set_pos(self, v):
        self._pos = v
        self.update()

    pos = Property(float, get_pos, set_pos)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect())
        p.setPen(Qt.NoPen)
        p.setBrush(_qc("#2A2A2A"))
        p.drawRoundedRect(r, r.height() / 2, r.height() / 2)
        if self._pos > 0:
            p.setOpacity(self._pos)
            p.setBrush(QBrush(theme.gradient(r, theme.LIME)))
            p.drawRoundedRect(r, r.height() / 2, r.height() / 2)
            p.setOpacity(1)
        d = r.height() - 6
        x = 3 + (r.width() - d - 6) * self._pos
        p.setBrush(_qc(theme.BG if self._pos > 0.5 else "#FFFFFF"))
        p.drawEllipse(QRectF(x, 3, d, d))
        p.end()

    def sizeHint(self):
        return QSize(52, 30)


# ---------------------------------------------------------------------------
class ModeCard(QAbstractButton):
    """Selectable rounded mode tile; fills with its gradient when active."""

    def __init__(self, key, title, desc, colors, icon_name, parent=None):
        super().__init__(parent)
        self.key, self.title, self.desc = key, title, desc
        self.colors, self.icon_name = colors, icon_name
        self.setCheckable(True)
        self.setCursor(Qt.PointingHandCursor)
        self.setMinimumSize(200, 150)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.setFixedHeight(166)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect())
        p.setPen(Qt.NoPen)
        if self.isChecked():
            p.setBrush(QBrush(theme.gradient(r, self.colors)))
        else:
            p.setBrush(_qc(theme.BG3 if self.underMouse() else theme.BG2))
        p.drawRoundedRect(r, 30, 30)
        circ = QRectF(20, 20, 44, 44)
        p.setBrush(_qc("#FFFFFF", 0.22) if self.isChecked() else QBrush(theme.gradient(circ, self.colors)))
        p.drawEllipse(circ)
        icons.paint(p, self.icon_name, circ.adjusted(12, 12, -12, -12))
        p.setPen(_qc("#FFFFFF"))
        p.setFont(theme.font(19, QFont.Bold, display=True))
        p.drawText(QPointF(20, 92), self.title)
        p.setPen(_qc("#FFFFFF", 0.85) if self.isChecked() else _qc(theme.TEXT2))
        p.setFont(theme.font(12))
        p.drawText(QRectF(20, 102, r.width() - 36, r.height() - 108),
                   Qt.TextWordWrap | Qt.AlignTop, self.desc)
        p.end()

    def enterEvent(self, e):
        self.update()
        super().enterEvent(e)

    def leaveEvent(self, e):
        self.update()
        super().leaveEvent(e)


class Banner(QFrame):
    """Rounded alert banner (heat warnings, limitations)."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.colors = theme.CORAL
        lay = QHBoxLayout(self)
        lay.setContentsMargins(22, 16, 16, 16)
        lay.setSpacing(14)
        self.icon = QLabel()
        self.icon.setPixmap(icons.pixmap("alert", 22))
        lay.addWidget(self.icon)
        self.text = label("", wrap=True)
        self.text.setFont(theme.font(14, QFont.DemiBold))
        lay.addWidget(self.text, 1)
        self.action = None
        self.hide()

    def set_action(self, button):
        if self.action:
            self.action.setParent(None)
        self.action = button
        if button:
            self.layout().addWidget(button)

    def show_message(self, text, colors=theme.CORAL, icon_name="alert"):
        self.colors = colors
        self.text.setText(text)
        self.icon.setPixmap(icons.pixmap(icon_name, 22))
        self.show()
        self.update()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect())
        p.setPen(Qt.NoPen)
        p.setBrush(QBrush(theme.gradient(r, self.colors)))
        p.drawRoundedRect(r, min(30, r.height() / 2), min(30, r.height() / 2))
        p.end()


def hline():
    f = QFrame()
    f.setFixedHeight(1)
    f.setStyleSheet("background: rgba(255,255,255,0.06);")
    return f


def fmt_bytes(n: float | None) -> str:
    if n is None:
        return "—"
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if abs(n) < 1024 or unit == "TB":
            return f"{n:.0f} {unit}" if unit in ("B", "KB", "MB") else f"{n:.1f} {unit}"
        n /= 1024
    return f"{n:.1f} TB"


def fmt_duration(seconds: float | None) -> str:
    if seconds is None:
        return "—"
    seconds = int(seconds)
    d, rem = divmod(seconds, 86400)
    h, rem = divmod(rem, 3600)
    m, _ = divmod(rem, 60)
    if d:
        return f"{d}d {h}h {m}m"
    if h:
        return f"{h}h {m}m"
    return f"{m}m"
