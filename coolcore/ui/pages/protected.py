from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (QComboBox, QHBoxLayout, QLineEdit, QPushButton, QVBoxLayout,
                               QWidget)

from ... import safety
from .. import icons, theme
from ..widgets import Card, Toggle, hline, label, section_header
from .base import Page


class ProtectedPage(Page):
    def __init__(self, ctx, parent=None):
        super().__init__(ctx, parent)
        self.lay.addWidget(section_header(
            "Protected Apps",
            "CoolCore never automatically restricts these apps. Great for music production, "
            "video editing, recording and games."))

        add = Card()
        add.lay.addWidget(label("Add an app", role="section"))
        r = QHBoxLayout()
        r.setSpacing(10)
        self.name = QLineEdit()
        self.name.setPlaceholderText("Executable name, e.g. FL64.exe")
        self.name.returnPressed.connect(self._add_typed)
        r.addWidget(self.name, 1)
        b = QPushButton("Add")
        b.setProperty("kind", "cyan")
        b.clicked.connect(self._add_typed)
        r.addWidget(b)
        add.lay.addLayout(r)
        r2 = QHBoxLayout()
        r2.setSpacing(10)
        self.running = QComboBox()
        self.running.setMinimumWidth(320)
        r2.addWidget(self.running, 1)
        b2 = QPushButton("Add running app")
        b2.setProperty("kind", "small")
        b2.clicked.connect(self._add_running)
        r2.addWidget(b2)
        add.lay.addLayout(r2)
        games = QHBoxLayout()
        gcol = QVBoxLayout()
        gcol.addWidget(label("Protect games automatically", size=15, weight=QFont.DemiBold))
        gcol.addWidget(label("Apps installed in Steam, Epic, GOG, Xbox, Riot, EA, Ubisoft and "
                             "Battle.net game folders.", color=theme.TEXT2, wrap=True))
        games.addLayout(gcol, 1)
        self.games = Toggle(ctx.settings.get("auto_detect_games", True))
        self.games.toggled.connect(lambda on: (ctx.settings.set("auto_detect_games", on),
                                               ctx.storage.log("Settings", "Automatic game protection "
                                                               + ("on." if on else "off."))))
        games.addWidget(self.games, 0, Qt.AlignVCenter)
        add.lay.addLayout(games)
        self.lay.addWidget(add)

        self.list_card = Card(spacing=4)
        self.lay.addWidget(self.list_card)
        self.allow_card = Card(spacing=4)
        self.lay.addWidget(self.allow_card)

        builtin = Card()
        builtin.lay.addWidget(label("Always protected", role="section"))
        builtin.lay.addWidget(label(
            "Essential Windows processes (" + ", ".join(sorted(
                n for n in safety.ESSENTIAL_PROCESSES if n.endswith(".exe"))[:14]) +
            ", …) and antivirus / security software (Microsoft Defender, Avast, AVG, Norton, "
            "McAfee, Kaspersky, Bitdefender, ESET, Malwarebytes and more), audio and ASIO "
            "components (audio interfaces, Focusrite, RME, MOTU, Steinberg, Universal Audio, "
            "Voicemeeter…) and hardware driver utilities are locked. CoolCore can't restrict or "
            "close them, and this can't be turned off.",
            color=theme.TEXT3, wrap=True))
        self.lay.addWidget(builtin)
        self.lay.addStretch(1)
        self.reload()

    def on_show(self):
        self.reload()
        names = sorted({p.name for p in self.ctx.engine.processes
                        if not p.locked and p.name.lower() not in self.ctx.settings.protected_exes()},
                       key=str.lower)
        self.running.clear()
        if names:
            self.running.addItems(names)
        else:
            self.running.addItem("Open this page again in a few seconds…")

    def reload(self):
        while self.list_card.lay.count():
            it = self.list_card.lay.takeAt(0)
            if it.widget():
                it.widget().deleteLater()
        apps = self.ctx.settings.get("protected_apps", [])
        self.list_card.lay.addWidget(label(f"Your protected apps ({len(apps)})", role="section"))
        running = {p.name.lower() for p in self.ctx.engine.processes}
        for a in sorted(apps, key=lambda a: a["label"].lower()):
            w = QWidget()
            row = QHBoxLayout(w)
            row.setContentsMargins(4, 8, 4, 8)
            ic = label()
            ic.setPixmap(icons.pixmap("protected", 18, theme.PINK[0]))
            row.addWidget(ic)
            col = QVBoxLayout()
            col.setSpacing(2)
            col.addWidget(label(a["label"], size=14, weight=QFont.DemiBold))
            meta = a["exe"] + ("  ·  running now" if a["exe"].lower() in running else "")
            col.addWidget(label(meta, color=theme.TEXT2))
            row.addLayout(col, 1)
            rm = QPushButton("Remove")
            rm.setProperty("kind", "ghost")
            rm.clicked.connect(lambda _=False, exe=a["exe"]: self._remove(exe))
            row.addWidget(rm)
            self.list_card.lay.addWidget(w)
        self._reload_allow()

    def _reload_allow(self):
        while self.allow_card.lay.count():
            it = self.allow_card.lay.takeAt(0)
            if it.widget():
                it.widget().deleteLater()
        apps = sorted(self.ctx.settings.get("approved_apps", []))
        self.allow_card.lay.addWidget(label(f"Approved for automatic optimisation ({len(apps)})",
                                            role="section"))
        self.allow_card.lay.addWidget(label(
            "Automatic optimisation only ever acts on these apps. Add apps from Process Manager "
            "with “Allow auto”.", color=theme.TEXT2, wrap=True))
        for exe in apps:
            w = QWidget()
            row = QHBoxLayout(w)
            row.setContentsMargins(4, 6, 4, 6)
            ic = label()
            ic.setPixmap(icons.pixmap("leaf", 18, theme.LIME[1]))
            row.addWidget(ic)
            row.addWidget(label(exe, size=14, weight=QFont.DemiBold), 1)
            rm = QPushButton("Remove")
            rm.setProperty("kind", "ghost")
            rm.clicked.connect(lambda _=False, exe=exe: self._unapprove(exe))
            row.addWidget(rm)
            self.allow_card.lay.addWidget(w)

    def _unapprove(self, exe):
        self.ctx.settings.unapprove_app(exe)
        self.ctx.storage.log("Settings", f"Removed {exe} from automatic optimisation.")
        self._reload_allow()

    def _add(self, exe):
        if self.ctx.settings.add_protected(exe):
            self.ctx.storage.log("Settings", f"Added {exe} to protected apps.")
            for pid, r in list(self.ctx.engine.restricted.items()):
                if r["name"].lower() == exe.lower():
                    self.ctx.engine.restore_pid(pid, reason="you added it to protected apps")
        self.ctx.protected_changed()

    def _add_typed(self):
        text = self.name.text().strip()
        if text:
            self._add(text)
            self.name.clear()

    def _add_running(self):
        text = self.running.currentText()
        if text and not text.startswith("Open this page"):
            self._add(text)
            self.on_show()

    def _remove(self, exe):
        self.ctx.settings.remove_protected(exe)
        self.ctx.storage.log("Settings", f"Removed {exe} from protected apps.")
        self.ctx.protected_changed()
