"""Rule-based optimisation engine (safety-first).

* Safe Test Mode (default on first launch): read-only. The engine analyses
  processes and produces recommendations whose status is "Not applied".
* Manual optimisation: every change is planned, shown to the user with its
  disadvantages, approved, applied, verified and journaled (changes.py).
* Automatic optimisation is OFF by default. It can only be enabled after the
  user has read the safety information and completed a manual test (one
  optimisation applied and restored successfully). It only ever acts on apps
  the user has explicitly approved (allowlist), never on the app in use, never
  on protected / essential / security / audio / driver processes.
* Temperature-based automatic actions are disabled when no sensor is available.
* Every action is written to the activity log with its reason.
"""
from __future__ import annotations

import logging
import time
from collections import deque

from PySide6.QtCore import QObject, Signal

from . import winapi
from .changes import ChangeManager, Plan, Report
from .config import MODE_LABELS, MODES
from .journal import Journal
from .processes import ProcInfo
from .thermal import CRITICAL, NORMAL, UNKNOWN, WARNING, ThermalGuard

log = logging.getLogger(__name__)

POWER_KINDS = {"overlay", "max_state", "boost"}
PROCESS_KINDS = {"priority", "throttling"}

MODE_RULES = {
    # threshold: % of total CPU for an approved app in the background; idle: use Low priority
    "smart": {"threshold": None, "scans": 3, "idle": False, "release_calm": True},
    "cooling": {"threshold": 8.0, "scans": 2, "idle": True, "release_calm": False},
    "performance": {"threshold": 25.0, "scans": 3, "idle": False, "release_calm": True},
    "battery": {"threshold": 5.0, "scans": 2, "idle": True, "release_calm": False},
}

MODE_DESCRIPTIONS = {
    "smart": "Uses your own Windows power settings. Recommends efficiency mode for background apps "
             "that keep using a lot of CPU.",
    "cooling": "Prioritises lower heat: lower maximum processor state, turbo boost off, Best power "
               "efficiency. Demanding apps may run slower.",
    "performance": "Prioritises demanding apps like FL Studio, Premiere Pro, Photoshop and games "
                   "with Windows' Best performance mode.",
    "battery": "Prioritises battery life: Best power efficiency and a lower CPU limit on battery.",
}

CALM_RELEASE_SECONDS = 120


class OptimizerEngine(QObject):
    changed = Signal()
    mode_changed = Signal(str)
    thermal_changed = Signal(str, str)
    notify = Signal(str, str)
    oneclick_update = Signal(object)
    processes_updated = Signal(object)
    safe_mode_changed = Signal(bool)

    def __init__(self, settings, storage, monitor, journal: Journal | None = None, ops=None):
        super().__init__()
        self.settings = settings
        self.storage = storage
        self.monitor = monitor
        self.journal = journal or Journal()
        self.changes = ChangeManager(self.journal, ops, storage.log)
        self.mode = settings.get("mode", "smart")
        self._ema: dict[int, tuple[float, int, float]] = {}
        self.processes: list[ProcInfo] = []
        self.recent: deque = deque(maxlen=900)
        self.guard = ThermalGuard()
        self._reconfigure_guard()
        self.thermal_state = UNKNOWN
        self.temporary_cooling_from: str | None = None
        self._last_auto_switch = 0.0
        self._last_heat_notice = 0.0
        self._smart_hot = False
        self._oneclick: dict | None = None
        self._calm_since: dict[int, float] = {}
        self.last_snapshot = None
        self.pending_recovery: list[dict] = []

    # ------------------------------------------------------------------ state
    @property
    def safe_mode(self) -> bool:
        return bool(self.settings.get("safe_test_mode", True))

    def auto_blockers(self) -> list[str]:
        out = []
        if self.safe_mode:
            out.append("Leave Safe Test Mode first.")
        if not self.settings.get("safety_acknowledged", False):
            out.append("Read and accept the safety information (Safe Test Mode page).")
        if not self.settings.get("manual_test_passed", False):
            out.append("Complete a manual test: optimise one app yourself, then restore it.")
        if not self.settings.get("approved_apps"):
            out.append("Approve at least one app for automatic optimisation (Process Manager).")
        return out

    @property
    def auto_active(self) -> bool:
        return bool(self.settings.get("optimiser_enabled", False)) and not self.auto_blockers()

    def set_safe_mode(self, on: bool):
        self.settings.set("safe_test_mode", on)
        if on:
            self.settings.set("optimiser_enabled", False)
        self.storage.log("Settings", "Safe Test Mode turned " + ("on: CoolCore only reads and "
                         "recommends." if on else "off: you can now approve optimisations."))
        self._update_demand()
        self.safe_mode_changed.emit(on)
        self.changed.emit()

    @property
    def restricted(self) -> dict[int, dict]:
        out = {}
        for pid, entries in self.changes.active_process_entries().items():
            first = min(entries, key=lambda e: e["created"])
            out[pid] = {"pid": pid, "name": first["target"]["name"], "since": first["created"],
                        "source": first["source"], "labels": [e["label"] for e in entries]}
        return out

    # ------------------------------------------------------------------ setup
    def start(self):
        self.pending_recovery = self.journal.active()
        self._update_demand()
        if self.safe_mode and self.mode != "smart":
            self.mode = "smart"
            self.settings.set("mode", "smart")

    def _update_demand(self):
        self.monitor.need_processes("engine", self.auto_active)

    def _reconfigure_guard(self):
        s = self.settings
        self.guard.configure(s.get("temp_warning", 85), s.get("temp_critical", 95),
                             s.get("temp_sustain_seconds", 30), s.get("temp_recover_seconds", 60),
                             s.get("temp_hysteresis", 8))

    def settings_changed(self):
        self._reconfigure_guard()
        self._update_demand()
        if not self.settings.get("optimiser_enabled", False):
            if self.changes.restore_all(kinds=PROCESS_KINDS, source="auto").restored:
                self.changed.emit()

    def _log(self, category: str, message: str):
        self.storage.log(category, message)

    def is_user_protected(self, p: ProcInfo) -> bool:
        if p.name.lower() in self.settings.protected_exes():
            return True
        return bool(self.settings.get("auto_detect_games", True) and p.game)

    def _threshold(self) -> float:
        rule = MODE_RULES[self.mode]
        if rule["threshold"] is not None:
            return rule["threshold"]
        base = float(self.settings.get("heavy_cpu_threshold", 15))
        return base * 0.6 if self._smart_hot else base

    def _foreground_names(self) -> set[str]:
        fg = winapi.foreground_pid()
        if not fg:
            return set()
        return {p.name.lower() for p in self.processes if p.pid == fg}

    # --------------------------------------------------------- snapshot loop
    def on_snapshot(self, snap):
        self.last_snapshot = snap
        self.recent.append((snap.ts, snap.cpu, snap.ram_percent, snap.cpu_temp))
        self._check_foreground()
        if snap.processes is not None:
            for p in snap.processes:
                p.protected = self.is_user_protected(p)
            self.processes = snap.processes
            self._update_ema(snap.processes)
            if self.auto_active:
                self._evaluate(snap.processes)
            self.processes_updated.emit(snap.processes)
            if self._oneclick:
                self._oneclick_on_scan()
        self._thermal(snap)
        if self._oneclick:
            self._oneclick_on_tick(snap)

    def _check_foreground(self):
        fg = winapi.foreground_pid()
        if not fg:
            return
        active = self.changes.active_process_entries()
        if fg not in active:
            return
        name = active[fg][0]["target"]["name"].lower()
        for pid, entries in list(active.items()):
            if entries[0]["target"]["name"].lower() == name and entries[0]["source"] == "auto":
                self.restore_pid(pid, reason="you switched to it")

    def _update_ema(self, plist):
        threshold = self._threshold()
        alive = set()
        for p in plist:
            alive.add(p.pid)
            ema, hot, ctime = self._ema.get(p.pid, (p.cpu, 0, p.create_time))
            if ctime != p.create_time:
                ema, hot = p.cpu, 0
            ema = ema * 0.6 + p.cpu * 0.4
            hot = hot + 1 if ema >= threshold else 0
            self._ema[p.pid] = (ema, hot, p.create_time)
        self._ema = {k: v for k, v in self._ema.items() if k in alive}

    def _evaluate(self, plist):
        rule = MODE_RULES[self.mode]
        approved = self.settings.approved_exes()
        fg_names = self._foreground_names()
        threshold = self._threshold()
        active = self.changes.active_process_entries()
        now = time.time()
        for p in plist:
            ema, hot, _ = self._ema.get(p.pid, (0.0, 0, 0))
            if p.pid in active:
                if active[p.pid][0]["source"] == "auto" and rule["release_calm"]:
                    if ema < threshold / 3:
                        since = self._calm_since.setdefault(p.pid, now)
                        if now - since >= CALM_RELEASE_SECONDS:
                            self.restore_pid(p.pid, reason="its CPU use stayed low for 2 minutes")
                    else:
                        self._calm_since.pop(p.pid, None)
                continue
            if p.name.lower() not in approved or hot < rule["scans"]:
                continue
            if p.foreground or p.name.lower() in fg_names or p.locked or p.protected:
                continue
            plan = self.plan_for(p)
            if plan.eligible and not plan.empty:
                self._log("Optimise", f"Automatic: {p.name} is on your approved list and used about "
                                      f"{ema:.0f}% of total CPU in the background (limit "
                                      f"{threshold:.0f}% in {MODE_LABELS[self.mode]} mode).")
                self.changes.apply(plan, "auto")
                self.changed.emit()

    # --------------------------------------------------- recommendations
    def plan_for(self, p: ProcInfo) -> Plan:
        return self.changes.plan_process(p, self.is_user_protected(p), MODE_RULES[self.mode]["idle"])

    def recommendations(self, min_cpu: float | None = None) -> list[dict]:
        threshold = self._threshold() if min_cpu is None else min_cpu
        fg_names = self._foreground_names()
        active = self.changes.active_process_entries()
        out = []
        for p in sorted(self.processes, key=lambda x: x.cpu, reverse=True):
            ema, _hot, _ = self._ema.get(p.pid, (p.cpu, 0, 0))
            if max(ema, p.cpu) < threshold:
                continue
            if p.locked or p.protected or p.foreground or p.name.lower() in fg_names:
                continue
            out.append({
                "proc": p, "app": p.name, "pid": p.pid, "cpu": max(ema, p.cpu),
                "recommendation": "Enable Efficiency Mode",
                "benefit": "Reduced background processor workload",
                "disadvantage": "The app may respond more slowly in the background",
                "status": "Applied" if p.pid in active else "Not applied",
            })
        return out[:20]

    def apply_plans(self, plans: list[Plan], source: str) -> Report:
        rep = Report()
        if self.safe_mode:
            rep.skipped.append("Safe Test Mode is on, so nothing was changed.")
            return rep
        for plan in plans:
            rep.extend(self.changes.apply(plan, source))
        self.changed.emit()
        return rep

    def restore_pid(self, pid: int, reason: str = "") -> Report:
        entries = self.changes.active_process_entries().get(pid, [])
        manual = any(e["source"] in ("user", "oneclick") and e["status"] == "applied"
                     for e in entries)
        alive = bool(entries) and self.changes.ops.process_alive(pid, entries[0]["target"]["ctime"])
        if reason and entries:
            self._log("Restore", f"Restoring {entries[0]['target']['name']} because {reason}.")
        rep = self.changes.restore_all(kinds=PROCESS_KINDS, pid=pid)
        self._calm_since.pop(pid, None)
        if manual and alive and rep.restored and not rep.failed and \
                not self.settings.get("manual_test_passed", False):
            self.settings.set("manual_test_passed", True)
            self._log("Settings", "Manual test passed: an optimisation was applied, verified and "
                                  "restored successfully.")
        self.changed.emit()
        return rep

    # ------------------------------------------------------------- modes
    def plan_mode(self, mode: str) -> Plan:
        return self.changes.plan_mode(mode)

    def apply_mode(self, mode: str, plan: Plan | None, source: str = "user") -> Report:
        rep = Report()
        if mode not in MODES:
            return rep
        if self.safe_mode:
            rep.skipped.append("Safe Test Mode is on, so the mode was previewed but not applied.")
            return rep
        rep.extend(self.changes.restore_all(kinds=POWER_KINDS))
        rep.extend(self.changes.restore_all(kinds=PROCESS_KINDS, source="auto"))
        if plan is not None and not plan.empty:
            # Re-plan against the restored values so originals are recorded correctly.
            plan = self.plan_mode(mode)
            rep.extend(self.changes.apply(plan, source))
        self.mode = mode
        if source != "auto":
            self.temporary_cooling_from = None
            self.settings.set("mode", mode)
        self._smart_hot = False
        who = "You switched" if source != "auto" else "CoolCore switched"
        self._log("Mode", f"{who} to {MODE_LABELS[mode]} mode. {MODE_DESCRIPTIONS[mode]}")
        self.mode_changed.emit(mode)
        self.changed.emit()
        return rep

    # ------------------------------------------------------------- thermal
    def _auto_temperature_allowed(self, snap) -> bool:
        return (self.auto_active and snap.cpu_temp is not None
                and self.settings.get("auto_cooling", False)
                and self.settings.get("power_changes_consent") is True)

    def _thermal(self, snap):
        change = self.guard.update(snap.ts, snap.cpu_temp)
        if not change:
            return
        old, new = change
        self.thermal_state = new
        now = time.time()
        avg = self.guard.average(snap.ts, 30) or snap.cpu_temp
        top = self.top_consumers(3)
        top_txt = ", ".join(f"{p.name} ({p.cpu:.0f}%)" for p in top) or "no single app stands out"
        if new in (WARNING, CRITICAL):
            level = "critical" if new == CRITICAL else "high"
            msg = (f"CPU temperature has stayed {level} (about {avg:.0f}°C) for "
                   f"{int(self.guard.sustain_s)} s. Biggest CPU users: {top_txt}.")
            if self._auto_temperature_allowed(snap) and self.mode != "cooling" and \
                    now - self._last_auto_switch > 120:
                self._last_auto_switch = now
                prev = self.mode
                self.apply_mode("cooling", self.plan_mode("cooling"), source="auto")
                self.temporary_cooling_from = prev
                msg += " Cooling Mode was applied automatically (you allowed this in Settings)."
            elif self.mode != "cooling":
                msg += " Switching to Cooling Mode is recommended."
            self._log("Heat", msg)
            if self.settings.get("notifications", True) and (
                    new == CRITICAL or now - self._last_heat_notice > 600):
                self._last_heat_notice = now
                self.notify.emit("CoolCore: your PC is running hot", msg)
            self.thermal_changed.emit(new, msg)
        elif new == NORMAL and old in (WARNING, CRITICAL):
            msg = f"CPU temperature has stabilised (about {avg:.0f}°C)."
            if self.temporary_cooling_from and self.mode == "cooling":
                back = self.temporary_cooling_from
                self.temporary_cooling_from = None
                self._last_auto_switch = now
                self.apply_mode(back, self.plan_mode(back), source="auto")
                msg += f" Returned to {MODE_LABELS[back]} mode."
            self._log("Heat", msg)
            self.thermal_changed.emit(new, msg)
        else:
            self.thermal_changed.emit(new, "")

    def top_consumers(self, n=5) -> list[ProcInfo]:
        c = [p for p in self.processes if p.pid > 4 and p.name.lower() not in
             ("system idle process", "idle")]
        return sorted(c, key=lambda p: p.cpu, reverse=True)[:n]

    # --------------------------------------------------------- one-click
    def recent_average(self, seconds: float, index: int, until: float | None = None):
        until = until or time.time()
        vals = [row[index] for row in self.recent
                if until - seconds <= row[0] <= until and row[index] is not None]
        return sum(vals) / len(vals) if vals else None

    def start_oneclick(self):
        if self._oneclick and self._oneclick["stage"] in ("scanning", "review", "measuring"):
            return
        self._oneclick = {
            "stage": "scanning", "scans": 0, "safe": self.safe_mode,
            "cpu_before": self.recent_average(10, 1), "ram_before": self.recent_average(10, 2),
            "temp_before": self.recent_average(30, 3),
            "recommendations": [], "plans": [], "actions": [], "suggestions": [],
            "cpu_after": None, "ram_after": None, "temp_after": None, "applied_at": None,
            "timeline": [],
        }
        self.monitor.need_processes("oneclick", True)
        self._log("One-click", "Started scan" + (" (Safe Test Mode: analysis only)."
                                                 if self.safe_mode else "."))
        self.oneclick_update.emit(dict(self._oneclick))

    def _oneclick_on_scan(self):
        oc = self._oneclick
        if oc["stage"] != "scanning":
            return
        oc["scans"] += 1
        if oc["scans"] < 2:          # first scan primes per-process CPU counters
            return
        self.monitor.need_processes("oneclick", False)
        recs = self.recommendations(min_cpu=2.0)
        oc["recommendations"] = recs
        oc["suggestions"] = [{"pid": p.pid, "name": p.name, "mem": p.mem}
                             for p in sorted(self.processes, key=lambda x: x.mem, reverse=True)
                             if not (p.locked or p.protected or p.has_window or p.foreground)
                             and p.mem >= 300 * 1024 * 1024][:5]
        if oc["safe"]:
            oc["stage"] = "done"
            oc["actions"] = [f"{r['app']}: {r['recommendation']} · {r['benefit']} · Not applied"
                             for r in recs] or ["No background app is using excessive CPU. "
                                                "No changes are recommended."]
            self._log("One-click", f"Safe Test Mode analysis: {len(recs)} recommendation(s); "
                                   "nothing was changed.")
            self.oneclick_update.emit(dict(oc))
            self._oneclick = None
            return
        oc["plans"] = [self.plan_for(r["proc"]) for r in recs]
        oc["stage"] = "review"
        self.oneclick_update.emit(dict(oc))

    def oneclick_apply(self, plans: list[Plan]):
        oc = self._oneclick
        if not oc or oc["stage"] != "review":
            return
        rep = self.apply_plans(plans, "oneclick") if plans else Report()
        oc["actions"] = rep.applied + [f"Not applied: {x}" for x in rep.failed + rep.skipped]
        if not oc["actions"]:
            oc["actions"] = ["You didn't approve any changes, so nothing was changed."]
        oc["stage"] = "measuring"
        oc["applied_at"] = time.time()
        self.oneclick_update.emit(dict(oc))

    def oneclick_cancel(self):
        if self._oneclick:
            self.monitor.need_processes("oneclick", False)
            self._oneclick["stage"] = "done"
            self._oneclick["actions"] = ["Cancelled. Nothing was changed."]
            self.oneclick_update.emit(dict(self._oneclick))
            self._oneclick = None

    def _oneclick_on_tick(self, snap):
        oc = self._oneclick
        oc["timeline"].append((snap.ts, snap.cpu_temp))
        if oc["applied_at"] is None:
            return
        elapsed = snap.ts - oc["applied_at"]
        if oc["stage"] == "measuring" and elapsed >= 15:
            oc["cpu_after"] = self.recent_average(12, 1)
            oc["ram_after"] = self.recent_average(12, 2)
            oc["stage"] = "tracking"
            self._log("One-click", self._summary(oc))
            self.oneclick_update.emit(dict(oc))
        elif oc["stage"] == "tracking":
            oc["temp_after"] = self.recent_average(30, 3)
            if elapsed >= 180:
                oc["stage"] = "done"
                self._oneclick = None
            self.oneclick_update.emit(dict(oc))

    @staticmethod
    def _summary(oc) -> str:
        def f(v):
            return "n/a" if v is None else f"{v:.0f}%"
        return (f"Measured results: CPU {f(oc['cpu_before'])} before → {f(oc['cpu_after'])} after; "
                f"RAM {f(oc['ram_before'])} → {f(oc['ram_after'])}.")

    # ------------------------------------------------------------- restore
    def emergency_restore(self) -> Report:
        """STOP & RESTORE: stop automation, restore everything CoolCore changed."""
        self.settings.set("optimiser_enabled", False)
        self.settings.set("auto_cooling", False)
        self.temporary_cooling_from = None
        if self._oneclick:
            self.oneclick_cancel()
        self._update_demand()
        self._log("Restore", "STOP & RESTORE: automatic optimisation stopped; restoring every "
                             "change CoolCore made.")
        rep = self.changes.restore_all()
        self.mode = "smart"
        self.settings.set("mode", "smart")
        self._smart_hot = False
        self.pending_recovery = []
        self._log("Restore", f"STOP & RESTORE finished: {len(rep.restored)} restored, "
                             f"{len(rep.skipped)} left unchanged, {len(rep.failed)} could not be "
                             "restored.")
        self.mode_changed.emit("smart")
        self.changed.emit()
        return rep

    def restore_temporary(self, reason: str) -> Report:
        """On exit: undo process and power changes (startup choices are kept)."""
        rep = self.changes.restore_all(kinds=PROCESS_KINDS | POWER_KINDS)
        if rep.restored or rep.failed or rep.skipped:
            self._log("Restore", f"{reason}: {len(rep.restored)} restored, {len(rep.skipped)} "
                                 f"left unchanged, {len(rep.failed)} failed.")
        return rep

    def shutdown(self):
        self.restore_temporary("CoolCore is exiting")
