from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFrame, QScrollArea, QVBoxLayout, QWidget


class Page(QWidget):
    """Base page: scrollable content column with generous spacing.

    ingest(snap) is called for every sample (keep it cheap, no painting);
    render(snap) is called only while the page is on screen."""

    needs_processes = False

    def __init__(self, ctx, parent=None):
        super().__init__(parent)
        self.ctx = ctx
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        outer.addWidget(self.scroll)
        self.body = QWidget()
        self.body.setObjectName("Root")
        self.lay = QVBoxLayout(self.body)
        self.lay.setContentsMargins(40, 36, 40, 40)
        self.lay.setSpacing(22)
        self.scroll.setWidget(self.body)

    def ingest(self, snap):
        pass

    def render(self, snap):
        pass

    def on_show(self):
        pass

    def on_hide(self):
        pass
