"""Timed self-test used by CI and the manual test procedure.

Starts normally, waits for start-up to settle, then measures CoolCore's *own*
CPU and memory use with the window visible and then hidden (background mode),
records what was read from the system and confirms that nothing was changed.
Writes a JSON report and exits. Nothing here modifies the system.
"""
from __future__ import annotations

import json
import os
import platform
import time

import psutil
from PySide6.QtCore import QTimer


def schedule_selftest(app, out_path: str, seconds: int = 60):
    proc = psutil.Process(os.getpid())
    report = {"started": time.time(), "platform": platform.platform(),
              "python": platform.python_version(), "first_launch": app.first_launch,
              "safe_test_mode": app.engine.safe_mode,
              "journal_active_at_start": len(app.journal.active())}
    warmup = 15
    half = max(10, (seconds - warmup) // 2)

    def cpu_total():
        t = proc.cpu_times()
        return t.user + t.system

    def start_visible():
        report["rss_mb_after_startup"] = round(proc.memory_info().rss / 1048576, 1)
        report["_t0"] = (time.time(), cpu_total())
        QTimer.singleShot(half * 1000, start_hidden)

    def start_hidden():
        t0, c0 = report.pop("_t0")
        wall = time.time() - t0
        report["visible"] = {"seconds": round(wall, 1),
                             "cpu_percent_of_one_core": round((cpu_total() - c0) / wall * 100, 2),
                             "cpu_percent_of_total": round((cpu_total() - c0) / wall * 100 /
                                                           (psutil.cpu_count() or 1), 2),
                             "rss_mb": round(proc.memory_info().rss / 1048576, 1)}
        snap = app.engine.last_snapshot
        if snap is not None:
            report["readings"] = {
                "cpu_percent": snap.cpu, "ram_percent": snap.ram_percent,
                "cpu_temp": snap.cpu_temp, "cpu_temp_source": snap.cpu_temp_source,
                "gpu_usage": snap.gpu_usage, "gpu_temp": snap.gpu_temp,
                "gpu_source": snap.gpu_source, "battery_percent": snap.battery_percent,
                "power_mode": snap.power_mode, "process_count": snap.proc_count,
                "uptime_s": round(snap.uptime)}
            report["psutil_crosscheck"] = {"ram_percent": psutil.virtual_memory().percent,
                                           "process_count": len(psutil.pids())}
        app.window.hide()
        report["_t1"] = (time.time(), cpu_total())
        QTimer.singleShot(half * 1000, finish)

    def finish():
        t1, c1 = report.pop("_t1")
        wall = time.time() - t1
        report["background"] = {"seconds": round(wall, 1),
                                "cpu_percent_of_one_core": round((cpu_total() - c1) / wall * 100, 2),
                                "cpu_percent_of_total": round((cpu_total() - c1) / wall * 100 /
                                                              (psutil.cpu_count() or 1), 2),
                                "rss_mb": round(proc.memory_info().rss / 1048576, 1)}
        report["journal_active_at_end"] = len(app.journal.active())
        report["system_changes_made"] = len(app.journal.entries)
        report["passed_no_changes"] = report["system_changes_made"] == 0
        report["finished"] = time.time()
        with open(out_path, "w", encoding="utf-8") as fh:
            json.dump(report, fh, indent=2)
        app.quit()

    QTimer.singleShot(warmup * 1000, start_visible)
