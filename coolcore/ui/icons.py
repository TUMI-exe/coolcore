"""Line icons drawn for CoolCore (24x24 grid, 2px rounded strokes), rendered via QtSvg."""
from __future__ import annotations

from functools import lru_cache

from PySide6.QtCore import QByteArray, QRectF, Qt
from PySide6.QtGui import QIcon, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer

_P = {
    "dashboard": '<rect x="3" y="3" width="7.5" height="9" rx="3"/><rect x="13.5" y="3" width="7.5" height="5.5" rx="2.75"/>'
                 '<rect x="13.5" y="11.5" width="7.5" height="9.5" rx="3"/><rect x="3" y="15" width="7.5" height="6" rx="3"/>',
    "optimiser": '<path d="M13 2 4.5 13.5H12L11 22l8.5-11.5H12L13 2z"/>',
    "processes": '<rect x="3" y="4" width="18" height="4" rx="2"/><rect x="3" y="10" width="18" height="4" rx="2"/>'
                 '<rect x="3" y="16" width="18" height="4" rx="2"/>',
    "temperature": '<path d="M14 14.8V5a2 2 0 1 0-4 0v9.8a4 4 0 1 0 4 0z"/><path d="M12 11v6"/>',
    "startup": '<path d="M12 2.5c3.5 2 5.5 5.5 5.5 9.5l-2.5 3H9l-2.5-3c0-4 2-7.5 5.5-9.5z"/>'
               '<circle cx="12" cy="10" r="1.8"/><path d="M9 18.5 7.5 21.5M15 18.5l1.5 3M12 18v3.5"/>',
    "protected": '<path d="M12 2.5 4 5.5v6c0 5 3.4 8.6 8 10 4.6-1.4 8-5 8-10v-6l-8-3z"/><path d="m8.8 12 2.2 2.2 4.2-4.4"/>',
    "history": '<path d="M3 3v18h18"/><path d="m7 15 4-5 3.5 3L20 6.5"/>',
    "settings": '<circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.7 1.7 0 0 0 .3 1.8l.1.1a2 2 0 1 1-2.8 2.8l-.1-.1a1.7 1.7 0 0 0-1.8-.3 '
                '1.7 1.7 0 0 0-1 1.5V21a2 2 0 1 1-4 0v-.1a1.7 1.7 0 0 0-1.1-1.5 1.7 1.7 0 0 0-1.8.3l-.1.1a2 2 0 1 1-2.8-2.8l.1-.1a1.7 '
                '1.7 0 0 0 .3-1.8 1.7 1.7 0 0 0-1.5-1H3a2 2 0 1 1 0-4h.1a1.7 1.7 0 0 0 1.5-1.1 1.7 1.7 0 0 0-.3-1.8l-.1-.1a2 2 0 1 1 '
                '2.8-2.8l.1.1a1.7 1.7 0 0 0 1.8.3H9a1.7 1.7 0 0 0 1-1.5V3a2 2 0 1 1 4 0v.1a1.7 1.7 0 0 0 1 1.5 1.7 1.7 0 0 0 1.8-.3l.1-.1a2 '
                '2 0 1 1 2.8 2.8l-.1.1a1.7 1.7 0 0 0-.3 1.8V9a1.7 1.7 0 0 0 1.5 1H21a2 2 0 1 1 0 4h-.1a1.7 1.7 0 0 0-1.5 1z"/>',
    "cpu": '<rect x="6" y="6" width="12" height="12" rx="2.5"/><rect x="9.5" y="9.5" width="5" height="5" rx="1"/>'
           '<path d="M9 2.5V6M15 2.5V6M9 18v3.5M15 18v3.5M2.5 9H6M2.5 15H6M18 9h3.5M18 15h3.5"/>',
    "ram": '<rect x="2.5" y="7" width="19" height="9" rx="2"/><path d="M6.5 10v3M10 10v3M14 10v3M17.5 10v3M5 16v2.5M19 16v2.5M9 16v2.5M15 16v2.5"/>',
    "gpu": '<rect x="2.5" y="6" width="19" height="11" rx="2.5"/><circle cx="9" cy="11.5" r="3"/><circle cx="16.5" cy="11.5" r="1.5"/>'
           '<path d="M5 17v2.5M12 17v2.5"/>',
    "battery": '<rect x="2.5" y="7" width="16.5" height="10" rx="3"/><path d="M21.5 10.5v3"/><path d="M6 10.5v3M9.5 10.5v3M13 10.5v3"/>',
    "plug": '<path d="M9 2.5v5M15 2.5v5M6.5 7.5h11v3a5.5 5.5 0 0 1-11 0v-3zM12 16v5.5"/>',
    "disk": '<rect x="3" y="4" width="18" height="16" rx="3"/><circle cx="12" cy="12" r="4"/><circle cx="12" cy="12" r=".6"/>',
    "clock": '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3.5 2"/>',
    "power": '<path d="M12 2.5v9"/><path d="M6.3 6.5a8 8 0 1 0 11.4 0"/>',
    "leaf": '<path d="M5 19c0-9 5-14 15-14 0 10-5 15-14 15"/><path d="M5 19c3-5 6-8 10-10"/>',
    "snow": '<path d="M12 2.5v19M3.8 7.2l16.4 9.6M3.8 16.8l16.4-9.6"/><path d="m9.5 4.5 2.5 2 2.5-2M9.5 19.5l2.5-2 2.5 2"/>',
    "fire": '<path d="M12 21.5c-4 0-7-2.7-7-6.5 0-3 2-5.2 3.5-6.7.3 1.7 1.2 2.7 2.2 3.2C10.5 7.5 12 4.5 14.5 2.5c.2 3.3 4.5 6.3 4.5 '
            '12.5 0 3.8-3 6.5-7 6.5z"/>',
    "gauge": '<path d="M4 17a8.5 8.5 0 1 1 16 0"/><path d="m12 13 4-4.5"/><circle cx="12" cy="13.5" r="1.2"/>',
    "check": '<path d="m5 12.5 4.5 4.5L19 7.5"/>',
    "x": '<path d="M6 6l12 12M18 6 6 18"/>',
    "plus": '<path d="M12 5v14M5 12h14"/>',
    "search": '<circle cx="11" cy="11" r="7"/><path d="m20.5 20.5-4.5-4.5"/>',
    "alert": '<path d="M12 3 2.5 20h19L12 3z"/><path d="M12 10v4.5M12 17.5v.1"/>',
    "restore": '<path d="M3.5 12a8.5 8.5 0 1 0 2.5-6"/><path d="M3.5 3.5V9H9"/>',
    "list": '<path d="M8 6h13M8 12h13M8 18h13"/><circle cx="3.8" cy="6" r=".9"/><circle cx="3.8" cy="12" r=".9"/><circle cx="3.8" cy="18" r=".9"/>',
    "shield_lock": '<path d="M12 2.5 4 5.5v6c0 5 3.4 8.6 8 10 4.6-1.4 8-5 8-10v-6l-8-3z"/><rect x="9" y="11" width="6" height="5" rx="1"/>'
                   '<path d="M10 11V9.5a2 2 0 0 1 4 0V11"/>',
    "game": '<path d="M7 7.5h10a4.5 4.5 0 0 1 4.4 5.6l-1 3.9a2.5 2.5 0 0 1-4.3 1L14 15.5h-4L7.9 18a2.5 2.5 0 0 1-4.3-1l-1-3.9A4.5 '
            '4.5 0 0 1 7 7.5z"/><path d="M7.5 10.5v3M6 12h3M15.5 11.5h.1M17.5 13h.1"/>',
}


def svg(name: str, color: str = "#FFFFFF", stroke: float = 2.0) -> str:
    body = _P.get(name, _P["dashboard"])
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="{color}" '
            f'stroke-width="{stroke}" stroke-linecap="round" stroke-linejoin="round">{body}</svg>')


@lru_cache(maxsize=256)
def pixmap(name: str, size: int, color: str = "#FFFFFF", dpr: float = 2.0, stroke: float = 2.0) -> QPixmap:
    renderer = QSvgRenderer(QByteArray(svg(name, color, stroke).encode()))
    pm = QPixmap(int(size * dpr), int(size * dpr))
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    renderer.render(p, QRectF(0, 0, size * dpr, size * dpr))
    p.end()
    pm.setDevicePixelRatio(dpr)
    return pm


def icon(name: str, color: str = "#FFFFFF", size: int = 20) -> QIcon:
    return QIcon(pixmap(name, size, color))


@lru_cache(maxsize=128)
def _renderer(name: str, color: str, stroke: float) -> QSvgRenderer:
    return QSvgRenderer(QByteArray(svg(name, color, stroke).encode()))


def paint(p: QPainter, name: str, rect: QRectF, color: str = "#FFFFFF", stroke: float = 2.0) -> None:
    _renderer(name, color, stroke).render(p, rect)
