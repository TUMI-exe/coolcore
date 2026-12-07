from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QFont
from PySide6.QtWidgets import QHBoxLayout, QMessageBox, QPushButton, QVBoxLayout, QWidget

from ... import startup
from .. import theme
from ..widgets import Card, Toggle, hline, label, section_header
from .base import Page


class StartupPage(Page):
    def __init__(self, ctx, parent=None):
        super().__init__(ctx, parent)
        self.lay.addWidget(section_header(
            "Startup Manager",
            "Apps that launch when Windows starts. Disabling uses the same reversible switch as "
            "Task Manager; nothing is deleted. Security software, drivers and Windows components "
            "are locked."))
        ctx.engine.safe_mode_changed.connect(lambda _on: self._loaded and self.reload())
        bar = QHBoxLayout()
        self.summary = label("", color=theme.TEXT3)
        bar.addWidget(self.summary, 1)
        refresh = QPushButton("Refresh")
        refresh.setProperty("kind", "small")
        refresh.clicked.connect(self.reload)
        bar.addWidget(refresh)
        self.lay.addLayout(bar)
        self.card = Card(spacing=4)
        self.lay.addWidget(self.card)
        self.lay.addStretch(1)
        self._loaded = False

    def on_show(self):
        if not self._loaded:
            self.reload()

    def reload(self):
        self._loaded = True
        while self.card.lay.count():
            it = self.card.lay.takeAt(0)
            if it.widget():
                it.widget().deleteLater()
        if not startup.IS_WINDOWS:
            self.card.lay.addWidget(label("Startup management is available on Windows only.",
                                          color=theme.TEXT2))
            self.summary.setText("")
            return
        items = startup.list_items()
        enabled = sum(1 for i in items if i.enabled)
        self.summary.setText(f"{len(items)} startup apps · {enabled} enabled")
        if not items:
            self.card.lay.addWidget(label("No startup apps found.", color=theme.TEXT2))
        for n, item in enumerate(items):
            if n:
                self.card.lay.addWidget(hline())
            self.card.lay.addWidget(self._row(item))

    def _row(self, item):
        w = QWidget()
        row = QHBoxLayout(w)
        row.setContentsMargins(6, 10, 6, 10)
        col = QVBoxLayout()
        col.setSpacing(3)
        col.addWidget(label(item.name, size=15, weight=QFont.DemiBold))
        meta = item.location
        if item.locked_reason:
            meta += f"  ·  Locked: {item.locked_reason}"
        elif item.needs_admin:
            meta += "  ·  Needs administrator to change"
        sub = label(meta, color=theme.TEXT2)
        sub.setFont(theme.font(12))
        col.addWidget(sub)
        cmd = label(item.command, color=theme.TEXT2)
        cmd.setFont(theme.font(11))
        cmd.setToolTip(item.command)
        cmd.setMaximumWidth(900)
        col.addWidget(cmd)
        row.addLayout(col, 1)
        state = label("Enabled" if item.enabled else "Disabled",
                      color=theme.LIME[1] if item.enabled else theme.TEXT2)
        row.addWidget(state)
        t = Toggle(item.enabled)
        locked = bool(item.locked_reason) and item.enabled
        safe = self.ctx.engine.safe_mode
        t.setEnabled(not locked and not safe)
        if locked:
            t.setToolTip(f"{item.locked_reason} can't be disabled by CoolCore.")
        elif safe:
            t.setToolTip("Read-only in Safe Test Mode.")
        t.toggled.connect(lambda on, item=item, t=t, state=state: self._toggle(item, on, t, state))
        row.addWidget(t)
        return w

    def _toggle(self, item, on, toggle, state):
        if self.ctx.engine.safe_mode or (item.locked_reason and not on):
            toggle.setCheckedSilently(item.enabled)
            return
        plan = self.ctx.engine.changes.plan_startup(item.ref, item.name, on)
        rep = self.ctx.review_and_apply([plan], "Startup change", source="user")
        if rep is not None and rep.applied:
            item.enabled = on
            self.ctx.storage.log("Startup", f"{'Enabled' if on else 'Disabled'} {item.name} at "
                                            "Windows startup (reversible from Recovery).")
        toggle.setCheckedSilently(item.enabled)
        state.setText("Enabled" if item.enabled else "Disabled")
        state.setStyleSheet(f"color: {theme.LIME[1] if item.enabled else theme.TEXT2};")
