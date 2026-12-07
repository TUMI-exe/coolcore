"""Hardware sensor readings (temperatures and GPU load).

Windows does not expose CPU temperature through a standard user-mode API, so
CoolCore uses the most reliable *real* source available, in this order:

1. LibreHardwareMonitor (free, open source) if it is running - read through
   its WMI namespace ``root\\LibreHardwareMonitor`` or its local web server.
   This gives accurate CPU package / GPU temperatures for most hardware.
2. NVIDIA NVML (``nvml.dll``, installed with every NVIDIA driver) for NVIDIA
   GPU temperature and load.
3. Windows performance counters:
   * ``\\GPU Engine(*)\\Utilization Percentage`` for GPU load (same source as
     Task Manager, works for Intel / AMD / NVIDIA on WDDM 2.0+).
   * ``\\Thermal Zone Information(*)\\Temperature`` - the ACPI thermal zone
     reported by the firmware. This is an approximation of system/CPU heat
     and is labelled as such.
4. ``psutil.sensors_temperatures()`` on Linux (development only).

If none of these produce a plausible value the reading is ``None`` and the UI
shows "Sensor unavailable". No value is ever estimated or simulated.
"""
from __future__ import annotations

import ctypes
import json
import logging
import sys
import time
import urllib.request
from dataclasses import dataclass, field

import psutil

log = logging.getLogger(__name__)
IS_WINDOWS = sys.platform == "win32"

PLAUSIBLE_MIN_C = 5.0
PLAUSIBLE_MAX_C = 125.0


def plausible(value) -> bool:
    try:
        return value is not None and PLAUSIBLE_MIN_C <= float(value) <= PLAUSIBLE_MAX_C
    except (TypeError, ValueError):
        return False


@dataclass
class SensorReading:
    cpu_temp: float | None = None
    cpu_temp_source: str = "Sensor unavailable"
    gpu_usage: float | None = None
    gpu_temp: float | None = None
    gpu_name: str | None = None
    gpu_source: str = "Sensor unavailable"
    all_temps: list = field(default_factory=list)   # [(label, value, source)]


# ---------------------------------------------------------------------------
# NVIDIA NVML
# ---------------------------------------------------------------------------
class Nvml:
    def __init__(self):
        self.lib = None
        self.handle = None
        self.name = None
        try:
            if IS_WINDOWS:
                candidates = ["nvml.dll",
                              r"C:\Program Files\NVIDIA Corporation\NVSMI\nvml.dll"]
            else:
                candidates = ["libnvidia-ml.so.1"]
            for c in candidates:
                try:
                    self.lib = ctypes.CDLL(c)
                    break
                except OSError:
                    continue
            if self.lib is None:
                return
            if self.lib.nvmlInit_v2() != 0:
                self.lib = None
                return
            handle = ctypes.c_void_p()
            if self.lib.nvmlDeviceGetHandleByIndex_v2(0, ctypes.byref(handle)) != 0:
                self.lib = None
                return
            self.handle = handle
            buf = ctypes.create_string_buffer(96)
            if self.lib.nvmlDeviceGetName(handle, buf, 96) == 0:
                self.name = buf.value.decode(errors="replace")
        except Exception as exc:  # pragma: no cover - hardware specific
            log.debug("NVML unavailable: %s", exc)
            self.lib = None

    @property
    def available(self) -> bool:
        return self.lib is not None and self.handle is not None

    def read(self) -> tuple[float | None, float | None]:
        if not self.available:
            return None, None
        temp = ctypes.c_uint()
        t = None
        if self.lib.nvmlDeviceGetTemperature(self.handle, 0, ctypes.byref(temp)) == 0:
            t = float(temp.value)

        class Util(ctypes.Structure):
            _fields_ = [("gpu", ctypes.c_uint), ("memory", ctypes.c_uint)]

        util = Util()
        u = None
        if self.lib.nvmlDeviceGetUtilizationRates(self.handle, ctypes.byref(util)) == 0:
            u = float(util.gpu)
        return u, t

    def close(self):
        if self.lib is not None:
            try:
                self.lib.nvmlShutdown()
            except Exception:
                pass


# ---------------------------------------------------------------------------
# Windows performance counters (PDH)
# ---------------------------------------------------------------------------
if IS_WINDOWS:
    from ctypes import wintypes

    class _PdhValueUnion(ctypes.Union):
        _fields_ = [("longValue", ctypes.c_long), ("doubleValue", ctypes.c_double),
                    ("largeValue", ctypes.c_longlong), ("AnsiStringValue", ctypes.c_char_p),
                    ("WideStringValue", ctypes.c_wchar_p)]

    class PDH_FMT_COUNTERVALUE(ctypes.Structure):
        _fields_ = [("CStatus", wintypes.DWORD), ("u", _PdhValueUnion)]

    class PDH_FMT_COUNTERVALUE_ITEM_W(ctypes.Structure):
        _fields_ = [("szName", ctypes.c_wchar_p), ("FmtValue", PDH_FMT_COUNTERVALUE)]

    PDH_FMT_DOUBLE = 0x00000200
    PDH_FMT_NOCAP100 = 0x00008000
    PDH_MORE_DATA = 0x800007D2


class PdhCounterArray:
    """A wildcard performance counter read as {instance: value}."""

    def __init__(self, path: str):
        self.ok = False
        if not IS_WINDOWS:
            return
        try:
            self.pdh = ctypes.WinDLL("pdh")
            self.query = wintypes.HANDLE()
            self.counter = wintypes.HANDLE()
            if self.pdh.PdhOpenQueryW(None, None, ctypes.byref(self.query)) != 0:
                return
            if self.pdh.PdhAddEnglishCounterW(self.query, path, None,
                                              ctypes.byref(self.counter)) != 0:
                self.pdh.PdhCloseQuery(self.query)
                return
            self.pdh.PdhCollectQueryData(self.query)  # prime rate counters
            self.ok = True
        except Exception as exc:  # pragma: no cover
            log.debug("PDH counter %s unavailable: %s", path, exc)

    def read(self) -> dict[str, float] | None:
        if not self.ok:
            return None
        if self.pdh.PdhCollectQueryData(self.query) != 0:
            return None
        size = wintypes.DWORD(0)
        count = wintypes.DWORD(0)
        fmt = PDH_FMT_DOUBLE | PDH_FMT_NOCAP100
        rc = self.pdh.PdhGetFormattedCounterArrayW(self.counter, fmt, ctypes.byref(size),
                                                   ctypes.byref(count), None)
        if (rc & 0xFFFFFFFF) != PDH_MORE_DATA or size.value == 0:
            return {} if count.value == 0 else None
        buf = (ctypes.c_byte * size.value)()
        rc = self.pdh.PdhGetFormattedCounterArrayW(self.counter, fmt, ctypes.byref(size),
                                                   ctypes.byref(count), buf)
        if rc != 0:
            return None
        items = ctypes.cast(buf, ctypes.POINTER(PDH_FMT_COUNTERVALUE_ITEM_W))
        out = {}
        for i in range(count.value):
            item = items[i]
            if item.FmtValue.CStatus in (0, 1):  # PDH_CSTATUS_VALID_DATA / NEW_DATA
                out[item.szName] = item.FmtValue.u.doubleValue
        return out

    def close(self):
        if self.ok:
            self.pdh.PdhCloseQuery(self.query)
            self.ok = False


def gpu_usage_from_engines(values: dict[str, float]) -> float | None:
    """Task Manager style: sum utilisation per engine type, report the busiest type."""
    if not values:
        return None
    per_type: dict[str, float] = {}
    for name, v in values.items():
        etype = name.split("engtype_")[-1] if "engtype_" in name else "other"
        per_type[etype] = per_type.get(etype, 0.0) + max(0.0, v)
    return min(100.0, max(per_type.values())) if per_type else None


# ---------------------------------------------------------------------------
# LibreHardwareMonitor
# ---------------------------------------------------------------------------
CPU_TEMP_PREFERENCE = (
    "cpu package", "core (tctl/tdie)", "cpu (tctl/tdie)", "core (tctl)", "tctl", "tdie",
    "package", "core max", "core average", "cpu cores", "cpu core",
)
GPU_TEMP_PREFERENCE = ("gpu core", "gpu hot spot", "gpu", "gpu package")
GPU_LOAD_PREFERENCE = ("gpu core", "d3d 3d", "gpu")


def _pick(candidates: list[tuple[str, float]], prefs) -> float | None:
    for p in prefs:
        for name, value in candidates:
            if name.lower() == p and plausible_or_load(value):
                return value
    for p in prefs:
        for name, value in candidates:
            if p in name.lower() and plausible_or_load(value):
                return value
    return None


def plausible_or_load(v) -> bool:
    return v is not None and -1 < float(v) < 126


def interpret_lhm_sensors(sensors: list[dict]) -> SensorReading:
    """sensors: dicts with Identifier, Name, SensorType, Value."""
    r = SensorReading()
    cpu_t, gpu_t, gpu_l = [], [], []
    for s in sensors:
        ident = (s.get("Identifier") or "").lower()
        name = s.get("Name") or ""
        stype = (s.get("SensorType") or "").lower()
        value = s.get("Value")
        if value is None:
            continue
        value = float(value)
        if stype == "temperature" and plausible(value):
            r.all_temps.append((name, value, "LibreHardwareMonitor"))
        if ident.startswith(("/intelcpu", "/amdcpu", "/cpu")):
            if stype == "temperature":
                cpu_t.append((name, value))
        elif ident.startswith(("/gpu-nvidia", "/gpu-amd", "/gpu-intel", "/nvidiagpu",
                               "/atigpu", "/gpu")):
            if stype == "temperature":
                gpu_t.append((name, value))
            elif stype == "load":
                gpu_l.append((name, value))
    t = _pick(cpu_t, CPU_TEMP_PREFERENCE)
    if plausible(t):
        r.cpu_temp, r.cpu_temp_source = t, "LibreHardwareMonitor"
    gt = _pick(gpu_t, GPU_TEMP_PREFERENCE)
    if plausible(gt):
        r.gpu_temp = gt
        r.gpu_source = "LibreHardwareMonitor"
    gl = _pick(gpu_l, GPU_LOAD_PREFERENCE)
    if gl is not None:
        r.gpu_usage = max(0.0, min(100.0, gl))
        r.gpu_source = "LibreHardwareMonitor"
    return r


class LhmWmi:
    """Reads LibreHardwareMonitor's WMI namespace (requires pywin32)."""

    def __init__(self):
        self.service = None
        self._last_try = 0.0

    def _connect(self) -> bool:
        if not IS_WINDOWS:
            return False
        now = time.monotonic()
        if self.service is not None:
            return True
        if now - self._last_try < 30:  # don't hammer WMI when LHM isn't running
            return False
        self._last_try = now
        try:
            import pythoncom  # noqa: F401  (COM is initialised by the monitor thread)
            import win32com.client
            locator = win32com.client.Dispatch("WbemScripting.SWbemLocator")
            self.service = locator.ConnectServer(".", r"root\LibreHardwareMonitor")
            return True
        except Exception as exc:
            log.debug("LibreHardwareMonitor WMI not available: %s", exc)
            self.service = None
            return False

    def read(self) -> list[dict] | None:
        if not self._connect():
            return None
        try:
            rows = self.service.ExecQuery(
                "SELECT Identifier, Name, SensorType, Value, Parent FROM Sensor "
                "WHERE SensorType='Temperature' OR SensorType='Load'")
            out = [{"Identifier": r.Identifier, "Name": r.Name, "SensorType": r.SensorType,
                    "Value": r.Value, "Parent": r.Parent} for r in rows]
            if not out:
                self.service = None
                return None
            return out
        except Exception as exc:
            log.debug("LibreHardwareMonitor WMI read failed: %s", exc)
            self.service = None
            return None


class LhmHttp:
    """Reads LibreHardwareMonitor's optional local web server (data.json)."""

    def __init__(self, port: int = 8085):
        self.port = port
        self._last_fail = 0.0

    def read(self) -> list[dict] | None:
        if time.monotonic() - self._last_fail < 30:
            return None
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{self.port}/data.json",
                                        timeout=0.5) as resp:
                tree = json.loads(resp.read().decode("utf-8", "replace"))
        except Exception:
            self._last_fail = time.monotonic()
            return None
        out: list[dict] = []

        def walk(node, hw_ident=""):
            ident = node.get("SensorId") or ""
            text = node.get("Text") or ""
            value = node.get("Value") or ""
            if ident and isinstance(value, str) and value.strip():
                parts = ident.strip("/").split("/")
                stype = parts[-2] if len(parts) >= 2 else ""
                num = value.replace(",", ".").split(" ")[0]
                try:
                    out.append({"Identifier": ident, "Name": text,
                                "SensorType": stype.capitalize(), "Value": float(num)})
                except ValueError:
                    pass
            for child in node.get("Children") or []:
                walk(child, hw_ident)

        walk(tree)
        return out or None


# ---------------------------------------------------------------------------
# Sensor hub
# ---------------------------------------------------------------------------
class SensorHub:
    """Collects the best available real readings. Use from one thread only."""

    def __init__(self, lhm_port: int = 8085):
        self.nvml = Nvml()
        self.lhm_wmi = LhmWmi()
        self.lhm_http = LhmHttp(lhm_port)
        self.gpu_engines = PdhCounterArray(r"\GPU Engine(*)\Utilization Percentage")
        self.thermal_zone = PdhCounterArray(r"\Thermal Zone Information(*)\Temperature")
        self._gpu_name = self.nvml.name

    def read(self) -> SensorReading:
        r = SensorReading()
        lhm = self.lhm_wmi.read() if IS_WINDOWS else None
        if lhm is None:
            lhm = self.lhm_http.read()
        if lhm:
            r = interpret_lhm_sensors(lhm)

        # NVIDIA NVML for GPU when LHM did not provide it
        if self.nvml.available and (r.gpu_temp is None or r.gpu_usage is None):
            usage, temp = self.nvml.read()
            if r.gpu_usage is None and usage is not None:
                r.gpu_usage = usage
                r.gpu_source = "NVIDIA driver (NVML)"
            if r.gpu_temp is None and plausible(temp):
                r.gpu_temp = temp
                r.gpu_source = "NVIDIA driver (NVML)"
                r.all_temps.append(("GPU (NVIDIA)", temp, "NVML"))
        r.gpu_name = self._gpu_name

        # Windows GPU engine counters (any vendor)
        if r.gpu_usage is None and self.gpu_engines.ok:
            usage = gpu_usage_from_engines(self.gpu_engines.read() or {})
            if usage is not None:
                r.gpu_usage = usage
                if r.gpu_source == "Sensor unavailable":
                    r.gpu_source = "Windows performance counters"

        # ACPI thermal zone (approximate) if no CPU sensor yet
        if r.cpu_temp is None and self.thermal_zone.ok:
            zones = self.thermal_zone.read() or {}
            temps = []
            for name, kelvin in zones.items():
                c = kelvin - 273.15
                if plausible(c):
                    temps.append(c)
                    r.all_temps.append((f"ACPI thermal zone {name}", c, "Windows"))
            if temps:
                r.cpu_temp = max(temps)
                r.cpu_temp_source = "ACPI thermal zone (approximate)"

        # Linux / development fallback
        if r.cpu_temp is None and hasattr(psutil, "sensors_temperatures"):
            try:
                temps = psutil.sensors_temperatures() or {}
            except Exception:
                temps = {}
            best = None
            for chip, entries in temps.items():
                for e in entries:
                    if plausible(e.current):
                        r.all_temps.append((f"{chip} {e.label}".strip(), e.current, "lm-sensors"))
                        if chip in ("coretemp", "k10temp", "zenpower", "cpu_thermal") and best is None:
                            best = e.current
            if best is not None:
                r.cpu_temp, r.cpu_temp_source = best, "lm-sensors"
        return r

    def close(self):
        self.nvml.close()
        self.gpu_engines.close()
        self.thermal_zone.close()
