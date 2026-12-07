"""Persistent recovery journal.

Every change CoolCore makes to the system is written here *before* it is
applied (status "pending"), then marked "applied", "failed", "restored" or
"skipped". If CoolCore stops unexpectedly, the next launch finds the entries
that are still pending/applied and offers to restore them. Writes are atomic
(write temp file, fsync, replace).
"""
from __future__ import annotations

import json
import os
import threading
import time
import uuid
from pathlib import Path

from .paths import data_dir

ACTIVE = ("pending", "applied")
MAX_CLOSED = 300


class Journal:
    def __init__(self, path: Path | None = None):
        self.path = path or (data_dir() / "recovery_journal.json")
        self._lock = threading.RLock()
        self.entries: list[dict] = []
        self.load()

    def load(self):
        with self._lock:
            try:
                data = json.loads(self.path.read_text(encoding="utf-8"))
                self.entries = data.get("entries", []) if isinstance(data, dict) else []
            except (OSError, ValueError):
                self.entries = []

    def _save(self):
        closed = [e for e in self.entries if e["status"] not in ACTIVE]
        if len(closed) > MAX_CLOSED:
            drop = {id(e) for e in closed[:len(closed) - MAX_CLOSED]}
            self.entries = [e for e in self.entries if id(e) not in drop]
        tmp = self.path.with_suffix(".tmp")
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump({"version": 1, "entries": self.entries}, fh, indent=1)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, self.path)

    def add(self, kind: str, target: dict, label: str, original, applied, source: str,
            group: str) -> dict:
        with self._lock:
            e = {"id": uuid.uuid4().hex[:12], "group": group, "kind": kind, "target": target,
                 "label": label, "original": original, "applied": applied, "source": source,
                 "status": "pending", "created": time.time(), "updated": time.time(), "note": ""}
            self.entries.append(e)
            self._save()
            return e

    def mark(self, entry: dict, status: str, note: str = ""):
        with self._lock:
            entry["status"] = status
            entry["updated"] = time.time()
            if note:
                entry["note"] = note
            self._save()

    def active(self, kinds: set[str] | None = None) -> list[dict]:
        with self._lock:
            return [e for e in self.entries if e["status"] in ACTIVE
                    and (kinds is None or e["kind"] in kinds)]

    def recent(self, n: int = 200) -> list[dict]:
        with self._lock:
            return list(reversed(self.entries[-n:]))
