from __future__ import annotations

import datetime as dt

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QFont
from PySide6.QtWidgets import (QButtonGroup, QHBoxLayout, QListWidget, QListWidgetItem,
                               QPushButton, QVBoxLayout, QWidget)

from ...config import MODE_LABELS, MODES
from ...optimizer import MODE_DESCRIPTIONS
from .. import theme
from ..widgets import Card, ModeCard, Toggle, label, section_header
from .base import Page

MODE_ICONS = {"smart": "gauge", "cooling": "snow", "performance": "fire", "battery": "battery"}
SHORT = {
    "smart": "Balances speed, heat and power automatically.",
    "cooling": "Less heat and fan noise. Demanding apps may run a bit slower.",
    "performance": "Full power for FL Studio, Premiere, Photoshop and games.",
    "battery": "Longer battery life, lighter background workload.",
}
CATEGORY_COLORS = {
    "Optimise": theme.LIME[1], "Restore": theme.CYAN[0], "Mode": theme.PINK[0],
    "Power": theme.TURQ[0], "Heat": theme.CORAL[0], "Limitation": theme.CORAL[1],
    "Blocked": theme.CORAL[1], "Close": theme.PINK[1], "One-click": theme.LIME[0],
    "Startup": theme.TURQ[1], "Settings": theme.TEXT3,
}


class OptimiserPage(Page):
    def __init__(self, ctx, parent=None):
        super().__init__(ctx, parent)
        self.lay.addWidget(section_header(
            "Smart Optimiser",
            "Rule-based, reversible optimisations. Every action is explained below."))

        modes = QHBoxLayout()
        modes.setSpacing(14)
        self.group = QButtonGroup(self)
        self.group.setExclusive(True)
        self.cards = {}
        for m in MODES:
            c = ModeCard(m, MODE_LABELS[m], SHORT[m], theme.MODE_GRADIENTS[m], MODE_ICONS[m])
            c.clicked.connect(lambda _=False, m=m: self._choose(m))
            self.group.addButton(c)
            modes.addWidget(c)
            self.cards[m] = c
        self.lay.addLayout(modes)
        self.mode_desc = label("", color=theme.TEXT3, wrap=True)
        self.mode_desc.setFont(theme.font(14))
        self.lay.addWidget(self.mode_desc)

        # Engine controls -------------------------------------------------------
        ctl = Card()
        r1 = QHBoxLayout()
        col = QVBoxLayout()
        col.addWidget(label("Automatic optimisation", size=17, weight=QFont.Bold, display=True))
        col.addWidget(label("Off by default. Only acts on apps you approved, only while they are in "
                            "the background, and restores them as soon as you switch to them.",
                            color=theme.TEXT2, wrap=True))
        self.blockers = label("", color=theme.CORAL[1], wrap=True)
        col.addWidget(self.blockers)
        r1.addLayout(col, 1)
        self.engine_toggle = Toggle(ctx.settings.get("optimiser_enabled", False))
        self.engine_toggle.toggled.connect(self._engine_toggled)
        r1.addWidget(self.engine_toggle, 0, Qt.AlignVCenter)
        ctl.lay.addLayout(r1)
        r2 = QHBoxLayout()
        col2 = QVBoxLayout()
        col2.addWidget(label("Apply Cooling Mode automatically", size=17, weight=QFont.Bold,
                             display=True))
        col2.addWidget(label("When the CPU stays above your warning temperature, switch to Cooling "
                             "Mode and switch back once it has stabilised. Needs a temperature "
                             "sensor and automatic optimisation.", color=theme.TEXT2, wrap=True))
        r2.addLayout(col2, 1)
        self.auto_cool = Toggle(ctx.settings.get("auto_cooling", False))
        self.auto_cool.toggled.connect(self._auto_cool_toggled)
        r2.addWidget(self.auto_cool, 0, Qt.AlignVCenter)
        ctl.lay.addLayout(r2)
        self.lay.addWidget(ctl)

        # Active optimisations ----------------------------------------------------
        act = Card()
        head = QHBoxLayout()
        head.addWidget(label("Currently optimised apps", role="section"), 1)
        self.restore_all = QPushButton("Restore all")
        self.restore_all.setProperty("kind", "small")
        self.restore_all.clicked.connect(self._restore_all)
        head.addWidget(self.restore_all)
        act.lay.addLayout(head)
        self.active = QListWidget()
        self.active.setMinimumHeight(120)
        self.active.setMaximumHeight(220)
        self.active.itemDoubleClicked.connect(
            lambda it: it.data(Qt.UserRole) and self.ctx.restore_app(it.data(Qt.UserRole)))
        act.lay.addWidget(self.active)
        self.lay.addWidget(act)

        # Activity log -------------------------------------------------------------
        logc = Card()
        h2 = QHBoxLayout()
        h2.addWidget(label("Activity log", role="section"), 1)
        clear = QPushButton("Clear log")
        clear.setProperty("kind", "small")
        clear.clicked.connect(self._clear_log)
        h2.addWidget(clear)
        logc.lay.addLayout(h2)
        self.log = QListWidget()
        self.log.setWordWrap(True)
        self.log.setMinimumHeight(300)
        logc.lay.addWidget(self.log)
        self.lay.addWidget(logc)
        self.lay.addStretch(1)

        ctx.engine.mode_changed.connect(lambda _m: self._sync_mode())
        ctx.engine.changed.connect(self._refresh_active)
        ctx.storage.add_listener(self._on_log)
        ctx.engine.safe_mode_changed.connect(lambda _on: (self._sync_mode(), self._sync_controls()))
        ctx.engine.changed.connect(self._sync_controls)
        self._sync_mode()
        self._load_log()
        self._refresh_active()
        self._sync_controls()

    def _choose(self, m):
        self.ctx.change_mode(m)
        self._sync_mode()

    def _restore_all(self):
        from ...optimizer import PROCESS_KINDS
        from .. import dialogs
        rep = self.ctx.engine.changes.restore_all(kinds=PROCESS_KINDS)
        self.ctx.engine.changed.emit()
        dialogs.show_report(self, "Restoration report", rep)

    def _sync_mode(self):
        m = self.ctx.engine.mode
        self.cards[m].setChecked(True)
        extra = ""
        if self.ctx.engine.safe_mode:
            extra = "  Safe Test Mode is on: choosing a mode shows what it would change without applying it."
        if self.ctx.engine.temporary_cooling_from:
            extra = (f"  (Applied automatically because of high temperature; CoolCore returns to "
                     f"{MODE_LABELS[self.ctx.engine.temporary_cooling_from]} when it cools down.)")
        self.mode_desc.setText(MODE_DESCRIPTIONS[m] + extra)
        for c in self.cards.values():
            c.update()

    def _engine_toggled(self, on):
        if on and self.ctx.engine.auto_blockers():
            self.engine_toggle.setCheckedSilently(False)
            return
        self.ctx.settings.set("optimiser_enabled", on)
        self.ctx.engine.settings_changed()
        self.ctx.storage.log("Settings", "Automatic optimisation turned " + ("on." if on else "off."))
        self._sync_controls()

    def _auto_cool_toggled(self, on):
        if on and not self.ctx.ask_auto_cooling_consent():
            self.auto_cool.setCheckedSilently(False)
            return
        self.ctx.settings.set("auto_cooling", on)
        self.ctx.storage.log("Settings", "Automatic Cooling Mode turned " + ("on." if on else "off."))

    def _sync_controls(self):
        blockers = self.ctx.engine.auto_blockers()
        self.engine_toggle.setEnabled(not blockers)
        self.blockers.setText("To enable: " + " ".join(blockers) if blockers else "")
        self.blockers.setVisible(bool(blockers))
        snap = self.ctx.engine.last_snapshot
        has_sensor = snap is not None and snap.cpu_temp is not None
        allowed = not blockers and has_sensor
        self.auto_cool.setEnabled(allowed or self.auto_cool.isChecked())
        if not has_sensor:
            self.auto_cool.setToolTip("Disabled: no temperature sensor is available.")

    def _refresh_active(self):
        self.active.clear()
        rs = list(self.ctx.engine.restricted.values())
        if not rs:
            it = QListWidgetItem("Nothing is restricted right now.")
            it.setForeground(QColor(theme.TEXT2))
            self.active.addItem(it)
        for r in rs:
            since = dt.datetime.fromtimestamp(r["since"]).strftime("%H:%M")
            it = QListWidgetItem(f"{r['name']}  ·  PID {r['pid']}  ·  since {since}  ·  by "
                                 f"{r['source']}  ·  " + ", ".join(r["labels"]))
            it.setToolTip("Double-click to restore normal performance")
            it.setData(Qt.UserRole, r["pid"])
            self.active.addItem(it)
        self.restore_all.setEnabled(bool(rs))

    def _item(self, ts, cat, msg):
        t = dt.datetime.fromtimestamp(ts).strftime("%d %b %H:%M:%S")
        it = QListWidgetItem(f"{t}   {cat.upper()}   {msg}")
        it.setForeground(QColor(CATEGORY_COLORS.get(cat, theme.TEXT)))
        return it

    def _load_log(self):
        self.log.clear()
        for ts, cat, msg in self.ctx.storage.activity(300):
            self.log.addItem(self._item(ts, cat, msg))

    def _on_log(self, ts, cat, msg):
        self.log.insertItem(0, self._item(ts, cat, msg))
        while self.log.count() > 300:
            self.log.takeItem(self.log.count() - 1)

    def _clear_log(self):
        self.ctx.storage.clear_activity()
        self.log.clear()

    def on_show(self):
        self._sync_mode()
        self._refresh_active()
        self.engine_toggle.setCheckedSilently(self.ctx.engine.auto_active)
        self.auto_cool.setCheckedSilently(self.ctx.settings.get("auto_cooling", False))
        self._sync_controls()
