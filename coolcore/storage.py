"""Local SQLite storage for performance history and the optimisation activity log.

Data stays on this PC. History is down-sampled (one row every 10 s) and pruned
to the retention period so the database stays small (about 1-3 MB per week).
"""
from __future__ import annotations

import sqlite3
import threading
import time
from pathlib import Path

from .paths import data_dir

SCHEMA = """
CREATE TABLE IF NOT EXISTS history (
    ts REAL PRIMARY KEY,
    cpu REAL, ram REAL, cpu_temp REAL, gpu REAL, gpu_temp REAL, disk REAL, battery REAL
);
CREATE TABLE IF NOT EXISTS activity (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts REAL NOT NULL,
    category TEXT NOT NULL,
    message TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS activity_ts ON activity(ts);
"""

MAX_ACTIVITY_ROWS = 5000
HISTORY_COLUMNS = ("cpu", "ram", "cpu_temp", "gpu", "gpu_temp", "disk", "battery")


class Storage:
    def __init__(self, path: Path | None = None):
        self.path = path or (data_dir() / "coolcore.db")
        self._lock = threading.Lock()
        self._conn = sqlite3.connect(str(self.path), check_same_thread=False)
        self._conn.execute("PRAGMA journal_mode=WAL")
        self._conn.execute("PRAGMA synchronous=NORMAL")
        self._conn.executescript(SCHEMA)
        self._conn.commit()
        self._listeners = []

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    # History ---------------------------------------------------------------
    def add_history(self, ts: float, values: dict) -> None:
        row = [ts] + [values.get(c) for c in HISTORY_COLUMNS]
        with self._lock:
            self._conn.execute(
                "INSERT OR REPLACE INTO history VALUES (?,?,?,?,?,?,?,?)", row
            )
            self._conn.commit()

    def add_history_many(self, rows: list[tuple[float, dict]]) -> None:
        if not rows:
            return
        data = [[ts] + [v.get(c) for c in HISTORY_COLUMNS] for ts, v in rows]
        with self._lock:
            self._conn.executemany("INSERT OR REPLACE INTO history VALUES (?,?,?,?,?,?,?,?)", data)
            self._conn.commit()

    def history(self, since: float, max_points: int = 600) -> list[tuple]:
        """Return rows (ts, cpu, ram, cpu_temp, gpu, gpu_temp, disk, battery),
        averaged into at most ``max_points`` buckets."""
        now = time.time()
        span = max(now - since, 1.0)
        bucket = max(span / max_points, 1.0)
        cols = ", ".join(f"AVG({c})" for c in HISTORY_COLUMNS)
        sql = (
            f"SELECT MIN(ts), {cols} FROM history WHERE ts >= ? "
            f"GROUP BY CAST((ts - ?) / ? AS INTEGER) ORDER BY 1"
        )
        with self._lock:
            return self._conn.execute(sql, (since, since, bucket)).fetchall()

    def history_stats(self, since: float) -> dict:
        cols = ", ".join(f"AVG({c}), MAX({c})" for c in HISTORY_COLUMNS)
        with self._lock:
            row = self._conn.execute(
                f"SELECT COUNT(*), {cols} FROM history WHERE ts >= ?", (since,)
            ).fetchone()
        out = {"count": row[0]}
        for i, c in enumerate(HISTORY_COLUMNS):
            out[c] = (row[1 + i * 2], row[2 + i * 2])
        return out

    def prune(self, retention_days: int) -> None:
        cutoff = time.time() - max(1, retention_days) * 86400
        with self._lock:
            self._conn.execute("DELETE FROM history WHERE ts < ?", (cutoff,))
            self._conn.execute(
                "DELETE FROM activity WHERE id NOT IN "
                "(SELECT id FROM activity ORDER BY id DESC LIMIT ?)",
                (MAX_ACTIVITY_ROWS,),
            )
            self._conn.commit()

    # Activity log ----------------------------------------------------------
    def add_listener(self, fn) -> None:
        self._listeners.append(fn)

    def log(self, category: str, message: str) -> None:
        ts = time.time()
        with self._lock:
            self._conn.execute(
                "INSERT INTO activity (ts, category, message) VALUES (?,?,?)",
                (ts, category, message),
            )
            self._conn.commit()
        for fn in list(self._listeners):
            try:
                fn(ts, category, message)
            except Exception:  # listener errors must never break logging
                pass

    def activity(self, limit: int = 300) -> list[tuple]:
        with self._lock:
            return self._conn.execute(
                "SELECT ts, category, message FROM activity ORDER BY id DESC LIMIT ?",
                (limit,),
            ).fetchall()

    def clear_activity(self) -> None:
        with self._lock:
            self._conn.execute("DELETE FROM activity")
            self._conn.commit()
