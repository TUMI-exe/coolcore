"""Approval-gated, verified and reversible system changes.

Workflow for every change (see the safety requirements):

1. ``plan_*``     - read and record the original value; check eligibility;
                    describe the change, its benefit and its disadvantages.
                    If the original cannot be read, the change is not offered.
2. (UI)           - the user reviews and approves the plan.
3. ``apply``      - re-check that nothing changed since the review, write a
                    "pending" journal entry, apply, read the value back to
                    verify, then mark the entry "applied" (or roll back and
                    mark it "failed").
4. ``restore``    - only restores a value if it is still exactly what CoolCore
                    set. If the user or Windows changed it since, it is left
                    alone and reported as "skipped".

All system access goes through an ``ops`` object, so automated tests can use a
mock instead of real Windows calls.
"""
from __future__ import annotations

import logging
import uuid
from dataclasses import dataclass, field

import psutil

from . import power, safety, winapi
from .journal import Journal

log = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Real system operations
# ---------------------------------------------------------------------------
class SystemOps:
    """Documented Windows APIs (via psutil / winapi). Safe no-ops elsewhere."""

    def process_alive(self, pid: int, ctime: float) -> bool:
        try:
            p = psutil.Process(pid)
            return abs(p.create_time() - ctime) < 1.0 and p.is_running()
        except (psutil.Error, OSError):
            return False

    def get_priority(self, pid: int):
        try:
            return int(psutil.Process(pid).nice())
        except (psutil.Error, OSError):
            return None

    def set_priority(self, pid: int, value: int) -> winapi.Result:
        try:
            psutil.Process(pid).nice(value)
            return winapi.Result(True)
        except psutil.AccessDenied:
            return winapi.Result(False, "Windows denied access (the app may run as administrator).", 5)
        except (psutil.Error, OSError) as exc:
            return winapi.Result(False, str(exc))

    def get_throttling(self, pid: int):
        v = winapi.get_power_throttling(pid)
        return list(v) if v is not None else None

    def set_throttling(self, pid: int, value) -> winapi.Result:
        return winapi.set_power_throttling(pid, int(value[0]), int(value[1]))

    @property
    def power_supported(self) -> bool:
        return winapi.power_settings_supported()

    def read_power(self, key: str):
        setting = {"max_state": winapi.PROCTHROTTLEMAX, "boost": winapi.PERFBOOSTMODE}[key]
        v = winapi.read_processor_setting(setting)
        return list(v) if v is not None else None

    def write_power(self, key: str, value) -> winapi.Result:
        setting = {"max_state": winapi.PROCTHROTTLEMAX, "boost": winapi.PERFBOOSTMODE}[key]
        return winapi.write_processor_setting(setting, int(value[0]), int(value[1]))

    def get_overlay(self):
        return winapi.get_overlay()

    def set_overlay(self, guid) -> winapi.Result:
        return winapi.set_overlay(guid)

    def read_startup(self, ref: dict):
        from . import startup
        return startup.read_approved(ref)

    def write_startup(self, ref: dict, value) -> winapi.Result:
        from . import startup
        ok, msg = startup.write_approved(ref, value)
        return winapi.Result(ok, msg)


# ---------------------------------------------------------------------------
# Plans
# ---------------------------------------------------------------------------
@dataclass
class Change:
    kind: str            # priority | throttling | max_state | boost | overlay | startup
    target: dict
    label: str
    original: object
    new: object
    original_text: str
    new_text: str


@dataclass
class Plan:
    title: str
    target_name: str
    changes: list[Change] = field(default_factory=list)
    benefit: str = ""
    disadvantages: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)      # parts not offered, and why
    eligible: bool = True
    reason: str = ""                                    # why not eligible

    @property
    def empty(self) -> bool:
        return not self.changes


@dataclass
class Report:
    applied: list[str] = field(default_factory=list)
    restored: list[str] = field(default_factory=list)
    skipped: list[str] = field(default_factory=list)
    failed: list[str] = field(default_factory=list)

    def extend(self, other: "Report"):
        for k in ("applied", "restored", "skipped", "failed"):
            getattr(self, k).extend(getattr(other, k))

    @property
    def ok(self) -> bool:
        return not self.failed


def _eff_text(v) -> str:
    if v is None:
        return "unknown"
    on = bool(v[0] & 1 and v[1] & 1)
    if on:
        return "Efficiency mode on"
    return "Windows decides" if not (v[0] & 1) else "Efficiency explicitly off"


EFFICIENCY_DISADVANTAGES = [
    "The app may respond more slowly or finish background work later while it is in the background.",
    "Audio or video playing from that app could stutter; restore it if you notice anything.",
]
PRIORITY_DISADVANTAGE = "Other apps get the CPU first, so this app may slow down while the PC is busy."


class ChangeManager:
    def __init__(self, journal: Journal, ops=None, log_fn=None):
        self.journal = journal
        self.ops = ops or SystemOps()
        self.log = log_fn or (lambda cat, msg: None)

    # ------------------------------------------------------------- process
    def plan_process(self, p, protected: bool, idle: bool = False) -> Plan:
        plan = Plan(title=f"Optimise {p.name}", target_name=p.name,
                    benefit="Reduced background processor workload, which can lower heat and "
                            "leave more CPU for the app you are using.")
        if p.locked:
            plan.eligible, plan.reason = False, f"{p.lock}: CoolCore never changes it."
            return plan
        if protected:
            plan.eligible, plan.reason = False, "It is on your protected apps list."
            return plan
        if not self.ops.process_alive(p.pid, p.create_time):
            plan.eligible, plan.reason = False, "The app is no longer running."
            return plan
        target = {"pid": p.pid, "ctime": p.create_time, "name": p.name}
        thr = self.ops.get_throttling(p.pid)
        if thr is None:
            plan.notes.append("Efficiency mode was not offered: Windows does not report this app's "
                              "current efficiency setting, so it could not be restored reliably.")
        elif thr[0] & 1 and thr[1] & 1:
            plan.notes.append("Efficiency mode is already on for this app.")
        else:
            plan.changes.append(Change("throttling", target, f"{p.name}: efficiency mode (EcoQoS)",
                                       thr, [1, 1], _eff_text(thr), "Efficiency mode on"))
        prio = self.ops.get_priority(p.pid)
        want = int(winapi.low_priority_value(idle))
        if prio is None:
            plan.notes.append("Priority was not changed: its current value could not be read.")
        elif _is_lower_or_equal(prio, want):
            plan.notes.append(f"Priority is already {winapi.priority_name(prio)}.")
        else:
            plan.changes.append(Change("priority", target, f"{p.name}: process priority",
                                       prio, want, winapi.priority_name(prio),
                                       winapi.priority_name(want)))
        if plan.empty:
            plan.eligible = False
            plan.reason = plan.reason or "Nothing to change safely."
            return plan
        if any(c.kind == "throttling" for c in plan.changes):
            plan.disadvantages += EFFICIENCY_DISADVANTAGES
        if any(c.kind == "priority" for c in plan.changes):
            plan.disadvantages.append(PRIORITY_DISADVANTAGE)
        plan.notes.append("Undo: ends automatically when the app closes; you can restore it any "
                          "time from Process Manager, Recovery or STOP & RESTORE.")
        return plan

    # ------------------------------------------------------------- power
    def plan_mode(self, profile: str) -> Plan:
        spec = power.PROFILES[profile]
        plan = Plan(title=f"{spec['label']} mode", target_name="Windows power settings",
                    benefit=spec["benefit"])
        if profile == "smart":
            return plan
        if not self.ops.power_supported:
            plan.notes.append("Windows power settings are not available on this system.")
            return plan
        overlay = spec["overlay"]
        if overlay is not None:
            cur = self.ops.get_overlay()
            if cur is None:
                plan.notes.append("Power mode was not offered: the current Windows power mode "
                                  "could not be read.")
            elif cur != overlay:
                plan.changes.append(Change("overlay", {"setting": "overlay"}, "Windows power mode",
                                           cur, overlay, winapi.overlay_name(cur),
                                           winapi.overlay_name(overlay)))
        for key, label, fmt in (("max_state", "Maximum processor state", lambda v: f"{v}%"),
                                ("boost", "Processor boost mode",
                                 lambda v: power.BOOST_NAMES.get(v, str(v)))):
            tac, tdc = spec[key]
            if tac is None and tdc is None:
                continue
            cur = self.ops.read_power(key)
            if cur is None:
                plan.notes.append(f"{label} was not offered: this power plan does not expose it.")
                continue
            ac = cur[0] if tac is None else tac
            dc = cur[1] if tdc is None else tdc
            if key == "max_state" and profile != "performance":
                ac, dc = min(ac, cur[0]), min(dc, cur[1])
            if [ac, dc] == list(cur):
                continue
            plan.changes.append(Change(key, {"setting": key}, label, list(cur), [ac, dc],
                                       f"{fmt(cur[0])} plugged in / {fmt(cur[1])} on battery",
                                       f"{fmt(ac)} plugged in / {fmt(dc)} on battery"))
        plan.disadvantages = list(spec["disadvantages"])
        if plan.changes:
            plan.disadvantages.append("These are standard options of your active power plan. "
                                      "CoolCore restores the recorded originals when you return to "
                                      "Smart mode, press STOP & RESTORE or exit.")
        return plan

    # ------------------------------------------------------------- startup
    def plan_startup(self, ref: dict, name: str, enable: bool) -> Plan:
        from . import startup
        plan = Plan(title=f"{'Enable' if enable else 'Disable'} {name} at startup",
                    target_name=name,
                    benefit="Faster sign-in and less background work." if not enable else
                    "The app starts automatically again when you sign in.")
        cur = self.ops.read_startup(ref)
        new = startup.approved_bytes(enable)
        cur_list = list(cur) if cur is not None else None
        plan.changes.append(Change("startup", ref, f"{name}: start with Windows", cur_list, list(new),
                                   "Enabled" if startup.parse_approved(cur) else "Disabled",
                                   "Enabled" if enable else "Disabled"))
        if not enable:
            plan.disadvantages.append("The app won't be running until you open it yourself, so its "
                                      "notifications or sync may be delayed.")
        return plan

    # ------------------------------------------------------------- apply
    def _read(self, c: Change):
        k, t = c.kind, c.target
        if k == "priority":
            return self.ops.get_priority(t["pid"])
        if k == "throttling":
            return self.ops.get_throttling(t["pid"])
        if k in ("max_state", "boost"):
            return self.ops.read_power(k)
        if k == "overlay":
            return self.ops.get_overlay()
        if k == "startup":
            v = self.ops.read_startup(t)
            return list(v) if v is not None else None
        raise ValueError(k)

    def _write(self, kind: str, target: dict, value) -> winapi.Result:
        if kind == "priority":
            return self.ops.set_priority(target["pid"], value)
        if kind == "throttling":
            return self.ops.set_throttling(target["pid"], value)
        if kind in ("max_state", "boost"):
            return self.ops.write_power(kind, value)
        if kind == "overlay":
            return self.ops.set_overlay(value)
        if kind == "startup":
            return self.ops.write_startup(target, bytes(value) if value is not None else None)
        raise ValueError(kind)

    @staticmethod
    def _same(a, b) -> bool:
        if isinstance(a, (list, tuple)) and isinstance(b, (list, tuple)):
            return list(a) == list(b)
        if isinstance(a, str) and isinstance(b, str):
            return a.lower() == b.lower()
        return a == b

    def _process_target_ok(self, c: Change) -> bool:
        if "pid" not in c.target:
            return True
        return self.ops.process_alive(c.target["pid"], c.target["ctime"])

    def apply(self, plan: Plan, source: str) -> Report:
        rep = Report()
        if not plan.eligible or plan.empty:
            rep.skipped.append(f"{plan.target_name}: {plan.reason or 'nothing to change'}")
            return rep
        group = uuid.uuid4().hex[:8]
        for c in plan.changes:
            if not self._process_target_ok(c):
                rep.skipped.append(f"{c.label}: the app has closed.")
                continue
            current = self._read(c)
            if (current is None and c.kind != "startup") or not self._same(current, c.original):
                rep.skipped.append(f"{c.label}: the setting changed after you reviewed it, so it "
                                   "was left alone.")
                continue
            entry = self.journal.add(c.kind, c.target, c.label, c.original, c.new, source, group)
            res = self._write(c.kind, c.target, c.new)
            after = self._read(c) if res.ok else None
            if res.ok and after is not None and self._same(after, c.new):
                self.journal.mark(entry, "applied")
                rep.applied.append(f"{c.label}: {c.original_text} → {c.new_text}")
                continue
            # Failed or unverified: put the original back if anything changed.
            why = res.message if not res.ok else "the new value could not be verified"
            if res.ok:
                self._write(c.kind, c.target, c.original)
            self.journal.mark(entry, "failed", why)
            rep.failed.append(f"{c.label}: {why}. Nothing was left changed.")
        for line in rep.applied:
            self.log("Optimise", f"Applied ({source}): {line}")
        for line in rep.failed:
            self.log("Limitation", f"Not applied: {line}")
        for line in rep.skipped:
            self.log("Limitation", f"Skipped: {line}")
        return rep

    # ------------------------------------------------------------- restore
    def restore_entry(self, e: dict) -> tuple[str, str]:
        label = e["label"]
        if "pid" in e["target"] and not self.ops.process_alive(e["target"]["pid"],
                                                               e["target"]["ctime"]):
            self.journal.mark(e, "restored", "app closed; Windows discarded the change")
            return "restored", f"{label}: the app has closed, so nothing remains to restore."
        if e["status"] == "pending":
            # Crash between journal write and apply: only act if the value is what we'd set.
            pass
        current = self._read(Change(e["kind"], e["target"], label, None, None, "", ""))
        if current is None and e["kind"] != "startup":
            self.journal.mark(e, "failed", "current value could not be read")
            return "failed", f"{label}: the current value could not be read, so it was not changed."
        if self._same(current, e["original"]):
            self.journal.mark(e, "restored", "already at original value")
            return "restored", f"{label}: already at its original value."
        if not self._same(current, e["applied"]):
            self.journal.mark(e, "skipped", "changed by the user or Windows since CoolCore set it")
            return "skipped", (f"{label}: was changed by you or Windows after CoolCore set it, so it "
                               "was left as it is.")
        res = self._write(e["kind"], e["target"], e["original"])
        after = self._read(Change(e["kind"], e["target"], label, None, None, "", "")) if res.ok else None
        if res.ok and self._same(after, e["original"]):
            self.journal.mark(e, "restored")
            return "restored", f"{label}: restored."
        why = res.message if not res.ok else "the restored value could not be verified"
        self.journal.mark(e, "failed", why)
        return "failed", f"{label}: could not be restored ({why})."

    def restore(self, entries: list[dict]) -> Report:
        rep = Report()
        for e in entries:
            status, msg = self.restore_entry(e)
            getattr(rep, status).append(msg)
            cat = {"restored": "Restore", "skipped": "Restore", "failed": "Limitation"}[status]
            self.log(cat, msg)
        return rep

    def restore_all(self, kinds: set[str] | None = None, source: str | None = None,
                    pid: int | None = None) -> Report:
        entries = [e for e in self.journal.active(kinds)
                   if (source is None or e["source"] == source)
                   and (pid is None or e["target"].get("pid") == pid)]
        # Restore in reverse order of application.
        entries.sort(key=lambda e: e["created"], reverse=True)
        return self.restore(entries)

    # ------------------------------------------------------------- queries
    def active_process_entries(self) -> dict[int, list[dict]]:
        out: dict[int, list[dict]] = {}
        for e in self.journal.active({"priority", "throttling"}):
            out.setdefault(e["target"]["pid"], []).append(e)
        return out


def _is_lower_or_equal(current, wanted) -> bool:
    """Is ``current`` priority already as low as ``wanted``?"""
    if winapi.IS_WINDOWS:
        order = [winapi.IDLE_PRIORITY_CLASS, winapi.BELOW_NORMAL_PRIORITY_CLASS,
                 winapi.NORMAL_PRIORITY_CLASS, winapi.ABOVE_NORMAL_PRIORITY_CLASS,
                 winapi.HIGH_PRIORITY_CLASS, winapi.REALTIME_PRIORITY_CLASS]
        try:
            return order.index(int(current)) <= order.index(int(wanted))
        except ValueError:
            return True  # unknown class: don't touch
    return int(current) >= int(wanted)   # POSIX nice: higher = lower priority
