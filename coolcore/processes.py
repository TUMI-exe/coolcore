"""Process scanning and actions (efficiency mode, priority, close)."""
from __future__ import annotations

import logging
import os
from dataclasses import dataclass

import psutil

from . import safety, winapi

log = logging.getLogger(__name__)
OWN_PID = os.getpid()
CPU_COUNT = psutil.cpu_count(logical=True) or 1


@dataclass
class ProcInfo:
    pid: int
    name: str
    exe: str | None
    cpu: float            # % of total system CPU (0-100)
    mem: int              # resident bytes
    priority: object      # raw priority value (Windows class / POSIX nice)
    efficiency: bool | None
    create_time: float
    essential: bool
    security: bool
    game: bool
    has_window: bool = False
    foreground: bool = False
    protected: bool = False   # filled in by the optimiser (user list)
    lock: str | None = None   # reason CoolCore must never touch it (None = not locked)

    @property
    def priority_label(self) -> str:
        return winapi.priority_name(self.priority)

    def __post_init__(self):
        if self.lock is None:
            if self.pid == OWN_PID:
                self.lock = "CoolCore itself"
            elif self.pid <= 4:
                self.lock = "Essential Windows process"
            elif self.essential:
                self.lock = "Essential Windows process"
            elif self.security:
                self.lock = "Security software"
            else:
                self.lock = safety.locked_reason(self.name)

    @property
    def locked(self) -> bool:
        """True when CoolCore must never restrict or close this process."""
        return self.lock is not None


class ProcessScanner:
    """Samples all accessible processes. psutil caches Process objects between
    calls, so per-process CPU % is measured over the interval between scans."""

    ATTRS = ["pid", "name", "exe", "cpu_percent", "memory_info", "nice", "create_time"]

    def __init__(self):
        self._primed = False

    def scan(self) -> list[ProcInfo]:
        fg = winapi.foreground_pid()
        windows = winapi.visible_window_pids()
        out: list[ProcInfo] = []
        for p in psutil.process_iter(self.ATTRS, ad_value=None):
            info = p.info
            pid = info["pid"]
            name = info.get("name") or f"PID {pid}"
            mem = info.get("memory_info")
            cpu = (info.get("cpu_percent") or 0.0) / CPU_COUNT
            exe = info.get("exe")
            out.append(ProcInfo(
                pid=pid,
                name=name,
                exe=exe,
                cpu=min(100.0, cpu),
                mem=mem.rss if mem else 0,
                priority=info.get("nice"),
                efficiency=winapi.get_efficiency(pid) if winapi.IS_WINDOWS else None,
                create_time=info.get("create_time") or 0.0,
                essential=safety.is_essential(name),
                security=safety.is_security(name),
                game=safety.is_game_path(exe),
                has_window=pid in windows,
                foreground=(fg == pid),
            ))
        self._primed = True
        return out

    @property
    def primed(self) -> bool:
        return self._primed


# ---------------------------------------------------------------------------
# Actions
# ---------------------------------------------------------------------------
def _same_process(pid: int, create_time: float | None) -> psutil.Process | None:
    try:
        proc = psutil.Process(pid)
        if create_time and abs(proc.create_time() - create_time) > 1.0:
            return None  # PID was reused by another process
        return proc
    except (psutil.NoSuchProcess, psutil.AccessDenied):
        return None


def get_priority(pid: int):
    try:
        return psutil.Process(pid).nice()
    except (psutil.Error, OSError):
        return None


def set_priority(pid: int, value, create_time: float | None = None) -> winapi.Result:
    proc = _same_process(pid, create_time)
    if proc is None:
        return winapi.Result(False, "The process is no longer running.")
    try:
        proc.nice(value)
        return winapi.Result(True)
    except psutil.AccessDenied:
        return winapi.Result(False, "Windows denied access (the process may be elevated).", 5)
    except (psutil.Error, OSError) as exc:
        return winapi.Result(False, str(exc))


def close_process(pid: int, create_time: float | None = None, timeout: float = 5.0) -> winapi.Result:
    """Politely terminate a non-essential process. Only called after the user confirms."""
    proc = _same_process(pid, create_time)
    if proc is None:
        return winapi.Result(False, "The process is no longer running.")
    name = proc.name()
    if safety.locked_reason(name) or pid == OWN_PID:
        return winapi.Result(False, f"{name} is protected and cannot be closed by CoolCore.")
    try:
        proc.terminate()
        proc.wait(timeout=timeout)
        return winapi.Result(True)
    except psutil.TimeoutExpired:
        return winapi.Result(False, f"{name} did not close within {timeout:.0f} s.")
    except psutil.AccessDenied:
        return winapi.Result(False, "Windows denied access (the process may be elevated).", 5)
    except psutil.NoSuchProcess:
        return winapi.Result(True)
