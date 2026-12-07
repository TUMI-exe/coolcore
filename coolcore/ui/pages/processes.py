from __future__ import annotations

from PySide6.QtCore import QAbstractTableModel, QModelIndex, QRectF, QSortFilterProxyModel, Qt
from PySide6.QtGui import QBrush, QColor, QFont, QPainter
from PySide6.QtWidgets import (QAbstractItemView, QHBoxLayout, QHeaderView, QLineEdit, QMenu,
                               QMessageBox, QPushButton, QStyledItemDelegate, QTableView)

from .. import theme
from ..widgets import Card, fmt_bytes, label, section_header
from .base import Page

COLS = ["Application", "CPU", "RAM", "PID", "Efficiency", "Priority", "Status"]


class ProcessModel(QAbstractTableModel):
    def __init__(self, engine):
        super().__init__()
        self.engine = engine
        self.rows = []
        self.approved = set()
        self.active = set()

    def set_rows(self, rows):
        self.approved = self.engine.settings.approved_exes()
        self.active = set(self.engine.restricted)
        self.beginResetModel()
        self.rows = rows
        self.endResetModel()

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.rows)

    def columnCount(self, parent=QModelIndex()):
        return len(COLS)

    def headerData(self, section, orientation, role=Qt.DisplayRole):
        if orientation == Qt.Horizontal and role == Qt.DisplayRole:
            return COLS[section]
        if role == Qt.TextAlignmentRole and section in (1, 2, 3):
            return int(Qt.AlignRight | Qt.AlignVCenter)
        return None

    def efficiency_text(self, p):
        if p.pid in self.active:
            return "On · CoolCore"
        if p.efficiency:
            return "On · Windows"
        if p.efficiency is None:
            return "—"
        return "Off"

    def status_text(self, p):
        if p.lock:
            return {"Essential Windows process": "Essential", "Security software": "Security",
                    "Audio / ASIO component": "Audio", "Hardware driver or utility": "Driver",
                    "CoolCore itself": "CoolCore"}.get(p.lock, "Locked")
        if p.protected:
            return "Game" if p.game else "Protected"
        if p.foreground:
            return "In use"
        if p.name.lower() in self.approved:
            return "Approved"
        return ""

    def data(self, index, role=Qt.DisplayRole):
        p = self.rows[index.row()]
        c = index.column()
        if role == Qt.DisplayRole:
            return [p.name, f"{p.cpu:.1f}%", fmt_bytes(p.mem), str(p.pid),
                    self.efficiency_text(p), p.priority_label, self.status_text(p)][c]
        if role == Qt.UserRole:  # sort key
            return [p.name.lower(), p.cpu, p.mem, p.pid, self.efficiency_text(p),
                    str(p.priority_label), self.status_text(p)][c]
        if role == Qt.UserRole + 1:
            return p
        if role == Qt.TextAlignmentRole and c in (1, 2, 3):
            return int(Qt.AlignRight | Qt.AlignVCenter)
        if role == Qt.ForegroundRole:
            if c == 1:
                return QBrush(QColor(theme.status_color(p.cpu, 15, 40) if p.cpu >= 1 else theme.TEXT3))
            if c in (3, 5):
                return QBrush(QColor(theme.TEXT3))
        if role == Qt.FontRole and c == 0:
            return theme.font(13, QFont.DemiBold)
        return None


class BadgeDelegate(QStyledItemDelegate):
    COLORS = {
        "On · CoolCore": theme.LIME, "On · Windows": theme.TURQ, "Essential": theme.CYAN,
        "Security": theme.CYAN, "Protected": theme.PINK, "Game": theme.PINK,
        "In use": theme.CORAL, "Audio": theme.CYAN, "Driver": theme.CYAN, "CoolCore": theme.CYAN,
        "Approved": theme.LIME,
    }

    def paint(self, painter: QPainter, option, index):
        text = index.data(Qt.DisplayRole)
        colors = self.COLORS.get(text)
        if not colors:
            return super().paint(painter, option, index)
        painter.save()
        painter.setRenderHint(QPainter.Antialiasing)
        f = theme.font(11, QFont.Bold)
        painter.setFont(f)
        w = painter.fontMetrics().horizontalAdvance(text) + 20
        r = QRectF(option.rect.left() + 6, option.rect.center().y() - 11, w, 22)
        painter.setPen(Qt.NoPen)
        painter.setBrush(QBrush(theme.gradient(r, colors)))
        painter.drawRoundedRect(r, 11, 11)
        painter.setPen(QColor(theme.BG if colors is theme.LIME else "#FFFFFF"))
        painter.drawText(r, Qt.AlignCenter, text)
        painter.restore()


class ProcessesPage(Page):
    needs_processes = True

    def __init__(self, ctx, parent=None):
        super().__init__(ctx, parent)
        self.lay.addWidget(section_header(
            "Process Manager",
            "Everything CoolCore can see running. Essential Windows processes, security software, "
            "audio / ASIO components and drivers are locked and can't be changed or closed."))
        bar = QHBoxLayout()
        bar.setSpacing(10)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search apps…")
        self.search.setClearButtonEnabled(True)
        self.search.setMinimumWidth(260)
        bar.addWidget(self.search)
        bar.addStretch(1)
        self.count = label("", color=theme.TEXT2)
        bar.addWidget(self.count)
        self.b_eff = QPushButton("Efficiency mode")
        self.b_eff.setProperty("kind", "cyan")
        self.b_restore = QPushButton("Restore normal")
        self.b_protect = QPushButton("Protect")
        self.b_approve = QPushButton("Allow auto")
        self.b_approve.setToolTip("Add to the allowlist for automatic optimisation")
        self.b_close = QPushButton("Close app…")
        self.b_close.setProperty("kind", "danger")
        for b in (self.b_eff, self.b_restore, self.b_protect, self.b_approve, self.b_close):
            b.setCursor(Qt.PointingHandCursor)
            bar.addWidget(b)
        self.lay.addLayout(bar)

        card = Card(margins=14)
        self.model = ProcessModel(ctx.engine)
        self.proxy = QSortFilterProxyModel(self)
        self.proxy.setSourceModel(self.model)
        self.proxy.setSortRole(Qt.UserRole)
        self.proxy.setFilterCaseSensitivity(Qt.CaseInsensitive)
        self.proxy.setFilterKeyColumn(0)
        self.table = QTableView()
        self.table.setModel(self.proxy)
        self.table.setSortingEnabled(True)
        self.table.sortByColumn(1, Qt.DescendingOrder)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.table.verticalHeader().hide()
        self.table.verticalHeader().setDefaultSectionSize(44)
        self.table.setShowGrid(False)
        self.table.setMinimumHeight(520)
        self.table.setContextMenuPolicy(Qt.CustomContextMenu)
        self.table.customContextMenuRequested.connect(self._menu)
        hh = self.table.horizontalHeader()
        hh.setSectionResizeMode(0, QHeaderView.Stretch)
        for i, w in enumerate([0, 90, 110, 80, 150, 130, 130]):
            if i:
                hh.setSectionResizeMode(i, QHeaderView.Interactive)
                self.table.setColumnWidth(i, w)
        hh.setHighlightSections(False)
        self.badges = BadgeDelegate(self.table)
        self.table.setItemDelegateForColumn(4, self.badges)
        self.table.setItemDelegateForColumn(6, self.badges)
        card.lay.addWidget(self.table)
        self.lay.addWidget(card, 1)
        self.note = label("CPU is shown as a share of your whole processor. Efficiency mode uses "
                          "Windows EcoQoS plus a lower priority; it ends when the app closes or "
                          "you restore it.", color=theme.TEXT2, wrap=True)
        self.lay.addWidget(self.note)

        self.search.textChanged.connect(self.proxy.setFilterFixedString)
        self.b_eff.clicked.connect(self._efficiency)
        self.b_restore.clicked.connect(self._restore)
        self.b_protect.clicked.connect(self._protect)
        self.b_close.clicked.connect(self._close)
        self.b_approve.clicked.connect(self._approve)
        ctx.engine.safe_mode_changed.connect(lambda _on: self._update_buttons())
        self.table.selectionModel().selectionChanged.connect(lambda *_: self._update_buttons())
        ctx.engine.processes_updated.connect(self._on_processes)
        self._update_buttons()

    def _on_processes(self, plist):
        if not self.isVisible():
            return
        selected = {p.pid for p in self.selected()}
        scroll = self.table.verticalScrollBar().value()
        self.model.set_rows(plist)
        self.count.setText(f"{len(plist)} processes")
        if selected:
            sm = self.table.selectionModel()
            for r in range(self.proxy.rowCount()):
                p = self.proxy.index(r, 0).data(Qt.UserRole + 1)
                if p.pid in selected:
                    sm.select(self.proxy.index(r, 0),
                              sm.SelectionFlag.Select | sm.SelectionFlag.Rows)
        self.table.verticalScrollBar().setValue(scroll)
        self._update_buttons()

    def selected(self):
        out = []
        for idx in self.table.selectionModel().selectedRows():
            p = idx.data(Qt.UserRole + 1)
            if p is not None:
                out.append(p)
        return out

    def _update_buttons(self):
        sel = self.selected()
        unlocked = [p for p in sel if not p.locked]
        safe = self.ctx.engine.safe_mode
        self.b_eff.setText("Preview efficiency" if safe else "Efficiency mode…")
        self.b_eff.setEnabled(bool([p for p in unlocked if not p.protected]))
        self.b_restore.setEnabled(any(p.pid in self.model.active for p in sel))
        self.b_protect.setEnabled(bool(unlocked))
        self.b_approve.setEnabled(bool([p for p in unlocked if not p.protected]))
        self.b_close.setEnabled(len(unlocked) == 1 and not safe)
        self.b_close.setToolTip("Not available in Safe Test Mode" if safe else "")

    def _efficiency(self):
        plans = [self.ctx.engine.plan_for(p) for p in self.selected() if not p.locked]
        if plans:
            self.ctx.review_and_apply(plans, "Efficiency mode", source="user")

    def _restore(self):
        for p in self.selected():
            if p.pid in self.model.active:
                self.ctx.restore_app(p.pid)

    def _approve(self):
        names = sorted({p.name for p in self.selected() if not p.locked and not p.protected})
        if not names:
            return
        if QMessageBox.question(
                self, "Allow automatic optimisation",
                "Allow CoolCore to put these apps into efficiency mode automatically when they keep "
                "using a lot of CPU in the background?\n\n" + "\n".join(names) +
                "\n\nThey are never restricted while you are using them, and automatic "
                "optimisation stays off until you enable it.") != QMessageBox.Yes:
            return
        for n in names:
            if self.ctx.settings.approve_app(n):
                self.ctx.storage.log("Settings", f"You approved {n} for automatic optimisation.")
        self.ctx.protected_changed()

    def _protect(self):
        for p in self.selected():
            if p.locked:
                continue
            if self.ctx.settings.add_protected(p.name, p.name):
                self.ctx.storage.log("Settings", f"Added {p.name} to protected apps.")
            if p.pid in self.model.active:
                self.ctx.engine.restore_pid(p.pid, reason="you added it to protected apps")
        self.ctx.protected_changed()

    def _close(self):
        sel = [p for p in self.selected() if not p.locked]
        if len(sel) == 1:
            self.ctx.confirm_close(sel[0])

    def _menu(self, pos):
        sel = self.selected()
        if not sel:
            return
        m = QMenu(self)
        m.addAction(self.b_eff.text(), self._efficiency).setEnabled(self.b_eff.isEnabled())
        m.addAction("Restore normal performance", self._restore).setEnabled(self.b_restore.isEnabled())
        m.addAction("Add to protected apps", self._protect).setEnabled(self.b_protect.isEnabled())
        m.addAction("Allow automatic optimisation", self._approve).setEnabled(self.b_approve.isEnabled())
        m.addSeparator()
        m.addAction("Close app…", self._close).setEnabled(self.b_close.isEnabled())
        m.exec(self.table.viewport().mapToGlobal(pos))

    def on_show(self):
        if self.ctx.engine.processes:
            self._on_processes(self.ctx.engine.processes)
