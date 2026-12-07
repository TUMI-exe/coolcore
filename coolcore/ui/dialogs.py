"""Review / approval, report and safety dialogs (same visual language as the app)."""
from __future__ import annotations

import datetime as dt

from PySide6.QtCore import Qt
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (QCheckBox, QDialog, QFrame, QHBoxLayout, QPushButton, QScrollArea,
                               QVBoxLayout, QWidget)

from . import theme
from .widgets import label

SAFETY_TEXT = [
    ("What CoolCore changes", "Only per-app efficiency mode (Windows EcoQoS) and process priority, "
     "standard options of your active power plan (power mode, maximum processor state, turbo "
     "boost) and the Task Manager startup switch. Each change is shown to you first, recorded, "
     "verified and can be undone."),
    ("What CoolCore never does", "Delete files, touch Windows system files, disable antivirus, "
     "Windows Defender or Windows Update, change BIOS settings, CPU voltage or clocks, install "
     "drivers, clean the registry, force-clear RAM, close apps automatically, disable essential "
     "services, interfere with audio drivers or override hardware thermal protection."),
    ("Possible disadvantages", "Apps in efficiency mode can be slower in the background, and "
     "audio or video from them could stutter. Cooling and Battery Saver modes make demanding work "
     "slower. If anything feels wrong, press STOP & RESTORE."),
    ("Recovery", "Every change is written to a recovery journal before it is applied. After a "
     "crash CoolCore offers to restore it on the next start. Restoring never overwrites a value "
     "that you or Windows changed afterwards."),
]


def _frame(dlg: QDialog, title: str, subtitle: str = ""):
    dlg.setWindowTitle(title)
    dlg.setMinimumWidth(640)
    dlg.setStyleSheet(f"QDialog {{ background: {theme.BG}; }}")
    outer = QVBoxLayout(dlg)
    outer.setContentsMargins(28, 26, 28, 22)
    outer.setSpacing(14)
    t = label(title, size=28, weight=QFont.ExtraBold, display=True)
    outer.addWidget(t)
    if subtitle:
        outer.addWidget(label(subtitle, color=theme.TEXT3, wrap=True))
    scroll = QScrollArea()
    scroll.setWidgetResizable(True)
    scroll.setFrameShape(QFrame.NoFrame)
    body = QWidget()
    body.setObjectName("Root")
    lay = QVBoxLayout(body)
    lay.setContentsMargins(0, 0, 6, 0)
    lay.setSpacing(12)
    scroll.setWidget(body)
    outer.addWidget(scroll, 1)
    buttons = QHBoxLayout()
    buttons.addStretch(1)
    outer.addLayout(buttons)
    return lay, buttons


def _card():
    f = QFrame()
    f.setProperty("card", True)
    lay = QVBoxLayout(f)
    lay.setContentsMargins(20, 16, 20, 16)
    lay.setSpacing(6)
    return f, lay


class ReviewDialog(QDialog):
    """Shows proposed changes. In preview mode nothing can be applied."""

    def __init__(self, parent, plans, title, subtitle="", preview=False):
        super().__init__(parent)
        self.plans = plans
        self.checks = []
        lay, buttons = _frame(self, title, subtitle)
        for plan in plans:
            card, cl = _card()
            head = QHBoxLayout()
            if not preview and plan.eligible and not plan.empty:
                cb = QCheckBox()
                cb.setChecked(True)
                self.checks.append((cb, plan))
                head.addWidget(cb)
            head.addWidget(label(plan.title, size=17, weight=QFont.Bold, display=True), 1)
            status = "Not applied" if preview else ("Ready to apply" if plan.eligible and not plan.empty
                                                    else "Not eligible")
            head.addWidget(label(status, color=theme.LIME[1] if status == "Ready to apply"
                                 else theme.TEXT2))
            cl.addLayout(head)
            if not plan.eligible or plan.empty:
                cl.addWidget(label(plan.reason or "Nothing would change.", color=theme.TEXT2,
                                   wrap=True))
            for c in plan.changes:
                cl.addWidget(label(f"•  {c.label}:  {c.original_text}  →  {c.new_text}", wrap=True))
            if plan.benefit and plan.changes:
                cl.addWidget(label(f"Potential benefit: {plan.benefit}", color=theme.TURQ[1],
                                   wrap=True))
            for d in plan.disadvantages:
                cl.addWidget(label(f"Disadvantage: {d}", color=theme.CORAL[1], wrap=True))
            for n in plan.notes:
                cl.addWidget(label(n, color=theme.TEXT2, wrap=True))
            lay.addWidget(card)
        lay.addStretch(1)
        cancel = QPushButton("Close" if preview or not self.checks else "Cancel")
        cancel.clicked.connect(self.reject)
        buttons.addWidget(cancel)
        if not preview and self.checks:
            ok = QPushButton("Approve && apply")
            ok.setProperty("kind", "primary")
            ok.clicked.connect(self.accept)
            buttons.addWidget(ok)
        self.resize(720, min(760, 220 + 170 * max(1, len(plans))))

    def approved(self):
        return [p for cb, p in self.checks if cb.isChecked()]


def review(parent, plans, title, subtitle="", preview=False):
    """Returns the approved plans (empty list if cancelled or preview)."""
    dlg = ReviewDialog(parent, plans, title, subtitle, preview)
    if dlg.exec() == QDialog.Accepted:
        return dlg.approved()
    return []


class ReportDialog(QDialog):
    def __init__(self, parent, title, report, subtitle=""):
        super().__init__(parent)
        lay, buttons = _frame(self, title, subtitle)
        sections = [("Applied", report.applied, theme.LIME[1]),
                    ("Restored", report.restored, theme.LIME[1]),
                    ("Left unchanged", report.skipped, theme.CYAN[0]),
                    ("Could not be completed", report.failed, theme.CORAL[0])]
        any_rows = False
        for name, rows, color in sections:
            if not rows:
                continue
            any_rows = True
            card, cl = _card()
            cl.addWidget(label(f"{name} ({len(rows)})", size=16, weight=QFont.Bold, color=color))
            for r in rows:
                cl.addWidget(label(f"•  {r}", wrap=True))
            lay.addWidget(card)
        if not any_rows:
            lay.addWidget(label("CoolCore had not changed anything, so there was nothing to restore.",
                                color=theme.TEXT3, wrap=True))
        lay.addStretch(1)
        ok = QPushButton("OK")
        ok.setProperty("kind", "primary")
        ok.clicked.connect(self.accept)
        buttons.addWidget(ok)
        self.resize(680, 520)


def show_report(parent, title, report, subtitle=""):
    ReportDialog(parent, title, report, subtitle).exec()


class RecoveryDialog(QDialog):
    def __init__(self, parent, entries):
        super().__init__(parent)
        lay, buttons = _frame(
            self, "Unfinished changes found",
            "CoolCore did not close normally last time. These changes from the recovery journal "
            "may still be active. Restoring only resets values that CoolCore set and that nobody "
            "has changed since.")
        card, cl = _card()
        for e in entries:
            when = dt.datetime.fromtimestamp(e["created"]).strftime("%d %b %H:%M")
            cl.addWidget(label(f"•  {when}  {e['label']}  (status: {e['status']})", wrap=True))
        lay.addWidget(card)
        lay.addStretch(1)
        later = QPushButton("Review later")
        later.clicked.connect(self.reject)
        buttons.addWidget(later)
        ok = QPushButton("Restore now")
        ok.setProperty("kind", "primary")
        ok.clicked.connect(self.accept)
        buttons.addWidget(ok)
        self.resize(680, 480)


class SafetyDialog(QDialog):
    def __init__(self, parent):
        super().__init__(parent)
        lay, buttons = _frame(self, "Before you leave Safe Test Mode",
                              "Please read how CoolCore keeps your computer safe.")
        for head, text in SAFETY_TEXT:
            card, cl = _card()
            cl.addWidget(label(head, size=16, weight=QFont.Bold))
            cl.addWidget(label(text, color=theme.TEXT3, wrap=True))
            lay.addWidget(card)
        self.ack = QCheckBox("I have read this. Nothing will be changed without my approval.")
        lay.addWidget(self.ack)
        lay.addStretch(1)
        cancel = QPushButton("Stay in Safe Test Mode")
        cancel.clicked.connect(self.reject)
        buttons.addWidget(cancel)
        self.ok = QPushButton("Leave Safe Test Mode")
        self.ok.setProperty("kind", "primary")
        self.ok.setEnabled(False)
        self.ack.toggled.connect(self.ok.setEnabled)
        self.ok.clicked.connect(self.accept)
        buttons.addWidget(self.ok)
        self.resize(700, 640)
