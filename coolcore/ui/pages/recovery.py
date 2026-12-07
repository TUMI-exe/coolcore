from __future__ import annotations

import datetime as dt

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QHBoxLayout, QListWidget, QListWidgetItem, QPushButton

from .. import dialogs, theme
from ..widgets import Card, label, section_header
from .base import Page

STATUS_COLORS = {"applied": theme.LIME[1], "pending": theme.CORAL[1], "restored": theme.CYAN[0],
                 "skipped": theme.TEXT3, "failed": theme.CORAL[0]}


class RecoveryPage(Page):
    def __init__(self, ctx, parent=None):
        super().__init__(ctx, parent)
        self.lay.addWidget(section_header(
            "Recovery",
            "Every change CoolCore makes is recorded here before it is applied, so it can be "
            "reviewed and undone, even after a crash."))
        top = Card()
        r = QHBoxLayout()
        r.addWidget(label("Active changes", role="section"), 1)
        b_sel = QPushButton("Restore selected")
        b_sel.setProperty("kind", "small")
        b_sel.clicked.connect(self._restore_selected)
        r.addWidget(b_sel)
        stop = QPushButton("STOP && RESTORE")
        stop.setProperty("kind", "danger")
        stop.clicked.connect(ctx.stop_and_restore)
        r.addWidget(stop)
        top.lay.addLayout(r)
        self.active = QListWidget()
        self.active.setSelectionMode(QListWidget.ExtendedSelection)
        self.active.setMinimumHeight(180)
        top.lay.addWidget(self.active)
        self.lay.addWidget(top)

        hist = Card()
        hist.lay.addWidget(label("Journal history", role="section"))
        self.history = QListWidget()
        self.history.setMinimumHeight(320)
        self.history.setWordWrap(True)
        hist.lay.addWidget(self.history)
        self.lay.addWidget(hist)
        self.lay.addStretch(1)
        ctx.engine.changed.connect(self.reload)

    def on_show(self):
        self.reload()

    def reload(self):
        if not self.isVisible():
            return
        self.active.clear()
        active = self.ctx.engine.journal.active()
        if not active:
            it = QListWidgetItem("No active changes. Everything is as CoolCore found it.")
            it.setForeground(QColor(theme.TEXT2))
            self.active.addItem(it)
        for e in active:
            when = dt.datetime.fromtimestamp(e["created"]).strftime("%d %b %H:%M:%S")
            it = QListWidgetItem(f"{when}   {e['label']}   ·   by {e['source']}   ·   {e['status']}")
            it.setData(Qt.UserRole, e["id"])
            self.active.addItem(it)
        self.history.clear()
        for e in self.ctx.engine.journal.recent(200):
            when = dt.datetime.fromtimestamp(e["updated"]).strftime("%d %b %H:%M:%S")
            note = f" · {e['note']}" if e.get("note") else ""
            it = QListWidgetItem(f"{when}   {e['status'].upper()}   {e['label']}{note}")
            it.setForeground(QColor(STATUS_COLORS.get(e["status"], theme.TEXT)))
            self.history.addItem(it)

    def _restore_selected(self):
        ids = {it.data(Qt.UserRole) for it in self.active.selectedItems() if it.data(Qt.UserRole)}
        if not ids:
            return
        entries = [e for e in self.ctx.engine.journal.active() if e["id"] in ids]
        rep = self.ctx.engine.changes.restore(entries)
        self.ctx.engine.changed.emit()
        dialogs.show_report(self, "Restoration report", rep)
