from __future__ import annotations

import time

from PySide6.QtWidgets import QButtonGroup, QGridLayout, QHBoxLayout, QPushButton

from .. import theme
from ..widgets import Card, LineGraph, StatTile, label, section_header
from .base import Page

RANGES = [("1 hour", 3600), ("24 hours", 86400), ("7 days", 7 * 86400)]


class HistoryPage(Page):
    def __init__(self, ctx, parent=None):
        super().__init__(ctx, parent)
        self.lay.addWidget(section_header(
            "Performance History",
            "Stored locally on this PC (one averaged sample every 10 seconds)."))
        seg = QHBoxLayout()
        seg.setSpacing(8)
        self.group = QButtonGroup(self)
        self.span = 3600
        for i, (text, secs) in enumerate(RANGES):
            b = QPushButton(text)
            b.setCheckable(True)
            b.setChecked(i == 0)
            b.setStyleSheet(
                "QPushButton { border-radius: 20px; padding: 10px 22px; }"
                f"QPushButton:checked {{ background: qlineargradient(x1:0,y1:0,x2:1,y2:0, "
                f"stop:0 {theme.CYAN[0]}, stop:1 {theme.CYAN[1]}); }}")
            b.clicked.connect(lambda _=False, s=secs: self._set_span(s))
            self.group.addButton(b)
            seg.addWidget(b)
        seg.addStretch(1)
        self.lay.addLayout(seg)

        stats = QHBoxLayout()
        stats.setSpacing(16)
        self.s_cpu = StatTile("CPU average / peak", "cpu", theme.CYAN)
        self.s_temp = StatTile("CPU temp average / peak", "temperature", theme.CORAL)
        self.s_ram = StatTile("RAM average / peak", "ram", theme.PINK)
        self.s_gpu = StatTile("GPU average / peak", "gpu", theme.TURQ)
        for s in (self.s_cpu, self.s_temp, self.s_ram, self.s_gpu):
            stats.addWidget(s)
        self.lay.addLayout(stats)

        grid = QGridLayout()
        grid.setSpacing(16)
        self.graphs = {}
        specs = [("cpu", "CPU usage", theme.CYAN, 100, "%"),
                 ("cpu_temp", "CPU temperature", theme.CORAL, None, "°"),
                 ("ram", "RAM usage", theme.PINK, 100, "%"),
                 ("gpu", "GPU usage", theme.TURQ, 100, "%")]
        for i, (key, title, colors, ymax, unit) in enumerate(specs):
            c = Card()
            c.lay.addWidget(label(title, role="section"))
            g = LineGraph(y_max=ymax, unit=unit, min_height=220,
                          empty_text="Sensor unavailable" if key in ("cpu_temp", "gpu")
                          else "No history yet")
            if key == "cpu_temp":
                g.y_min = 20
            g.add_series(title, colors, maxlen=2000)
            c.lay.addWidget(g)
            grid.addWidget(c, i // 2, i % 2)
            self.graphs[key] = g
        self.lay.addLayout(grid)
        self.lay.addStretch(1)
        self._last = 0.0

    def _set_span(self, secs):
        self.span = secs
        self.reload()

    def on_show(self):
        self.reload()

    def render(self, snap):
        if time.time() - self._last > 30:
            self.reload()

    def reload(self):
        self._last = time.time()
        now = time.time()
        since = now - self.span
        rows = self.ctx.storage.history(since, max_points=500)
        cols = {"cpu": 1, "ram": 2, "cpu_temp": 3, "gpu": 4}
        bucket = self.span / 500
        for key, idx in cols.items():
            g = self.graphs[key]
            g.fixed_range = (since, now)
            pts, last_ts = [], None
            for r in rows:
                if last_ts is not None and r[0] - last_ts > max(60, bucket * 3):
                    pts.append((last_ts + 1, None))  # gap (PC off / app closed)
                pts.append((r[0], r[idx]))
                last_ts = r[0]
            g.set_data(0, pts)
            g.refresh()
        st = self.ctx.storage.history_stats(since)

        def f(pair, unit):
            a, m = pair
            if a is None:
                return "N/A"
            return f"{a:.0f}{unit} / {m:.0f}{unit}"
        self.s_cpu.set(f(st["cpu"], "%"))
        self.s_temp.set(f(st["cpu_temp"], "°"), "" if st["cpu_temp"][0] is not None else "Sensor unavailable")
        self.s_ram.set(f(st["ram"], "%"))
        self.s_gpu.set(f(st["gpu"], "%"), "" if st["gpu"][0] is not None else "Sensor unavailable")
