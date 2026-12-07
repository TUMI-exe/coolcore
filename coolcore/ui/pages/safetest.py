from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QFont
from PySide6.QtWidgets import (QAbstractItemView, QHBoxLayout, QHeaderView, QPushButton,
                               QTableWidget, QTableWidgetItem, QVBoxLayout)

from ...config import MODE_LABELS, MODES
from .. import dialogs, theme
from ..widgets import Banner, Card, label, section_header
from .base import Page

SAFE_MESSAGE = "CoolCore is monitoring your computer safely. No system settings have been changed."
COLS = ["Application", "CPU", "Recommendation", "Potential benefit", "Disadvantage", "Action status"]


class SafeTestPage(Page):
    needs_processes = True

    def __init__(self, ctx, parent=None):
        super().__init__(ctx, parent)
        self.lay.addWidget(section_header(
            "Safe Test Mode",
            "Analyse your PC and review recommended optimisations without applying anything. "
            "No stress tests are run and nothing is heated up on purpose."))
        self.banner = Banner()
        self.lay.addWidget(self.banner)

        st = Card()
        row = QHBoxLayout()
        col = QVBoxLayout()
        self.state_title = label("", size=19, weight=QFont.Bold, display=True)
        col.addWidget(self.state_title)
        self.state_text = label("", color=theme.TEXT2, wrap=True)
        col.addWidget(self.state_text)
        row.addLayout(col, 1)
        self.toggle_btn = QPushButton()
        self.toggle_btn.setCursor(Qt.PointingHandCursor)
        self.toggle_btn.clicked.connect(self._toggle_safe)
        row.addWidget(self.toggle_btn, 0, Qt.AlignVCenter)
        st.lay.addLayout(row)
        self.progress = label("", color=theme.TEXT3, wrap=True)
        st.lay.addWidget(self.progress)
        self.lay.addWidget(st)

        rc = Card()
        h = QHBoxLayout()
        h.addWidget(label("Recommendations", role="section"), 1)
        self.review_btn = QPushButton()
        self.review_btn.setProperty("kind", "cyan")
        self.review_btn.clicked.connect(self._review)
        h.addWidget(self.review_btn)
        rc.lay.addLayout(h)
        rc.lay.addWidget(label("Background apps that keep using a noticeable share of the CPU. "
                               "Protected, essential, security, audio and driver processes and the "
                               "app you are using are never recommended.", color=theme.TEXT2,
                               wrap=True))
        self.table = QTableWidget(0, len(COLS))
        self.table.setHorizontalHeaderLabels(COLS)
        self.table.verticalHeader().hide()
        self.table.verticalHeader().setDefaultSectionSize(42)
        self.table.setShowGrid(False)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setMinimumHeight(260)
        hh = self.table.horizontalHeader()
        hh.setSectionResizeMode(QHeaderView.ResizeToContents)
        hh.setSectionResizeMode(4, QHeaderView.Stretch)
        rc.lay.addWidget(self.table)
        self.lay.addWidget(rc)

        mc = Card()
        mc.lay.addWidget(label("What each mode would change on this PC", role="section"))
        mc.lay.addWidget(label("Read from your active power plan just now. Status: not applied.",
                               color=theme.TEXT2))
        self.modes_box = QVBoxLayout()
        self.modes_box.setSpacing(6)
        mc.lay.addLayout(self.modes_box)
        self.lay.addWidget(mc)
        self.lay.addStretch(1)

        ctx.engine.safe_mode_changed.connect(lambda _on: self._sync())
        ctx.engine.changed.connect(self._sync)
        ctx.engine.processes_updated.connect(self._on_processes)
        self._sync()

    def _sync(self):
        safe = self.ctx.engine.safe_mode
        if safe:
            self.banner.show_message(SAFE_MESSAGE, theme.TURQ, "protected")
            self.state_title.setText("Safe Test Mode is on")
            self.state_text.setText("CoolCore only reads and displays information. Recommendations "
                                    "are shown with the status “Not applied”.")
            self.toggle_btn.setText("Leave Safe Test Mode…")
            self.toggle_btn.setProperty("kind", "small")
            self.review_btn.setText("Preview selected")
        else:
            self.banner.hide()
            self.state_title.setText("Manual optimisation is enabled")
            self.state_text.setText("Every change is shown to you first and needs your approval.")
            self.toggle_btn.setText("Return to Safe Test Mode")
            self.toggle_btn.setProperty("kind", "small")
            self.review_btn.setText("Review & apply selected…")
        self.toggle_btn.style().unpolish(self.toggle_btn)
        self.toggle_btn.style().polish(self.toggle_btn)
        s = self.ctx.settings
        steps = [("Safety information read", s.get("safety_acknowledged", False)),
                 ("Manual test completed (optimise one app, then restore it)",
                  s.get("manual_test_passed", False)),
                 ("Automatic optimisation enabled", self.ctx.engine.auto_active)]
        self.progress.setText("   ".join(("✓ " if ok else "○ ") + t for t, ok in steps))

    def _toggle_safe(self):
        eng = self.ctx.engine
        if eng.safe_mode:
            dlg = dialogs.SafetyDialog(self)
            if dlg.exec():
                self.ctx.settings.set("safety_acknowledged", True)
                eng.set_safe_mode(False)
        else:
            eng.set_safe_mode(True)
        self._sync()

    def _on_processes(self, _plist):
        if not self.isVisible():
            return
        recs = self.ctx.engine.recommendations()
        self.table.setRowCount(len(recs))
        for r, rec in enumerate(recs):
            vals = [rec["app"], f"{rec['cpu']:.1f}%", rec["recommendation"], rec["benefit"],
                    rec["disadvantage"], rec["status"]]
            for c, v in enumerate(vals):
                it = QTableWidgetItem(v)
                if c == 0:
                    it.setData(Qt.UserRole, rec["pid"])
                if c == 5:
                    it.setForeground(QColor(theme.LIME[1] if v == "Applied" else theme.TEXT3))
                self.table.setItem(r, c, it)
        if not recs:
            self.table.setRowCount(1)
            it = QTableWidgetItem("No background app is using excessive CPU right now. "
                                  "No changes are recommended.")
            it.setForeground(QColor(theme.TEXT2))
            self.table.setItem(0, 0, it)
            self.table.setSpan(0, 0, 1, len(COLS))
        else:
            self.table.clearSpans()

    def _selected_procs(self):
        pids = set()
        for idx in self.table.selectionModel().selectedRows():
            pid = self.table.item(idx.row(), 0).data(Qt.UserRole) if self.table.item(idx.row(), 0) else None
            if pid:
                pids.add(pid)
        if not pids:  # nothing selected: review all recommendations
            pids = {r["pid"] for r in self.ctx.engine.recommendations()}
        return [p for p in self.ctx.engine.processes if p.pid in pids]

    def _review(self):
        procs = self._selected_procs()
        if not procs:
            return
        self.ctx.review_and_apply([self.ctx.engine.plan_for(p) for p in procs],
                                  "Proposed optimisations", source="user")

    def on_show(self):
        self._sync()
        while self.modes_box.count():
            it = self.modes_box.takeAt(0)
            if it.widget():
                it.widget().deleteLater()
        for m in MODES:
            plan = self.ctx.engine.plan_mode(m)
            if m == "smart":
                text = "Smart: uses your current power settings (no power changes)."
            elif plan.changes:
                text = f"{MODE_LABELS[m]}: " + "; ".join(
                    f"{c.label} {c.original_text} → {c.new_text}" for c in plan.changes)
            else:
                text = f"{MODE_LABELS[m]}: no power changes " + (
                    f"({plan.notes[0]})" if plan.notes else "needed on this PC.")
            self.modes_box.addWidget(label("•  " + text + "  ·  Not applied", color=theme.TEXT3,
                                           wrap=True))
