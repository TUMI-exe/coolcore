from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (QGridLayout, QHBoxLayout, QLabel, QListWidget, QPushButton,
                               QVBoxLayout, QWidget)

from ...config import MODE_LABELS
from ...thermal import CRITICAL, WARNING
from .. import theme
from ..widgets import (Banner, Card, GradientPill, LineGraph, StatTile, fmt_bytes,
                       fmt_duration, label)
from .base import Page


def pct(v):
    return "—" if v is None else f"{v:.0f}"


class DashboardPage(Page):
    def __init__(self, ctx, parent=None):
        super().__init__(ctx, parent)
        s = ctx.settings
        self.banner = Banner()
        btn = QPushButton("Switch to Cooling")
        btn.setProperty("kind", "small")
        btn.setCursor(Qt.PointingHandCursor)
        btn.clicked.connect(lambda: ctx.change_mode("cooling"))
        self.banner.set_action(btn)
        self.lay.addWidget(self.banner)
        self.safe_banner = Banner()
        sb = QPushButton("Learn more")
        sb.setProperty("kind", "small")
        sb.clicked.connect(lambda: ctx.navigate("safetest"))
        self.safe_banner.set_action(sb)
        self.lay.addWidget(self.safe_banner)

        # Hero ---------------------------------------------------------------
        hero = QHBoxLayout()
        hero.setSpacing(30)
        left = QVBoxLayout()
        left.setSpacing(14)
        head = QLabel("Less Heat.\nMore Power.")
        hf = theme.font(68, QFont.ExtraBold, display=True)
        hf.setLetterSpacing(QFont.AbsoluteSpacing, -2.2)
        head.setFont(hf)
        head.setStyleSheet("line-height: 90%;")
        left.addWidget(head)
        sub = label("Keep your PC cool, smooth and running at its best.", color=theme.TEXT2)
        sub.setFont(theme.font(17))
        left.addWidget(sub)
        left.addSpacing(10)
        row = QHBoxLayout()
        row.setSpacing(12)
        self.opt_btn = QPushButton("Optimise My PC")
        self.opt_btn.setProperty("kind", "primary")
        self.opt_btn.setCursor(Qt.PointingHandCursor)
        self.opt_btn.setMinimumHeight(58)
        self.opt_btn.clicked.connect(self._optimise)
        row.addWidget(self.opt_btn)
        self.mode_btn = QPushButton()
        self.mode_btn.setCursor(Qt.PointingHandCursor)
        self.mode_btn.setMinimumHeight(58)
        self.mode_btn.setStyleSheet("border-radius: 29px; padding: 0 26px; font-size: 15px;")
        self.mode_btn.clicked.connect(lambda: ctx.navigate("optimiser"))
        row.addWidget(self.mode_btn)
        row.addStretch(1)
        left.addLayout(row)
        hero.addLayout(left, 1)
        self.lay.addLayout(hero)
        self.lay.addSpacing(6)

        # Pills ----------------------------------------------------------------
        self.p_cpu = GradientPill("CPU usage", theme.CYAN, "cpu")
        self.p_temp = GradientPill("CPU temperature", theme.CORAL, "temperature")
        self.p_ram = GradientPill("RAM usage", theme.PINK, "ram")
        self.p_gpu = GradientPill("GPU usage", theme.TURQ, "gpu")
        self.p_bat = GradientPill("Battery", theme.LIME, "battery")
        self.p_eff = GradientPill("Apps in efficiency mode", theme.LIME, "leaf")
        self.pills = [self.p_cpu, self.p_temp, self.p_ram, self.p_gpu, self.p_bat, self.p_eff]
        self.pill_grid = QGridLayout()
        self.pill_grid.setHorizontalSpacing(16)
        self.pill_grid.setVerticalSpacing(16)
        self.lay.addLayout(self.pill_grid)
        self._cols = 0

        # Tiles ----------------------------------------------------------------
        tiles = QHBoxLayout()
        tiles.setSpacing(16)
        self.t_gpu_temp = StatTile("GPU temperature", "gpu", theme.TURQ)
        self.t_disk = StatTile("Disk usage", "disk", theme.PINK)
        self.t_power = StatTile("Power mode", "plug", theme.LIME)
        self.t_procs = StatTile("Processes", "list", theme.CYAN)
        self.t_uptime = StatTile("Uptime", "clock", theme.CORAL)
        for t in (self.t_gpu_temp, self.t_disk, self.t_power, self.t_procs, self.t_uptime):
            tiles.addWidget(t)
        self.lay.addLayout(tiles)

        # Graphs ---------------------------------------------------------------
        graphs = QHBoxLayout()
        graphs.setSpacing(16)
        c1 = Card()
        c1.lay.addWidget(label("Temperature", role="section"))
        self.temp_graph = LineGraph(y_max=None, unit="°", window_s=300,
                                    empty_text="Sensor unavailable")
        self.temp_graph.y_min = 20
        self.g_cpu_t = self.temp_graph.add_series("CPU", theme.CORAL)
        self.g_gpu_t = self.temp_graph.add_series("GPU", theme.TURQ)
        c1.lay.addWidget(self.temp_graph)
        c2 = Card()
        c2.lay.addWidget(label("CPU usage", role="section"))
        self.cpu_graph = LineGraph(y_max=100, unit="%", window_s=300)
        self.g_cpu = self.cpu_graph.add_series("CPU", theme.CYAN)
        self.g_ram = self.cpu_graph.add_series("RAM", theme.PINK)
        c2.lay.addWidget(self.cpu_graph)
        graphs.addWidget(c1, 1)
        graphs.addWidget(c2, 1)
        self.lay.addLayout(graphs)

        # One-click results ------------------------------------------------------
        self.result_card = Card()
        self.result_card.hide()
        self.result_title = label("Optimisation results", role="section")
        self.result_card.lay.addWidget(self.result_title)
        self.result_stats = QHBoxLayout()
        self.result_stats.setSpacing(16)
        self.r_cpu = StatTile("CPU before → after", "cpu", theme.CYAN)
        self.r_ram = StatTile("RAM before → after", "ram", theme.PINK)
        self.r_temp = StatTile("CPU temp before → now", "temperature", theme.CORAL)
        for t in (self.r_cpu, self.r_ram, self.r_temp):
            t.setStyleSheet(f"background: {theme.BG3}; border-radius: 24px;")
            self.result_stats.addWidget(t)
        self.result_card.lay.addLayout(self.result_stats)
        self.result_card.lay.addWidget(label("Actions performed", color=theme.TEXT3))
        self.result_actions = QListWidget()
        self.result_actions.setMaximumHeight(130)
        self.result_actions.setMinimumHeight(60)
        self.result_card.lay.addWidget(self.result_actions)
        self.result_temp_graph = LineGraph(y_max=None, unit="°", window_s=240, min_height=140,
                                           empty_text="Temperature sensor unavailable")
        self.result_temp_graph.y_min = 20
        self.r_series = self.result_temp_graph.add_series("CPU temperature", theme.CORAL)
        self.result_card.lay.addWidget(self.result_temp_graph)
        self.sugg_box = QVBoxLayout()
        self.sugg_box.setSpacing(8)
        self.result_card.lay.addLayout(self.sugg_box)
        self.result_note = label("Results are measured on your PC, not estimated. Changes depend "
                                 "on what is running; no specific improvement is guaranteed.",
                                 color=theme.TEXT2, wrap=True)
        self.result_card.lay.addWidget(self.result_note)
        self.lay.insertWidget(3, self.result_card)
        self.lay.addStretch(1)

        ctx.engine.oneclick_update.connect(self._oneclick)
        ctx.engine.thermal_changed.connect(self._thermal)
        ctx.engine.mode_changed.connect(lambda _m: self._update_mode())
        ctx.engine.changed.connect(self._update_eff)
        ctx.engine.safe_mode_changed.connect(lambda _on: self._update_safe())
        self._update_mode()
        self._update_safe()
        self._layout_pills()

    # ------------------------------------------------------------------ layout
    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._layout_pills()

    def _layout_pills(self):
        cols = 3 if self.width() >= 1180 else 2
        if cols == self._cols:
            return
        self._cols = cols
        for pill in self.pills:
            self.pill_grid.removeWidget(pill)
        for i, pill in enumerate(self.pills):
            self.pill_grid.addWidget(pill, i // cols, i % cols)

    # ------------------------------------------------------------------ actions
    def _optimise(self):
        self.opt_btn.setEnabled(False)
        self.opt_btn.setText("Scanning…")
        self.result_card.show()
        self.result_actions.clear()
        self.result_temp_graph.set_data(self.r_series, [])
        self.ctx.engine.start_oneclick()

    def _update_safe(self):
        from .safetest import SAFE_MESSAGE
        if self.ctx.engine.safe_mode:
            self.safe_banner.show_message(SAFE_MESSAGE, theme.TURQ, "protected")
        else:
            self.safe_banner.hide()

    def _update_mode(self):
        m = self.ctx.engine.mode
        c = theme.MODE_GRADIENTS[m]
        self.mode_btn.setText(f"{MODE_LABELS[m]} mode")
        self.mode_btn.setStyleSheet(
            "border-radius: 29px; padding: 0 26px; font-size: 15px; font-weight: 700;"
            f"background: qlineargradient(x1:0,y1:0,x2:1,y2:0, stop:0 {c[0]}, stop:1 {c[1]});")

    def _update_eff(self):
        n = len(self.ctx.engine.restricted)
        self.p_eff.set_data(str(n), None, "reversible", "Active" if n else "Idle")

    def _thermal(self, state, msg):
        if state in (WARNING, CRITICAL) and msg:
            self.banner.show_message(msg, theme.CORAL if state == CRITICAL else
                                     (theme.CORAL[1], theme.CORAL[0]), "fire")
            self.banner.action.setVisible(self.ctx.engine.mode != "cooling")
        elif state not in (WARNING, CRITICAL):
            self.banner.hide()

    def _oneclick(self, oc):
        stage = oc["stage"]

        def f(v, unit="%"):
            return "n/a" if v is None else f"{v:.0f}{unit}"

        if stage == "review":
            self.result_title.setText("Waiting for your approval…")
            from PySide6.QtCore import QTimer
            QTimer.singleShot(0, lambda: self._review_oneclick(oc))
            return
        if stage == "scanning":
            self.result_title.setText("Scanning your PC…")
        elif oc.get("safe"):
            self.result_title.setText("Safe Test Mode analysis (nothing was changed)")
        else:
            self.result_title.setText("Optimisation results" if stage != "measuring"
                                      else "Measuring results…")
        self.r_cpu.set(f"{f(oc['cpu_before'])} → {f(oc['cpu_after']) if oc['cpu_after'] is not None else '…'}",
                       "average over ~10 s")
        self.r_ram.set(f"{f(oc['ram_before'])} → {f(oc['ram_after']) if oc['ram_after'] is not None else '…'}",
                       "memory in use")
        tb, ta = oc["temp_before"], oc["temp_after"]
        if tb is None and not any(t for _, t in oc["timeline"]):
            self.r_temp.set("Sensor unavailable", "")
        else:
            self.r_temp.set(f"{f(tb, '°')} → {f(ta, '°') if ta is not None else '…'}",
                            "tracked for 3 minutes")
        if oc["actions"] and self.result_actions.count() != len(oc["actions"]):
            self.result_actions.clear()
            self.result_actions.addItems(oc["actions"])
        self.result_temp_graph.set_data(self.r_series, oc["timeline"])
        self.result_temp_graph.setVisible(any(t is not None for _, t in oc["timeline"]))
        self.result_temp_graph.refresh()
        if stage in ("measuring", "done") and oc["suggestions"] and self.sugg_box.count() == 0:
            safe = oc.get("safe")
            self.sugg_box.addWidget(label(
                "Background apps using a lot of memory. " +
                ("Safe Test Mode: close them yourself if you don't need them." if safe else
                 "CoolCore will only close them if you confirm:"), color=theme.TEXT3, wrap=True))
            for s in oc["suggestions"]:
                row = QHBoxLayout()
                row.addWidget(label(f"{s['name']} · {fmt_bytes(s['mem'])}"), 1)
                b = QPushButton("Close…")
                b.setProperty("kind", "small")
                b.setVisible(not safe)
                b.clicked.connect(lambda _=False, s=s, b=b: self._close_suggestion(s, b))
                row.addWidget(b)
                w = QWidget()
                w.setLayout(row)
                self.sugg_box.addWidget(w)
        if oc.get("safe") and stage == "done":
            self.r_cpu.set(f"{f(oc['cpu_before'])}", "current average (no changes made)")
            self.r_ram.set(f"{f(oc['ram_before'])}", "memory in use")
        if stage in ("tracking", "done"):
            self.opt_btn.setEnabled(True)
            self.opt_btn.setText("Optimise My PC")
        if stage == "scanning":
            while self.sugg_box.count():
                item = self.sugg_box.takeAt(0)
                if item.widget():
                    item.widget().deleteLater()

    def _review_oneclick(self, oc):
        from .. import dialogs
        plans = [p for p in oc["plans"] if p.eligible and not p.empty]
        approved = dialogs.review(
            self.window(), plans, "Proposed optimisations",
            "Review each change. Nothing is applied unless you approve it.") if plans else []
        self.ctx.engine.oneclick_apply(approved)

    def _close_suggestion(self, s, button):
        for p in self.ctx.engine.processes:
            if p.pid == s["pid"]:
                if self.ctx.confirm_close(p):
                    button.setEnabled(False)
                    button.setText("Closed")
                return

    # ------------------------------------------------------------------ data
    def ingest(self, snap):
        ts = snap.ts
        self.temp_graph.append(self.g_cpu_t, ts, snap.cpu_temp)
        self.temp_graph.append(self.g_gpu_t, ts, snap.gpu_temp)
        self.cpu_graph.append(self.g_cpu, ts, snap.cpu)
        self.cpu_graph.append(self.g_ram, ts, snap.ram_percent)

    def render(self, snap):
        s = self.ctx.settings
        warn, crit = s.get("temp_warning", 85), s.get("temp_critical", 95)
        self.p_cpu.set_data(pct(snap.cpu), snap.cpu / 100,
                            f"{snap.cpu_freq / 1000:.2f} GHz" if snap.cpu_freq else
                            f"{snap.cpu_cores} threads", self._load_status(snap.cpu), "%")
        if snap.cpu_temp is None:
            self.p_temp.set_data("N/A", None, "Sensor unavailable", "")
        else:
            st = "Critical" if snap.cpu_temp >= crit else "Warm" if snap.cpu_temp >= warn else "Healthy"
            self.p_temp.set_data(f"{snap.cpu_temp:.0f}", min(1, snap.cpu_temp / max(crit, 1)),
                                 snap.cpu_temp_source.split(" (")[0], st, "°C")
        self.p_ram.set_data(pct(snap.ram_percent), snap.ram_percent / 100,
                            f"{fmt_bytes(snap.ram_used)} of {fmt_bytes(snap.ram_total)}",
                            self._load_status(snap.ram_percent, 80, 92), "%")
        if snap.gpu_usage is None:
            self.p_gpu.set_data("N/A", None, "Sensor unavailable")
        else:
            self.p_gpu.set_data(pct(snap.gpu_usage), snap.gpu_usage / 100,
                                snap.gpu_name or snap.gpu_source, "", "%")
        if snap.battery_percent is None:
            self.p_bat.set_data("N/A", None, "No battery detected")
        else:
            if snap.battery_plugged:
                sub = "Plugged in"
            elif snap.battery_secs_left:
                sub = f"{fmt_duration(snap.battery_secs_left)} left"
            else:
                sub = "On battery"
            self.p_bat.set_data(f"{snap.battery_percent:.0f}", snap.battery_percent / 100, sub,
                                "Low" if snap.battery_percent < 20 and not snap.battery_plugged else "",
                                "%")
        self._update_eff()
        if snap.gpu_temp is None:
            self.t_gpu_temp.set("N/A", "Sensor unavailable", theme.TEXT2)
        else:
            self.t_gpu_temp.set(f"{snap.gpu_temp:.0f}°C", snap.gpu_source,
                                theme.status_color(snap.gpu_temp, 80, 90))
        self.t_disk.set("—" if snap.disk_percent is None else f"{snap.disk_percent:.0f}%",
                        f"{fmt_bytes(snap.disk_used)} of {fmt_bytes(snap.disk_total)}")
        self.t_power.set(snap.power_mode.split(" · ")[0], " · ".join(snap.power_mode.split(" · ")[1:]))
        self.t_power.value.setFont(theme.font(18 if len(snap.power_mode) > 14 else 26,
                                              QFont.Bold, display=True))
        self.t_procs.set(str(snap.proc_count), "running now")
        self.t_uptime.set(fmt_duration(snap.uptime), "since last restart")
        self.temp_graph.threshold_lines = [(warn, theme.WARN), (crit, theme.CRIT)]
        self.temp_graph.refresh()
        self.cpu_graph.refresh()

    @staticmethod
    def _load_status(v, warn=70, crit=90):
        if v is None:
            return ""
        return "Heavy" if v >= crit else "Busy" if v >= warn else "Smooth"
