"""Application entry point: wires monitoring, optimiser, UI and the system tray."""
from __future__ import annotations

import argparse
import getpass
import json
import logging
import logging.handlers
import sys
import time

from PySide6.QtCore import QTimer, Qt
from PySide6.QtGui import QAction
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtWidgets import QApplication, QMenu, QMessageBox, QSystemTrayIcon

from . import APP_NAME, APP_VERSION, winapi
from .config import MODE_LABELS, MODES, Settings
from .journal import Journal
from .monitor import Monitor
from .optimizer import OptimizerEngine
from .paths import data_dir
from .storage import Storage
from .thermal import CRITICAL, WARNING

log = logging.getLogger("coolcore")
MUTEX_NAME = "CoolCoreAppMutex"   # also used by the installer (Inno Setup AppMutex)


def setup_logging(debug: bool):
    handler = logging.handlers.RotatingFileHandler(
        data_dir() / "coolcore.log", maxBytes=512_000, backupCount=1, encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    root = logging.getLogger()
    root.addHandler(handler)
    root.setLevel(logging.DEBUG if debug else logging.INFO)


class HistoryRecorder:
    """Averages live samples into one row per 10 s and writes them in batches
    once a minute (few, small disk writes)."""

    def __init__(self, storage: Storage, settings: Settings):
        self.storage, self.settings = storage, settings
        self.buf: list = []
        self.rows: list = []
        self.last_row = time.time()
        self.last_flush = time.time()
        self.last_prune = 0.0

    def add(self, snap):
        self.buf.append(snap)
        now = snap.ts
        if now - self.last_row >= 10:
            def avg(attr):
                vals = [getattr(s, attr) for s in self.buf if getattr(s, attr) is not None]
                return sum(vals) / len(vals) if vals else None
            self.rows.append((now, {
                "cpu": avg("cpu"), "ram": avg("ram_percent"), "cpu_temp": avg("cpu_temp"),
                "gpu": avg("gpu_usage"), "gpu_temp": avg("gpu_temp"), "disk": avg("disk_percent"),
                "battery": avg("battery_percent")}))
            self.buf.clear()
            self.last_row = now
        if now - self.last_flush >= 60:
            self.flush()
        if now - self.last_prune > 3600:
            self.last_prune = now
            self.storage.prune(int(self.settings.get("history_retention_days", 7)))

    def flush(self):
        self.storage.add_history_many(self.rows)
        self.rows = []
        self.last_flush = time.time()


class CoolCoreApp:
    def __init__(self, qapp: QApplication, args):
        from .ui import theme
        from .ui.main_window import MainWindow, make_app_icon

        self.qapp = qapp
        self.args = args
        self._quitting = False
        theme.load_fonts()
        qapp.setStyleSheet(theme.qss())
        qapp.setFont(theme.font(14))

        self.settings = Settings()
        self.storage = Storage()
        self.journal = Journal()
        self.monitor = Monitor(self.settings)
        self.engine = OptimizerEngine(self.settings, self.storage, self.monitor, self.journal)
        self.history = HistoryRecorder(self.storage, self.settings)

        self.window = MainWindow(self)
        self.window.close_requested.connect(self.on_close_requested)
        self.window.visibility_changed.connect(self.monitor.set_visible)

        self.monitor.snapshot.connect(self.on_snapshot)
        self.engine.notify.connect(self.notify)
        self.engine.thermal_changed.connect(self._update_tray_icon)
        self.engine.mode_changed.connect(lambda _m: self._sync_tray_modes())
        self.engine.safe_mode_changed.connect(lambda _on: self._sync_tray_modes())

        self._make_icon = make_app_icon
        self.tray = None
        if QSystemTrayIcon.isSystemTrayAvailable():
            self._build_tray()

        qapp.aboutToQuit.connect(self._shutdown)
        qapp.commitDataRequest.connect(lambda _m: self._shutdown())  # Windows sign-out

        first = self.settings.get("first_run", True)
        self.first_launch = first
        self.storage.log("Settings", f"CoolCore {APP_VERSION} started"
                         + (" for the first time in Safe Test Mode; no system settings have "
                            "been changed" if first else "")
                         + (" (as administrator)." if winapi.is_admin() else "."))
        self.monitor.start()
        self.engine.start()

        start_hidden = (args.minimised or self.settings.get("start_minimised", False)) and not first
        if start_hidden and self.tray is not None:
            self.monitor.set_visible(False)
        else:
            self.window.show()
        if first:
            self.settings.set("first_run", False)
        if self.engine.pending_recovery:
            QTimer.singleShot(800, self._offer_recovery)

    # ------------------------------------------------------------------ tray
    def _build_tray(self):
        self.tray = QSystemTrayIcon(self._make_icon(), self.qapp)
        self.tray.setToolTip(APP_NAME)
        menu = QMenu()
        menu.addAction("Open CoolCore", self.show_window)
        menu.addAction("Optimise My PC", self._tray_optimise)
        menu.addSeparator()
        self.mode_actions = {}
        for m in MODES:
            a = QAction(f"{MODE_LABELS[m]} mode", menu, checkable=True)
            a.triggered.connect(lambda _=False, m=m: (self.show_window(), self.change_mode(m)))
            menu.addAction(a)
            self.mode_actions[m] = a
        menu.addSeparator()
        menu.addAction("STOP && RESTORE", lambda: (self.show_window(), self.stop_and_restore()))
        menu.addAction("Exit CoolCore", self.quit)
        self.tray_menu = menu
        self.tray.setContextMenu(menu)
        self.tray.activated.connect(self._tray_activated)
        self.tray.show()
        self._sync_tray_modes()

    def _sync_tray_modes(self):
        if self.tray is None:
            return
        for m, a in self.mode_actions.items():
            a.setChecked(m == self.engine.mode)
        self.tray.setToolTip(f"{APP_NAME} · {MODE_LABELS[self.engine.mode]} mode"
                             + (" · Safe Test Mode" if self.engine.safe_mode else ""))

    def _update_tray_icon(self, state, _msg=""):
        if self.tray is None:
            return
        from .ui import theme
        colors = theme.CORAL if state in (WARNING, CRITICAL) else theme.CYAN
        self.tray.setIcon(self._make_icon(colors))

    def _tray_activated(self, reason):
        if reason in (QSystemTrayIcon.Trigger, QSystemTrayIcon.DoubleClick):
            self.show_window()

    def _tray_optimise(self):
        self.show_window()
        self.window.navigate("dashboard")
        self.window.page("dashboard")._optimise()

    def notify(self, title, message):
        if self.tray is not None and self.settings.get("notifications", True):
            self.tray.showMessage(title, message, QSystemTrayIcon.Warning, 10000)

    def show_window(self):
        self.window.showNormal()
        self.window.raise_()
        self.window.activateWindow()

    def on_close_requested(self):
        if self.settings.get("close_to_tray", True) and self.tray is not None:
            self.window.hide()
            if not getattr(self, "_tray_hint", False):
                self.tray.showMessage(APP_NAME, "CoolCore is still monitoring in the tray. "
                                      "Right-click the icon to exit.",
                                      QSystemTrayIcon.Information, 4000)
                self._tray_hint = True
        else:
            self.quit()

    # ------------------------------------------------------------------ data
    def on_snapshot(self, snap):
        self.engine.on_snapshot(snap)
        self.history.add(snap)
        self.window.on_snapshot(snap)

    # --------------------------------------------------------- context API
    def navigate(self, key):
        self.window.navigate(key)

    def review_and_apply(self, plans, title, source="user"):
        """Show proposed changes; apply only what the user approves. Returns a Report or None."""
        from .ui import dialogs
        if self.engine.safe_mode:
            dialogs.review(self.window, plans, title,
                           "Safe Test Mode is on, so this is a preview. Status: not applied.",
                           preview=True)
            return None
        approved = dialogs.review(self.window, plans, title,
                                  "Review each change. Nothing is applied unless you approve it.")
        if not approved:
            return None
        rep = self.engine.apply_plans(approved, source)
        dialogs.show_report(self.window, "Result", rep,
                            "Each change was verified after it was applied.")
        return rep

    def change_mode(self, mode):
        from .ui import dialogs
        if mode == self.engine.mode and not self.engine.safe_mode:
            return
        plan = self.engine.plan_mode(mode)
        title = f"Switch to {MODE_LABELS[mode]} mode"
        if self.engine.safe_mode:
            dialogs.review(self.window, [plan], title,
                           "Safe Test Mode is on, so this is a preview. Status: not applied.",
                           preview=True)
            return
        if not plan.empty:
            if not dialogs.review(self.window, [plan], title,
                                  "These Windows power settings will change. Your current values "
                                  "are recorded so they can be restored."):
                return
        rep = self.engine.apply_mode(mode, plan)
        if rep.applied or rep.failed or rep.restored or rep.skipped:
            dialogs.show_report(self.window, f"{MODE_LABELS[mode]} mode", rep)

    def restore_app(self, pid):
        from .ui import dialogs
        rep = self.engine.restore_pid(pid, reason="you asked for it")
        dialogs.show_report(self.window, "Restoration report", rep)

    def stop_and_restore(self):
        from .ui import dialogs
        rep = self.engine.emergency_restore()
        dialogs.show_report(self.window, "STOP & RESTORE report", rep,
                            "Automatic optimisation has been stopped. Values that you or Windows "
                            "changed after CoolCore set them were left as they are.")

    def ask_auto_cooling_consent(self) -> bool:
        snap = self.engine.last_snapshot
        if snap is None or snap.cpu_temp is None:
            QMessageBox.information(self.window, APP_NAME,
                                    "Automatic Cooling Mode needs a temperature sensor, and none "
                                    "is available. Temperature-based automatic actions stay off.")
            return False
        if self.engine.auto_blockers():
            QMessageBox.information(self.window, APP_NAME, "First complete these steps:\n\n• "
                                    + "\n• ".join(self.engine.auto_blockers()))
            return False
        plan = self.engine.plan_mode("cooling")
        details = "\n".join(f"• {c.label}: {c.original_text} → {c.new_text}" for c in plan.changes) \
            or "• No power changes are needed on this PC."
        ok = QMessageBox.question(
            self.window, "Allow automatic Cooling Mode?",
            "When the CPU stays above your warning temperature, CoolCore will apply:\n\n"
            + details + "\n\nIt switches back when temperatures stabilise. Originals are journaled "
            "and restored. Allow this?") == QMessageBox.Yes
        self.settings.set("power_changes_consent", ok)
        self.storage.log("Settings", "You " + ("allowed" if ok else "declined")
                         + " automatic Cooling Mode power changes.")
        return ok

    def _offer_recovery(self):
        from .ui import dialogs
        entries = self.engine.pending_recovery
        if not entries:
            return
        self.show_window()
        dlg = dialogs.RecoveryDialog(self.window, entries)
        if dlg.exec():
            rep = self.engine.changes.restore(entries)
            self.engine.pending_recovery = []
            self.engine.changed.emit()
            dialogs.show_report(self.window, "Recovery report", rep)
        else:
            self.storage.log("Restore", f"{len(entries)} unfinished change(s) from the previous "
                                        "session are listed on the Recovery page.")

    def protected_changed(self):
        for p in self.engine.processes:
            p.protected = self.engine.is_user_protected(p)
        if "protected" in self.window.pages:
            self.window.pages["protected"].reload()

    def settings_changed(self):
        self.engine.settings_changed()
        self.monitor.refresh_settings()

    def confirm_close(self, p) -> bool:
        from .processes import close_process
        if p.locked or self.engine.safe_mode:
            QMessageBox.information(self.window, APP_NAME,
                                    f"{p.name} can't be closed: " + (p.lock or "Safe Test Mode is on")
                                    + ".")
            return False
        box = QMessageBox(self.window)
        box.setWindowTitle("Close app")
        box.setText(f"Close {p.name} (PID {p.pid})?")
        box.setInformativeText("Any unsaved work in this app may be lost. CoolCore asks the app to "
                               "close normally; it never closes apps without your permission.")
        box.setStandardButtons(QMessageBox.Yes | QMessageBox.Cancel)
        box.setDefaultButton(QMessageBox.Cancel)
        if box.exec() != QMessageBox.Yes:
            return False
        res = close_process(p.pid, p.create_time)
        self.storage.log("Close" if res.ok else "Limitation",
                         f"Closed {p.name} (PID {p.pid}) after you confirmed." if res.ok
                         else f"Could not close {p.name}: {res.message}")
        if not res.ok:
            QMessageBox.warning(self.window, APP_NAME, res.message)
        return res.ok

    def relaunch_admin(self):
        if winapi.relaunch_as_admin():
            self.quit()
        else:
            QMessageBox.information(self.window, APP_NAME,
                                    "CoolCore was not restarted (administrator permission was "
                                    "not granted).")

    def restore_defaults(self):
        from .ui import dialogs
        rep = self.engine.emergency_restore()
        self.settings.reset(keep_protected=True)
        self.engine.set_safe_mode(True)
        self.engine.settings_changed()
        self.monitor.refresh_settings()
        self.storage.log("Restore", "Restored defaults: changes restored, Safe Test Mode on, "
                                    "settings reset.")
        dialogs.show_report(self.window, "Defaults restored", rep,
                            "Safe Test Mode is on again and CoolCore's settings were reset.")
        QTimer.singleShot(0, lambda: self.window.rebuild_page("settings"))

    # ------------------------------------------------------------------ exit
    def quit(self):
        self._shutdown()
        self.qapp.quit()

    def _shutdown(self):
        if self._quitting:
            return
        self._quitting = True
        try:
            self.engine.shutdown()
            self.history.flush()
            self.storage.log("Settings", "CoolCore exited.")
        except Exception:
            log.exception("Error while restoring on exit")
        self.monitor.stop()
        if self.tray is not None:
            self.tray.hide()


# ---------------------------------------------------------------------------
# Command-line helpers (used by the installer / uninstaller)
# ---------------------------------------------------------------------------
def headless_restore(remove_autostart: bool) -> int:
    """Restore every journaled change without starting the UI."""
    from .changes import ChangeManager
    storage = Storage()
    journal = Journal()
    cm = ChangeManager(journal, log_fn=storage.log)
    rep = cm.restore_all()
    storage.log("Restore", f"Restore helper: {len(rep.restored)} restored, "
                           f"{len(rep.skipped)} left unchanged, {len(rep.failed)} failed.")
    if remove_autostart:
        from . import startup
        startup.set_coolcore_autostart(False)
    report = {"restored": rep.restored, "skipped": rep.skipped, "failed": rep.failed}
    (data_dir() / "last_restore_report.json").write_text(json.dumps(report, indent=2),
                                                         encoding="utf-8")
    storage.close()
    return 0 if not rep.failed else 2


def _create_mutex():
    if sys.platform != "win32":
        return None
    import ctypes
    return ctypes.windll.kernel32.CreateMutexW(None, False, MUTEX_NAME)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="coolcore")
    parser.add_argument("--minimised", "--minimized", action="store_true",
                        help="start hidden in the system tray")
    parser.add_argument("--debug", action="store_true")
    parser.add_argument("--restore-and-exit", action="store_true",
                        help="restore every change CoolCore made, then exit")
    parser.add_argument("--uninstall-cleanup", action="store_true",
                        help="used by the uninstaller: restore changes, remove autostart, exit")
    parser.add_argument("--selftest", metavar="JSON", help="run a timed self-test and write a report")
    parser.add_argument("--selftest-seconds", type=int, default=60)
    parser.add_argument("--screenshot", metavar="DIR", help=argparse.SUPPRESS)
    args = parser.parse_args(argv if argv is not None else sys.argv[1:])
    setup_logging(args.debug)

    server_name = f"CoolCore-{getpass.getuser()}"

    if args.restore_and_exit or args.uninstall_cleanup:
        # If CoolCore is running, ask it to restore and quit; then restore anything left.
        from PySide6.QtCore import QCoreApplication
        _core = QCoreApplication.instance() or QCoreApplication(sys.argv[:1])  # noqa: F841
        sock = QLocalSocket()
        sock.connectToServer(server_name)
        if sock.waitForConnected(500):
            sock.write(b"restore-exit")
            sock.flush()
            sock.waitForBytesWritten(500)
            sock.waitForDisconnected(15000)
            time.sleep(1.0)
        return headless_restore(remove_autostart=args.uninstall_cleanup)

    if sys.platform == "win32":
        try:  # taskbar groups CoolCore under its own icon
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("ArtfulImages.CoolCore")
        except Exception:
            pass

    QApplication.setHighDpiScaleFactorRoundingPolicy(Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
    qapp = QApplication(sys.argv[:1])
    qapp.setApplicationName(APP_NAME)
    qapp.setOrganizationName("Artful Images")
    qapp.setQuitOnLastWindowClosed(False)

    # Single instance: a second launch just brings the first window forward.
    sock = QLocalSocket()
    sock.connectToServer(server_name)
    if sock.waitForConnected(300):
        sock.write(b"show")
        sock.flush()
        sock.waitForBytesWritten(300)
        return 0
    QLocalServer.removeServer(server_name)
    server = QLocalServer()
    server.listen(server_name)
    _mutex = _create_mutex()  # noqa: F841  (kept alive for the installer's AppMutex check)

    app = CoolCoreApp(qapp, args)

    def on_connection():
        conn = server.nextPendingConnection()
        if not conn:
            return

        def read():
            msg = bytes(conn.readAll().data())
            if b"restore-exit" in msg:
                app.quit()
            else:
                app.show_window()
        conn.readyRead.connect(read)
    server.newConnection.connect(on_connection)

    if args.screenshot:
        from .tools_screenshot import schedule_screenshots
        schedule_screenshots(app, args.screenshot)
    if args.selftest:
        from .selftest import schedule_selftest
        schedule_selftest(app, args.selftest, args.selftest_seconds)

    return qapp.exec()
