from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QFont
from PySide6.QtWidgets import QGridLayout, QHBoxLayout, QListWidget, QListWidgetItem

from ...thermal import CRITICAL, NORMAL, UNKNOWN, WARNING
from .. import theme
from ..widgets import Card, GradientPill, LineGraph, label, section_header
from .base import Page

STATE_TEXT = {
    NORMAL: ("Stable", theme.LIME),
    WARNING: ("Running hot", (theme.CORAL[1], theme.CORAL[0])),
    CRITICAL: ("Critical", theme.CORAL),
    UNKNOWN: ("No sensor", None),
}

NO_SENSOR_HELP = (
    "Windows does not provide CPU temperature to normal apps, and CoolCore never shows "
    "made-up numbers. To enable accurate readings, install the free, open-source "
    "LibreHardwareMonitor (librehardwaremonitor.org), run it as administrator and keep it "
    "running in the tray. CoolCore detects it automatically through WMI, or through its "
    "web server (Options → Remote Web Server, port 8085). NVIDIA GPU temperatures are read "
    "directly from the driver when available."
)


class TemperaturePage(Page):
    needs_processes = True

    def __init__(self, ctx, parent=None):
        super().__init__(ctx, parent)
        self.lay.addWidget(section_header(
            "Temperature Monitor",
            "Live readings from real sensors. Thresholds can be changed in Settings."))
        grid = QGridLayout()
        grid.setSpacing(16)
        self.p_cpu = GradientPill("CPU temperature", theme.CORAL, "temperature")
        self.p_gpu = GradientPill("GPU temperature", theme.TURQ, "gpu")
        self.p_state = GradientPill("Thermal status", theme.LIME, "snow")
        grid.addWidget(self.p_cpu, 0, 0)
        grid.addWidget(self.p_gpu, 0, 1)
        grid.addWidget(self.p_state, 1, 0, 1, 2)
        self.lay.addLayout(grid)

        self.help = Card()
        self.help.lay.addWidget(label("Sensor unavailable", role="section"))
        self.help.lay.addWidget(label(NO_SENSOR_HELP, color=theme.TEXT3, wrap=True))
        self.help.hide()
        self.lay.addWidget(self.help)

        gc = Card()
        gc.lay.addWidget(label("Last 10 minutes", role="section"))
        self.graph = LineGraph(y_max=None, unit="°", window_s=600, min_height=260,
                               empty_text="Sensor unavailable")
        self.graph.y_min = 20
        self.s_cpu = self.graph.add_series("CPU", theme.CORAL)
        self.s_gpu = self.graph.add_series("GPU", theme.TURQ)
        gc.lay.addWidget(self.graph)
        self.lay.addWidget(gc)

        row = QHBoxLayout()
        row.setSpacing(16)
        top = Card()
        top.lay.addWidget(label("Biggest CPU users", role="section"))
        top.lay.addWidget(label("Apps contributing most to CPU workload (and heat) right now.",
                                color=theme.TEXT2, wrap=True))
        self.top = QListWidget()
        self.top.setMinimumHeight(220)
        top.lay.addWidget(self.top)
        sens = Card()
        sens.lay.addWidget(label("All sensors", role="section"))
        self.source = label("", color=theme.TEXT2, wrap=True)
        sens.lay.addWidget(self.source)
        self.sensors = QListWidget()
        self.sensors.setMinimumHeight(220)
        sens.lay.addWidget(self.sensors)
        row.addWidget(top, 1)
        row.addWidget(sens, 1)
        self.lay.addLayout(row)
        self.lay.addStretch(1)

    def ingest(self, snap):
        self.graph.append(self.s_cpu, snap.ts, snap.cpu_temp)
        self.graph.append(self.s_gpu, snap.ts, snap.gpu_temp)

    def render(self, snap):
        s = self.ctx.settings
        warn, crit = s.get("temp_warning", 85), s.get("temp_critical", 95)
        if snap.cpu_temp is None:
            self.p_cpu.set_data("N/A", None, "Sensor unavailable")
        else:
            self.p_cpu.set_data(f"{snap.cpu_temp:.0f}", snap.cpu_temp / crit,
                                f"warning {warn}° · critical {crit}°",
                                "Critical" if snap.cpu_temp >= crit else
                                "Warm" if snap.cpu_temp >= warn else "Healthy", "°C")
        if snap.gpu_temp is None:
            self.p_gpu.set_data("N/A", None, "Sensor unavailable")
        else:
            self.p_gpu.set_data(f"{snap.gpu_temp:.0f}", snap.gpu_temp / 100,
                                snap.gpu_name or snap.gpu_source, "", "°C")
        state = self.ctx.engine.thermal_state
        text, colors = STATE_TEXT.get(state, STATE_TEXT[UNKNOWN])
        self.p_state.colors = colors or ("#2A2A2A", "#1F1F1F")
        avg = self.ctx.engine.guard.average(snap.ts, 30)
        sub = f"30 s average {avg:.0f}°C" if avg is not None else "Protection needs a sensor"
        self.p_state.set_data(text, None, sub)
        self.help.setVisible(snap.cpu_temp is None)
        self.source.setText(f"CPU source: {snap.cpu_temp_source}  ·  GPU source: {snap.gpu_source}")
        self.sensors.clear()
        if not snap.all_temps:
            it = QListWidgetItem("No temperature sensors were found.")
            it.setForeground(QColor(theme.TEXT2))
            self.sensors.addItem(it)
        for name, value, src in snap.all_temps[:60]:
            it = QListWidgetItem(f"{value:5.1f}°C   {name}   ·   {src}")
            it.setForeground(QColor(theme.status_color(value, warn, crit)))
            self.sensors.addItem(it)
        self.graph.threshold_lines = [(warn, theme.WARN), (crit, theme.CRIT)]
        self.graph.refresh()
        if snap.processes is not None or self.top.count() == 0:
            self.top.clear()
            for p in self.ctx.engine.top_consumers(8):
                it = QListWidgetItem(f"{p.cpu:5.1f}%   {p.name}  (PID {p.pid})")
                it.setForeground(QColor(theme.status_color(p.cpu, 15, 40) if p.cpu >= 1 else theme.TEXT3))
                self.top.addItem(it)
