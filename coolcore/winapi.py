"""Thin ctypes wrappers around the native Windows APIs CoolCore uses.

Everything here is reversible and uses documented (or long-standing, widely
used) user-mode APIs:

* EcoQoS / "Efficiency mode"  -> SetProcessInformation(ProcessPowerThrottling)
* Process priority classes   -> SetPriorityClass (via psutil)
* Power mode slider          -> PowerSetActiveOverlayScheme (powrprof.dll)
* Processor power settings   -> PowerWriteAC/DCValueIndex on the active plan
* Battery / battery saver    -> GetSystemPowerStatus
* Foreground app detection   -> GetForegroundWindow

Nothing touches CPU voltage, clocks beyond the OS power policy, BIOS settings
or hardware thermal protection.

On non-Windows systems every function degrades to a safe "unsupported" result
so the rest of the application can run (useful for development).
"""
from __future__ import annotations

import ctypes
import logging
import sys
import uuid
from dataclasses import dataclass

log = logging.getLogger(__name__)

IS_WINDOWS = sys.platform == "win32"

# Power-related GUIDs --------------------------------------------------------
SUB_PROCESSOR = "54533251-82be-4824-96c1-47b60b740d00"
PROCTHROTTLEMAX = "bc5038f7-23e0-4960-96da-33abaf5935ec"   # Maximum processor state (%)
PERFBOOSTMODE = "be337238-0d82-4146-a960-4f3749d470c7"     # Processor performance boost mode

OVERLAY_BEST_EFFICIENCY = "961cc777-2547-4f9d-8174-7d86181b8a7a"
OVERLAY_BALANCED = "00000000-0000-0000-0000-000000000000"
OVERLAY_BEST_PERFORMANCE = "ded574b5-45a0-4f42-8737-46345c09c238"
OVERLAY_NAMES = {
    OVERLAY_BEST_EFFICIENCY: "Best power efficiency",
    OVERLAY_BALANCED: "Balanced",
    OVERLAY_BEST_PERFORMANCE: "Best performance",
    "3af9b8d9-7c97-431d-ad78-34a8bfea439f": "Better battery",
}

# Priority classes ------------------------------------------------------------
IDLE_PRIORITY_CLASS = 0x40
BELOW_NORMAL_PRIORITY_CLASS = 0x4000
NORMAL_PRIORITY_CLASS = 0x20
ABOVE_NORMAL_PRIORITY_CLASS = 0x8000
HIGH_PRIORITY_CLASS = 0x80
REALTIME_PRIORITY_CLASS = 0x100
PRIORITY_NAMES = {
    IDLE_PRIORITY_CLASS: "Low",
    BELOW_NORMAL_PRIORITY_CLASS: "Below normal",
    NORMAL_PRIORITY_CLASS: "Normal",
    ABOVE_NORMAL_PRIORITY_CLASS: "Above normal",
    HIGH_PRIORITY_CLASS: "High",
    REALTIME_PRIORITY_CLASS: "Realtime",
}

PROCESS_SET_INFORMATION = 0x0200
PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
ProcessPowerThrottling = 4
PROCESS_POWER_THROTTLING_CURRENT_VERSION = 1
PROCESS_POWER_THROTTLING_EXECUTION_SPEED = 0x1


@dataclass
class Result:
    ok: bool
    message: str = ""
    error_code: int = 0

    @property
    def access_denied(self) -> bool:
        return self.error_code == 5


def priority_name(value) -> str:
    if value is None:
        return "Unknown"
    if IS_WINDOWS:
        return PRIORITY_NAMES.get(int(value), str(value))
    # POSIX nice values
    v = int(value)
    if v >= 15:
        return "Low"
    if v > 0:
        return "Below normal"
    if v == 0:
        return "Normal"
    if v > -10:
        return "Above normal"
    return "High"


if IS_WINDOWS:
    from ctypes import wintypes

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    shell32 = ctypes.WinDLL("shell32", use_last_error=True)
    try:
        powrprof = ctypes.WinDLL("powrprof", use_last_error=True)
    except OSError:  # pragma: no cover
        powrprof = None

    class GUID(ctypes.Structure):
        _fields_ = [
            ("Data1", wintypes.DWORD),
            ("Data2", wintypes.WORD),
            ("Data3", wintypes.WORD),
            ("Data4", ctypes.c_ubyte * 8),
        ]

        @classmethod
        def from_str(cls, text: str) -> "GUID":
            u = uuid.UUID(text)
            g = cls()
            g.Data1, g.Data2, g.Data3 = u.fields[0], u.fields[1], u.fields[2]
            rest = u.bytes[8:]
            for i in range(8):
                g.Data4[i] = rest[i]
            return g

        def __str__(self) -> str:
            tail = bytes(self.Data4)
            u = uuid.UUID(
                fields=(self.Data1, self.Data2, self.Data3, tail[0], tail[1],
                        int.from_bytes(tail[2:], "big"))
            )
            return str(u)

    class PROCESS_POWER_THROTTLING_STATE(ctypes.Structure):
        _fields_ = [
            ("Version", wintypes.ULONG),
            ("ControlMask", wintypes.ULONG),
            ("StateMask", wintypes.ULONG),
        ]

    class SYSTEM_POWER_STATUS(ctypes.Structure):
        _fields_ = [
            ("ACLineStatus", ctypes.c_ubyte),
            ("BatteryFlag", ctypes.c_ubyte),
            ("BatteryLifePercent", ctypes.c_ubyte),
            ("SystemStatusFlag", ctypes.c_ubyte),
            ("BatteryLifeTime", wintypes.DWORD),
            ("BatteryFullLifeTime", wintypes.DWORD),
        ]

    kernel32.OpenProcess.restype = wintypes.HANDLE
    kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel32.SetProcessInformation.argtypes = [
        wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
    kernel32.SetProcessInformation.restype = wintypes.BOOL
    _has_get_process_information = hasattr(kernel32, "GetProcessInformation")
    if _has_get_process_information:
        kernel32.GetProcessInformation.argtypes = [
            wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
        kernel32.GetProcessInformation.restype = wintypes.BOOL
    user32.GetForegroundWindow.restype = wintypes.HWND
    user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    user32.IsWindowVisible.argtypes = [wintypes.HWND]
    user32.GetWindowTextLengthW.argtypes = [wintypes.HWND]
    _EnumWindowsProc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    user32.EnumWindows.argtypes = [_EnumWindowsProc, wintypes.LPARAM]
    kernel32.GetSystemPowerStatus.argtypes = [ctypes.c_void_p]

    if powrprof is not None:
        powrprof.PowerGetActiveScheme.argtypes = [
            wintypes.HANDLE, ctypes.POINTER(ctypes.POINTER(GUID))]
        powrprof.PowerGetActiveScheme.restype = wintypes.DWORD
        powrprof.PowerSetActiveScheme.argtypes = [wintypes.HANDLE, ctypes.POINTER(GUID)]
        powrprof.PowerSetActiveScheme.restype = wintypes.DWORD
        powrprof.PowerReadFriendlyName.argtypes = [
            wintypes.HANDLE, ctypes.POINTER(GUID), ctypes.POINTER(GUID),
            ctypes.POINTER(GUID), ctypes.c_void_p, ctypes.POINTER(wintypes.DWORD)]
        powrprof.PowerReadFriendlyName.restype = wintypes.DWORD
        for fn in ("PowerReadACValueIndex", "PowerReadDCValueIndex"):
            f = getattr(powrprof, fn)
            f.argtypes = [wintypes.HANDLE, ctypes.POINTER(GUID), ctypes.POINTER(GUID),
                          ctypes.POINTER(GUID), ctypes.POINTER(wintypes.DWORD)]
            f.restype = wintypes.DWORD
        for fn in ("PowerWriteACValueIndex", "PowerWriteDCValueIndex"):
            f = getattr(powrprof, fn)
            f.argtypes = [wintypes.HANDLE, ctypes.POINTER(GUID), ctypes.POINTER(GUID),
                          ctypes.POINTER(GUID), wintypes.DWORD]
            f.restype = wintypes.DWORD
        _has_overlay = hasattr(powrprof, "PowerGetEffectiveOverlayScheme")
        if _has_overlay:
            powrprof.PowerGetEffectiveOverlayScheme.argtypes = [ctypes.POINTER(GUID)]
            powrprof.PowerGetEffectiveOverlayScheme.restype = wintypes.DWORD
            powrprof.PowerSetActiveOverlayScheme.argtypes = [GUID]
            powrprof.PowerSetActiveOverlayScheme.restype = wintypes.DWORD
    else:  # pragma: no cover
        _has_overlay = False

    kernel32.LocalFree.argtypes = [ctypes.c_void_p]


# ---------------------------------------------------------------------------
# Process efficiency (EcoQoS)
# ---------------------------------------------------------------------------
def efficiency_supported() -> bool:
    if not IS_WINDOWS:
        return False
    ver = sys.getwindowsversion()
    # EcoQoS execution-speed throttling: Windows 10 1709 (build 16299)+;
    # fully effective on Windows 11.
    return ver.major >= 10 and ver.build >= 16299


def set_efficiency(pid: int, enabled: bool) -> Result:
    """Enable (EcoQoS) or release power throttling for a process.

    Releasing sets ControlMask=0, which hands the decision back to Windows
    (the default state for every process)."""
    if not efficiency_supported():
        return Result(False, "Efficiency mode needs Windows 10 (1709) or Windows 11.")
    handle = kernel32.OpenProcess(PROCESS_SET_INFORMATION, False, pid)
    if not handle:
        err = ctypes.get_last_error()
        return Result(False, f"Windows denied access (error {err}).", err)
    try:
        state = PROCESS_POWER_THROTTLING_STATE()
        state.Version = PROCESS_POWER_THROTTLING_CURRENT_VERSION
        if enabled:
            state.ControlMask = PROCESS_POWER_THROTTLING_EXECUTION_SPEED
            state.StateMask = PROCESS_POWER_THROTTLING_EXECUTION_SPEED
        else:
            state.ControlMask = 0
            state.StateMask = 0
        ok = kernel32.SetProcessInformation(
            handle, ProcessPowerThrottling, ctypes.byref(state), ctypes.sizeof(state))
        if not ok:
            err = ctypes.get_last_error()
            return Result(False, f"SetProcessInformation failed (error {err}).", err)
        return Result(True)
    finally:
        kernel32.CloseHandle(handle)


def get_power_throttling(pid: int) -> tuple[int, int] | None:
    """Raw (ControlMask, StateMask) of a process, or None if Windows can't report it."""
    if not IS_WINDOWS or not _has_get_process_information:
        return None
    handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not handle:
        return None
    try:
        state = PROCESS_POWER_THROTTLING_STATE()
        state.Version = PROCESS_POWER_THROTTLING_CURRENT_VERSION
        ok = kernel32.GetProcessInformation(
            handle, ProcessPowerThrottling, ctypes.byref(state), ctypes.sizeof(state))
        if not ok:
            return None
        return int(state.ControlMask), int(state.StateMask)
    finally:
        kernel32.CloseHandle(handle)


def set_power_throttling(pid: int, control: int, state_mask: int) -> Result:
    """Set exact (ControlMask, StateMask) values - used to restore a recorded original."""
    if not efficiency_supported():
        return Result(False, "Efficiency mode needs Windows 10 (1709) or Windows 11.")
    handle = kernel32.OpenProcess(PROCESS_SET_INFORMATION, False, pid)
    if not handle:
        err = ctypes.get_last_error()
        return Result(False, f"Windows denied access (error {err}).", err)
    try:
        st = PROCESS_POWER_THROTTLING_STATE()
        st.Version = PROCESS_POWER_THROTTLING_CURRENT_VERSION
        st.ControlMask = control
        st.StateMask = state_mask
        if not kernel32.SetProcessInformation(handle, ProcessPowerThrottling,
                                              ctypes.byref(st), ctypes.sizeof(st)):
            err = ctypes.get_last_error()
            return Result(False, f"SetProcessInformation failed (error {err}).", err)
        return Result(True)
    finally:
        kernel32.CloseHandle(handle)


def get_efficiency(pid: int) -> bool | None:
    """True/False when Windows reports the EcoQoS state, None when unknown."""
    if not IS_WINDOWS or not _has_get_process_information:
        return None
    handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not handle:
        return None
    try:
        state = PROCESS_POWER_THROTTLING_STATE()
        state.Version = PROCESS_POWER_THROTTLING_CURRENT_VERSION
        ok = kernel32.GetProcessInformation(
            handle, ProcessPowerThrottling, ctypes.byref(state), ctypes.sizeof(state))
        if not ok:
            return None
        return bool(state.ControlMask & PROCESS_POWER_THROTTLING_EXECUTION_SPEED
                    and state.StateMask & PROCESS_POWER_THROTTLING_EXECUTION_SPEED)
    finally:
        kernel32.CloseHandle(handle)


# ---------------------------------------------------------------------------
# Priority helpers (psutil handles the native calls)
# ---------------------------------------------------------------------------
def low_priority_value(idle: bool = False):
    if IS_WINDOWS:
        return IDLE_PRIORITY_CLASS if idle else BELOW_NORMAL_PRIORITY_CLASS
    return 19 if idle else 10


def above_normal_value():
    return ABOVE_NORMAL_PRIORITY_CLASS if IS_WINDOWS else -5


def normal_value():
    return NORMAL_PRIORITY_CLASS if IS_WINDOWS else 0


def foreground_pid() -> int | None:
    if not IS_WINDOWS:
        return None
    hwnd = user32.GetForegroundWindow()
    if not hwnd:
        return None
    pid = wintypes.DWORD()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    return int(pid.value) or None


def visible_window_pids() -> set[int]:
    """PIDs that own at least one visible top-level window."""
    if not IS_WINDOWS:
        return set()
    pids: set[int] = set()
    EnumWindowsProc = _EnumWindowsProc

    def callback(hwnd, _lparam):
        if user32.IsWindowVisible(hwnd) and user32.GetWindowTextLengthW(hwnd) > 0:
            pid = wintypes.DWORD()
            user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
            pids.add(int(pid.value))
        return True

    user32.EnumWindows(EnumWindowsProc(callback), 0)
    return pids


# ---------------------------------------------------------------------------
# Power status
# ---------------------------------------------------------------------------
def power_status() -> dict | None:
    if not IS_WINDOWS:
        return None
    s = SYSTEM_POWER_STATUS()
    if not kernel32.GetSystemPowerStatus(ctypes.byref(s)):
        return None
    return {
        "on_ac": s.ACLineStatus == 1,
        "battery_saver": s.SystemStatusFlag == 1,
        "no_battery": s.BatteryFlag == 128,
    }


def _active_scheme() -> "GUID | None":
    if not IS_WINDOWS or powrprof is None:
        return None
    p = ctypes.POINTER(GUID)()
    if powrprof.PowerGetActiveScheme(None, ctypes.byref(p)) != 0:
        return None
    g = GUID()
    ctypes.memmove(ctypes.byref(g), p, ctypes.sizeof(GUID))
    kernel32.LocalFree(p)
    return g


def active_plan_name() -> str | None:
    g = _active_scheme()
    if g is None:
        return None
    size = wintypes.DWORD(0)
    powrprof.PowerReadFriendlyName(None, ctypes.byref(g), None, None, None, ctypes.byref(size))
    if size.value == 0:
        return None
    buf = ctypes.create_string_buffer(size.value)
    if powrprof.PowerReadFriendlyName(None, ctypes.byref(g), None, None, buf, ctypes.byref(size)) != 0:
        return None
    return ctypes.wstring_at(buf)


def get_overlay() -> str | None:
    if not IS_WINDOWS or not _has_overlay:
        return None
    g = GUID()
    if powrprof.PowerGetEffectiveOverlayScheme(ctypes.byref(g)) != 0:
        return None
    return str(g)


def set_overlay(guid: str) -> Result:
    if not IS_WINDOWS or not _has_overlay:
        return Result(False, "The Windows power mode slider is not available on this system.")
    rc = powrprof.PowerSetActiveOverlayScheme(GUID.from_str(guid))
    if rc != 0:
        return Result(False, f"Windows refused the power mode change (error {rc}).", rc)
    return Result(True)


def overlay_name(guid: str | None) -> str | None:
    if guid is None:
        return None
    return OVERLAY_NAMES.get(guid.lower(), "Custom")


def read_processor_setting(setting: str) -> tuple[int, int] | None:
    """Read (AC, DC) values of a processor power setting on the active plan."""
    g = _active_scheme()
    if g is None:
        return None
    sub, st = GUID.from_str(SUB_PROCESSOR), GUID.from_str(setting)
    ac, dc = wintypes.DWORD(), wintypes.DWORD()
    if powrprof.PowerReadACValueIndex(None, ctypes.byref(g), ctypes.byref(sub),
                                      ctypes.byref(st), ctypes.byref(ac)) != 0:
        return None
    if powrprof.PowerReadDCValueIndex(None, ctypes.byref(g), ctypes.byref(sub),
                                      ctypes.byref(st), ctypes.byref(dc)) != 0:
        return None
    return int(ac.value), int(dc.value)


def write_processor_setting(setting: str, ac: int, dc: int) -> Result:
    g = _active_scheme()
    if g is None:
        return Result(False, "Could not read the active power plan.")
    sub, st = GUID.from_str(SUB_PROCESSOR), GUID.from_str(setting)
    rc = powrprof.PowerWriteACValueIndex(None, ctypes.byref(g), ctypes.byref(sub),
                                         ctypes.byref(st), ac)
    if rc == 0:
        rc = powrprof.PowerWriteDCValueIndex(None, ctypes.byref(g), ctypes.byref(sub),
                                             ctypes.byref(st), dc)
    if rc == 0:
        rc = powrprof.PowerSetActiveScheme(None, ctypes.byref(g))  # apply immediately
    if rc != 0:
        return Result(False, f"Windows refused the power plan change (error {rc}).", rc)
    return Result(True)


def power_settings_supported() -> bool:
    return IS_WINDOWS and powrprof is not None


# ---------------------------------------------------------------------------
# Elevation
# ---------------------------------------------------------------------------
def is_admin() -> bool:
    if not IS_WINDOWS:
        import os
        return hasattr(os, "geteuid") and os.geteuid() == 0
    try:
        return bool(shell32.IsUserAnAdmin())
    except OSError:
        return False


def relaunch_as_admin(args: str = "") -> bool:
    """Ask Windows (UAC) to start a new elevated copy. Returns True if launched."""
    if not IS_WINDOWS:
        return False
    from .paths import is_frozen
    if is_frozen():
        exe, params = sys.executable, args
    else:
        exe, params = sys.executable, f"-m coolcore {args}".strip()
    shell32.ShellExecuteW.restype = ctypes.c_void_p
    rc = shell32.ShellExecuteW(None, "runas", exe, params, None, 1)
    return (rc or 0) > 32
