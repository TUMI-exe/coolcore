"""Background monitoring thread.

All sampling happens on a single worker thread driven by a QTimer, so the UI
thread never blocks on system calls. The sampling interval adapts:

* window visible      -> ``update_interval_ms`` (default 1 s)
* hidden / in tray    -> ``background_interval_ms`` (default 5 s)

Process scans (the most expensive part) only run when something needs them:
the Process Manager / Temperature page is open, the optimiser engine is on,
or a one-click optimisation is in progress.
"""
from __future__ import annotations

import logging
import os
import sys
import time
from dataclasses import dataclass, field

import psutil
from PySide6.QtCore import QObject, Qt, QThread, QTimer, Signal, Slot

from . import winapi
from .processes import ProcInfo, ProcessScanner
from .sensors import SensorHub

log = logging.getLogger(__name__)


@dataclass
class Snapshot:
    ts: float
    cpu: float
    cpu_freq: float | None
    cpu_cores: int
    ram_percent: float
    ram_used: int
    ram_total: int
    disk_percent: float | None
    disk_used: int
    disk_total: int
    battery_percent: float | None
    battery_plugged: bool | None
    battery_secs_left: int | None
    power_mode: str
    proc_count: int
    uptime: float
    cpu_temp: float | None
    cpu_temp_source: str
    gpu_usage: float | None
    gpu_temp: float | None
    gpu_name: str | None
    gpu_source: str
    all_temps: list = field(default_factory=list)
    processes: list[ProcInfo] | None = None


def _system_drive() -> str:
    if sys.platform == "win32":
        return os.environ.get("SystemDrive", "C:") + "\\"
    return "/"


def describe_power_mode() -> str:
    if winapi.IS_WINDOWS:
        parts = []
        plan = winapi.active_plan_name()
        overlay = winapi.overlay_name(winapi.get_overlay())
        status = winapi.power_status() or {}
        if overlay:
            parts.append(overlay)
        if plan and plan != overlay:
            parts.append(f"{plan} plan")
        if status.get("battery_saver"):
            parts.append("Energy saver on")
        return " · ".join(parts) if parts else "Unknown"
    for path in ("/sys/firmware/acpi/platform_profile",):
        try:
            with open(path, encoding="utf-8") as fh:
                return fh.read().strip().replace("-", " ").title()
        except OSError:
            pass
    return "Not reported by this system"


class MonitorWorker(QObject):
    snapshot = Signal(object)

    def __init__(self, settings):
        super().__init__()
        self.settings = settings
        self._timer: QTimer | None = None
        self._visible = True
        self._process_demand: set[str] = set()
        self._last_proc_scan = 0.0
        self._last_power = 0.0
        self._power_mode = "Unknown"
        self._sensor_hub: SensorHub | None = None
        self._scanner = ProcessScanner()
        self._disk = _system_drive()
        self._com = False

    @Slot()
    def start(self):
        if sys.platform == "win32":
            try:
                import pythoncom
                pythoncom.CoInitializeEx(0)  # COINIT_MULTITHREADED for WMI
                self._com = True
            except Exception:
                pass
        self._sensor_hub = SensorHub(self.settings.get("lhm_http_port", 8085))
        psutil.cpu_percent(None)  # prime
        self._timer = QTimer()
        self._timer.timeout.connect(self.tick)
        self._apply_interval()
        self._timer.start()
        QTimer.singleShot(300, self.tick)

    @Slot()
    def stop(self):
        if self._timer:
            self._timer.stop()
            self._timer = None  # destroyed here, in the thread that owns it
        if self._sensor_hub:
            self._sensor_hub.close()
        if self._com:
            try:
                import pythoncom
                pythoncom.CoUninitialize()
            except Exception:
                pass

    @Slot(bool)
    def set_visible(self, visible: bool):
        self._visible = visible
        self._apply_interval()

    @Slot(str, bool)
    def set_process_demand(self, who: str, needed: bool):
        if needed:
            first = not self._process_demand
            self._process_demand.add(who)
            if first:
                self._last_proc_scan = 0.0
        else:
            self._process_demand.discard(who)

    @Slot()
    def refresh_settings(self):
        self._apply_interval()

    def _apply_interval(self):
        if self._timer is None:
            return
        key = "update_interval_ms" if self._visible else "background_interval_ms"
        self._timer.setInterval(int(self.settings.get(key, 1000)))

    def _proc_scan_period(self) -> float:
        if "ui" in self._process_demand and self._visible:
            return 2.0
        if "oneclick" in self._process_demand:
            return 2.0
        return 5.0 if self._visible else 10.0

    @Slot()
    def tick(self):
        try:
            self.snapshot.emit(self._sample())
        except Exception:  # keep monitoring even if one read fails
            log.exception("Monitoring sample failed")

    def _sample(self) -> Snapshot:
        now = time.time()
        cpu = psutil.cpu_percent(None)
        try:
            freq = psutil.cpu_freq()
            cpu_freq = freq.current if freq else None
        except Exception:
            cpu_freq = None
        vm = psutil.virtual_memory()
        try:
            du = psutil.disk_usage(self._disk)
            disk = (du.percent, du.used, du.total)
        except OSError:
            disk = (None, 0, 0)
        try:
            bat = psutil.sensors_battery()
        except Exception:
            bat = None
        if now - self._last_power > 10:
            self._power_mode = describe_power_mode()
            self._last_power = now
        sensors = self._sensor_hub.read()

        processes = None
        if self._process_demand and now - self._last_proc_scan >= self._proc_scan_period():
            processes = self._scanner.scan()
            self._last_proc_scan = now
            proc_count = len(processes)
        else:
            proc_count = len(psutil.pids())

        secs = None
        if bat and bat.secsleft not in (psutil.POWER_TIME_UNLIMITED, psutil.POWER_TIME_UNKNOWN):
            secs = int(bat.secsleft)
        return Snapshot(
            ts=now, cpu=cpu, cpu_freq=cpu_freq, cpu_cores=psutil.cpu_count() or 1,
            ram_percent=vm.percent, ram_used=vm.total - vm.available, ram_total=vm.total,
            disk_percent=disk[0], disk_used=disk[1], disk_total=disk[2],
            battery_percent=bat.percent if bat else None,
            battery_plugged=bat.power_plugged if bat else None,
            battery_secs_left=secs,
            power_mode=self._power_mode,
            proc_count=proc_count,
            uptime=now - psutil.boot_time(),
            cpu_temp=sensors.cpu_temp, cpu_temp_source=sensors.cpu_temp_source,
            gpu_usage=sensors.gpu_usage, gpu_temp=sensors.gpu_temp,
            gpu_name=sensors.gpu_name, gpu_source=sensors.gpu_source,
            all_temps=sensors.all_temps,
            processes=processes,
        )


class Monitor(QObject):
    """Owns the worker thread. Use the signals/slots from the UI thread."""

    snapshot = Signal(object)
    _set_visible = Signal(bool)
    _set_demand = Signal(str, bool)
    _refresh = Signal()
    _stop = Signal()

    def __init__(self, settings, parent=None):
        super().__init__(parent)
        self.thread = QThread()
        self.thread.setObjectName("CoolCoreMonitor")
        self.worker = MonitorWorker(settings)
        self.worker.moveToThread(self.thread)
        self.thread.started.connect(self.worker.start)
        self.worker.snapshot.connect(self.snapshot)
        self._set_visible.connect(self.worker.set_visible)
        self._set_demand.connect(self.worker.set_process_demand)
        self._refresh.connect(self.worker.refresh_settings)
        self._stop.connect(self.worker.stop, Qt.BlockingQueuedConnection)

    def start(self):
        self.thread.start(QThread.LowPriority)

    def stop(self):
        if self.thread.isRunning():
            self._stop.emit()
        self.thread.quit()
        self.thread.wait(3000)

    def set_visible(self, visible: bool):
        self._set_visible.emit(visible)

    def need_processes(self, who: str, needed: bool):
        self._set_demand.emit(who, needed)

    def refresh_settings(self):
        self._refresh.emit()
