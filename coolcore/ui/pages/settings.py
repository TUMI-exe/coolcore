from __future__ import annotations

from PySide6.QtCore import QUrl, Qt
from PySide6.QtGui import QDesktopServices, QFont
from PySide6.QtWidgets import (QComboBox, QHBoxLayout, QMessageBox, QPushButton, QSpinBox,
                               QVBoxLayout, QWidget)

from ... import APP_VERSION, startup, winapi
from ...paths import data_dir
from .. import theme
from ..widgets import Card, Toggle, hline, label, section_header
from .base import Page


class SettingsPage(Page):
    def __init__(self, ctx, parent=None):
        super().__init__(ctx, parent)
        s = ctx.settings
        self.lay.addWidget(section_header("Settings", f"CoolCore {APP_VERSION}"))

        # Temperature -------------------------------------------------------------
        t = self._card("Temperature protection",
                       "Set thresholds that suit your hardware. Laptops often run warmer than "
                       "desktops; check your CPU maker's maximum (Tjmax) if unsure. CoolCore never "
                       "overrides built-in hardware or BIOS thermal protection.")
        self.warn = self._spin(t, "Warning temperature", "temp_warning", 50, 105, "°C")
        self.crit = self._spin(t, "Critical temperature", "temp_critical", 55, 110, "°C")
        self.sustain = self._spin(t, "Must stay hot for", "temp_sustain_seconds", 10, 600, " s")
        self.recover = self._spin(t, "Must stay cool for", "temp_recover_seconds", 15, 900, " s")
        self.hyst = self._spin(t, "Cool-down margin", "temp_hysteresis", 2, 20, "°C")
        self._toggle(t, "Apply Cooling Mode automatically", "auto_cooling",
                     "Switches back when temperatures stabilise.")
        self._toggle(t, "Overheating notifications", "notifications")

        # Optimiser -----------------------------------------------------------------
        o = self._card("Optimiser", "")
        self._spin(o, "Smart mode background CPU limit", "heavy_cpu_threshold", 5, 60, "%")
        self._toggle(o, "Let automatic Cooling Mode change power settings", "power_changes_consent",
                     "Only used by automatic Cooling Mode. Manual mode changes always ask you first. "
                     "Originals are journaled and restored.")

        # Background ----------------------------------------------------------------
        b = self._card("Background operation", "")
        self.autostart = self._row_toggle(b, "Start CoolCore with Windows",
                                          startup.coolcore_autostart_enabled(),
                                          self._autostart_changed,
                                          "Starts minimised in the system tray.")
        self.autostart.setEnabled(startup.IS_WINDOWS)
        self._toggle(b, "Keep running in the tray when the window is closed", "close_to_tray")
        self._toggle(b, "Start minimised", "start_minimised")
        self._combo(b, "Refresh rate while open", "update_interval_ms",
                    [("Every second", 1000), ("Every 2 seconds", 2000), ("Every 3 seconds", 3000)])
        self._combo(b, "Refresh rate in background", "background_interval_ms",
                    [("Every 5 seconds", 5000), ("Every 10 seconds", 10000),
                     ("Every 30 seconds", 30000)])
        self._combo(b, "Keep history for", "history_retention_days",
                    [("1 day", 1), ("7 days", 7), ("30 days", 30)])

        # System --------------------------------------------------------------------
        sy = self._card("System", "")
        admin = winapi.is_admin()
        row = QHBoxLayout()
        col = QVBoxLayout()
        col.addWidget(label("Administrator rights", size=15, weight=QFont.DemiBold))
        col.addWidget(label("Running as administrator." if admin else
                            "Not needed for most features. Only required to change all-users "
                            "startup apps, some power plans, or optimise apps that run elevated.",
                            color=theme.TEXT2, wrap=True))
        row.addLayout(col, 1)
        ab = QPushButton("Restart as administrator")
        ab.setProperty("kind", "small")
        ab.setEnabled(winapi.IS_WINDOWS and not admin)
        ab.clicked.connect(ctx.relaunch_admin)
        row.addWidget(ab)
        sy.lay.addLayout(row)
        sy.lay.addWidget(hline())
        row2 = QHBoxLayout()
        row2.addWidget(label(f"Data folder: {data_dir()}", color=theme.TEXT2), 1)
        ob = QPushButton("Open")
        ob.setProperty("kind", "small")
        ob.clicked.connect(lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(data_dir()))))
        row2.addWidget(ob)
        sy.lay.addLayout(row2)

        # Restore defaults ------------------------------------------------------------
        rd = Card()
        rr = QHBoxLayout()
        col = QVBoxLayout()
        col.addWidget(label("Restore Defaults", role="section"))
        col.addWidget(label("Runs STOP & RESTORE (every change CoolCore made is restored), turns "
                            "Safe Test Mode back on and resets CoolCore's settings. Your protected "
                            "and approved app lists are kept.", color=theme.TEXT2, wrap=True))
        rr.addLayout(col, 1)
        btn = QPushButton("Restore Defaults")
        btn.setProperty("kind", "danger")
        btn.clicked.connect(self._restore_defaults)
        rr.addWidget(btn, 0, Qt.AlignVCenter)
        rd.lay.addLayout(rr)
        self.lay.addWidget(rd)
        self.lay.addStretch(1)

    # ------------------------------------------------------------------ builders
    def _card(self, title, desc):
        c = Card()
        c.lay.addWidget(label(title, role="section"))
        if desc:
            c.lay.addWidget(label(desc, color=theme.TEXT2, wrap=True))
        self.lay.addWidget(c)
        return c

    def _line(self, card, title, widget, sub=""):
        row = QHBoxLayout()
        col = QVBoxLayout()
        col.setSpacing(2)
        col.addWidget(label(title, size=15, weight=QFont.DemiBold))
        if sub:
            col.addWidget(label(sub, color=theme.TEXT2, wrap=True))
        row.addLayout(col, 1)
        row.addWidget(widget, 0, Qt.AlignVCenter)
        card.lay.addLayout(row)

    def _spin(self, card, title, key, lo, hi, suffix):
        sp = QSpinBox()
        sp.setRange(lo, hi)
        sp.setSuffix(suffix)
        sp.setValue(int(self.ctx.settings.get(key)))
        sp.setFixedWidth(120)
        sp.setAlignment(Qt.AlignCenter)
        sp.valueChanged.connect(lambda v, key=key: self._set(key, v))
        self._line(card, title, sp)
        return sp

    def _toggle(self, card, title, key, sub="", tri_state=False):
        t = Toggle(bool(self.ctx.settings.get(key)))
        def changed(on, key=key, t=None):
            if key == "auto_cooling" and on and not self.ctx.ask_auto_cooling_consent():
                tog.setCheckedSilently(False)
                return
            self._set(key, on)
        tog = t
        t.toggled.connect(changed)
        self._line(card, title, t, sub)
        return t

    def _row_toggle(self, card, title, value, fn, sub=""):
        t = Toggle(value)
        t.toggled.connect(lambda on: fn(on, t))
        self._line(card, title, t, sub)
        return t

    def _combo(self, card, title, key, options):
        cb = QComboBox()
        cur = self.ctx.settings.get(key)
        for text, val in options:
            cb.addItem(text, val)
        idx = max(0, cb.findData(cur))
        cb.setCurrentIndex(idx)
        cb.setFixedWidth(200)
        cb.currentIndexChanged.connect(lambda _i, cb=cb, key=key: self._set(key, cb.currentData()))
        self._line(card, title, cb)
        return cb

    def _set(self, key, value):
        if key == "temp_critical" and value <= self.ctx.settings.get("temp_warning"):
            value = self.ctx.settings.get("temp_warning") + 1
        self.ctx.settings.set(key, value)
        self.ctx.settings_changed()

    def _autostart_changed(self, on, toggle):
        ok, msg = startup.set_coolcore_autostart(on)
        self.ctx.storage.log("Settings" if ok else "Limitation", msg)
        if not ok:
            toggle.setCheckedSilently(not on)
            QMessageBox.warning(self, "CoolCore", msg)

    def _restore_defaults(self):
        if QMessageBox.question(
                self, "Restore Defaults",
                "Restore everything CoolCore changed, return to Safe Test Mode and reset CoolCore's "
                "settings?\n\nYour protected and approved app lists will be kept.") != QMessageBox.Yes:
            return
        self.ctx.restore_defaults()
