"""User settings, stored as JSON in the local data folder."""
from __future__ import annotations

import copy
import json
import logging
import threading
from pathlib import Path
from typing import Any

from .paths import data_dir

log = logging.getLogger(__name__)

MODES = ("smart", "cooling", "performance", "battery")
MODE_LABELS = {
    "smart": "Smart",
    "cooling": "Cooling",
    "performance": "Performance",
    "battery": "Battery Saver",
}

# Executable names (lower case) that CoolCore never restricts by default.
DEFAULT_PROTECTED_APPS = [
    {"exe": "fl64.exe", "label": "FL Studio (64-bit)"},
    {"exe": "fl.exe", "label": "FL Studio"},
    {"exe": "photoshop.exe", "label": "Adobe Photoshop"},
    {"exe": "adobe premiere pro.exe", "label": "Adobe Premiere Pro"},
    {"exe": "afterfx.exe", "label": "Adobe After Effects"},
    {"exe": "illustrator.exe", "label": "Adobe Illustrator"},
    {"exe": "obs64.exe", "label": "OBS Studio"},
    {"exe": "ableton live 12 suite.exe", "label": "Ableton Live 12"},
    {"exe": "ableton live 11 suite.exe", "label": "Ableton Live 11"},
    {"exe": "reaper.exe", "label": "REAPER"},
    {"exe": "studio one.exe", "label": "Studio One"},
    {"exe": "cubase13.exe", "label": "Cubase 13"},
    {"exe": "audacity.exe", "label": "Audacity"},
    {"exe": "resolve.exe", "label": "DaVinci Resolve"},
    {"exe": "blender.exe", "label": "Blender"},
    {"exe": "steam.exe", "label": "Steam"},
    {"exe": "epicgameslauncher.exe", "label": "Epic Games Launcher"},
    {"exe": "discord.exe", "label": "Discord (voice / streaming)"},
    {"exe": "zoom.exe", "label": "Zoom"},
    {"exe": "ms-teams.exe", "label": "Microsoft Teams"},
    {"exe": "mixora.exe", "label": "Mixora"},
    {"exe": "bitwig studio.exe", "label": "Bitwig Studio"},
    {"exe": "cubase14.exe", "label": "Cubase 14"},
    {"exe": "protools.exe", "label": "Pro Tools"},
    {"exe": "logic.exe", "label": "Logic / DAW"},
    {"exe": "streamlabs obs.exe", "label": "Streamlabs"},
    {"exe": "bdcam.exe", "label": "Bandicam (recording)"},
    {"exe": "nvidia broadcast.exe", "label": "NVIDIA Broadcast"},
    {"exe": "media encoder.exe", "label": "Adobe Media Encoder (exports)"},
    {"exe": "handbrake.exe", "label": "HandBrake (exports)"},
    {"exe": "spotify.exe", "label": "Spotify (audio playback)"},
    {"exe": "vlc.exe", "label": "VLC media player"},
    {"exe": "voicemeeter.exe", "label": "Voicemeeter"},
]

SETTINGS_VERSION = 2

DEFAULTS: dict[str, Any] = {
    "settings_version": SETTINGS_VERSION,
    "safe_test_mode": True,              # read-only until the user leaves it
    "safety_acknowledged": False,        # user read the safety information
    "manual_test_passed": False,         # a manual optimise + verified restore succeeded
    "approved_apps": [],                 # allowlist for automatic optimisation (exe names)
    "mode": "smart",
    "optimiser_enabled": False,          # automatic optimisation (off by default)
    "auto_cooling": False,               # apply Cooling Mode automatically on sustained heat
    "temp_warning": 85,                  # degrees C
    "temp_critical": 95,
    "temp_sustain_seconds": 30,
    "temp_recover_seconds": 60,
    "temp_hysteresis": 8,
    "heavy_cpu_threshold": 15,           # % of total CPU, Smart mode baseline
    "close_to_tray": True,
    "start_minimised": False,
    "notifications": True,
    "update_interval_ms": 1000,
    "background_interval_ms": 5000,
    "history_retention_days": 7,
    "power_changes_consent": None,       # None = ask, True = allowed, False = never
    "auto_detect_games": True,
    "lhm_http_port": 8085,
    "protected_apps": DEFAULT_PROTECTED_APPS,
    "first_run": True,
}


class Settings:
    """Thread-safe dict-like settings with atomic save."""

    def __init__(self, path: Path | None = None):
        self.path = path or (data_dir() / "settings.json")
        self._lock = threading.RLock()
        self._data = copy.deepcopy(DEFAULTS)
        self.load()

    def load(self) -> None:
        with self._lock:
            if not self.path.exists():
                return
            try:
                stored = json.loads(self.path.read_text(encoding="utf-8"))
                if not isinstance(stored, dict):
                    stored = {}
                if stored:
                    for key, value in stored.items():
                        if key in DEFAULTS:
                            self._data[key] = value
            except (OSError, ValueError) as exc:
                log.warning("Could not read settings, using defaults: %s", exc)
                stored = {"settings_version": SETTINGS_VERSION}
            if stored.get("settings_version", 1) < SETTINGS_VERSION:
                # Older builds had automatic optimisation on; the safety update starts safe.
                self._data["safe_test_mode"] = True
                self._data["optimiser_enabled"] = False
                self._data["auto_cooling"] = False
                self._data["settings_version"] = SETTINGS_VERSION
            if self._data.get("mode") not in MODES:
                self._data["mode"] = "smart"

    def save(self) -> None:
        with self._lock:
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps(self._data, indent=2), encoding="utf-8")
            tmp.replace(self.path)

    def get(self, key: str, default: Any = None) -> Any:
        with self._lock:
            return copy.deepcopy(self._data.get(key, default))

    def set(self, key: str, value: Any, save: bool = True) -> None:
        with self._lock:
            self._data[key] = value
            if save:
                self.save()

    def reset(self, keep_protected: bool = False) -> None:
        with self._lock:
            protected = self._data.get("protected_apps")
            approved = self._data.get("approved_apps")
            ack = self._data.get("safety_acknowledged")
            passed = self._data.get("manual_test_passed")
            self._data = copy.deepcopy(DEFAULTS)
            self._data["first_run"] = False
            if keep_protected:
                self._data["protected_apps"] = protected
                self._data["approved_apps"] = approved
                self._data["safety_acknowledged"] = ack
                self._data["manual_test_passed"] = passed
            self.save()

    # Protected applications -------------------------------------------------
    def protected_exes(self) -> set[str]:
        with self._lock:
            return {p["exe"].lower() for p in self._data.get("protected_apps", [])}

    def add_protected(self, exe: str, label: str | None = None) -> bool:
        exe = exe.strip().lower()
        if not exe:
            return False
        if not exe.endswith(".exe") and "." not in exe:
            exe += ".exe"
        with self._lock:
            apps = self._data.setdefault("protected_apps", [])
            if any(a["exe"].lower() == exe for a in apps):
                return False
            apps.append({"exe": exe, "label": label or exe})
            self.save()
            return True

    # Allowlist for automatic optimisation ------------------------------------
    def approved_exes(self) -> set[str]:
        with self._lock:
            return {e.lower() for e in self._data.get("approved_apps", [])}

    def approve_app(self, exe: str) -> bool:
        exe = exe.strip().lower()
        with self._lock:
            apps = self._data.setdefault("approved_apps", [])
            if not exe or exe in apps:
                return False
            apps.append(exe)
            self.save()
            return True

    def unapprove_app(self, exe: str) -> None:
        with self._lock:
            self._data["approved_apps"] = [a for a in self._data.get("approved_apps", [])
                                           if a.lower() != exe.lower()]
            self.save()

    def remove_protected(self, exe: str) -> None:
        exe = exe.lower()
        with self._lock:
            self._data["protected_apps"] = [
                a for a in self._data.get("protected_apps", []) if a["exe"].lower() != exe
            ]
            self.save()
