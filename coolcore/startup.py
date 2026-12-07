"""Startup applications manager.

Uses the same mechanism as Windows Task Manager's Startup tab: entries stay in
place and their enabled/disabled state is recorded in
``...\\Explorer\\StartupApproved``. That makes every change fully reversible
and visible in Task Manager / Settings > Apps > Startup.

Machine-wide (HKLM) entries need administrator rights to change.
"""
from __future__ import annotations

import logging
import os
import struct
import sys
import time
from dataclasses import dataclass

from . import safety
from .paths import launch_command

log = logging.getLogger(__name__)
IS_WINDOWS = sys.platform == "win32"

RUN = r"Software\Microsoft\Windows\CurrentVersion\Run"
RUN32 = r"Software\WOW6432Node\Microsoft\Windows\CurrentVersion\Run"
APPROVED = r"Software\Microsoft\Windows\CurrentVersion\Explorer\StartupApproved"
COOLCORE_VALUE = "CoolCore"


@dataclass
class StartupItem:
    name: str
    command: str
    location: str          # human readable
    scope: str             # "user" or "machine"
    approved_subkey: str   # Run / Run32 / StartupFolder
    enabled: bool
    locked_reason: str | None = None

    @property
    def needs_admin(self) -> bool:
        return self.scope == "machine"

    @property
    def ref(self) -> dict:
        return {"scope": self.scope, "subkey": self.approved_subkey, "name": self.name}


def parse_approved(data: bytes | None) -> bool:
    """StartupApproved value: missing -> enabled; first byte even -> enabled."""
    if not data:
        return True
    return data[0] % 2 == 0


def approved_bytes(enabled: bool) -> bytes:
    if enabled:
        return bytes([0x02] + [0] * 11)
    # 0x03 + FILETIME of when it was disabled (as Task Manager writes it)
    filetime = int((time.time() + 11644473600) * 10_000_000)
    return bytes([0x03, 0, 0, 0]) + struct.pack("<Q", filetime)


if IS_WINDOWS:
    import winreg

    def _values(root, path):
        out = {}
        try:
            with winreg.OpenKey(root, path, 0, winreg.KEY_READ) as key:
                i = 0
                while True:
                    try:
                        name, value, _ = winreg.EnumValue(key, i)
                    except OSError:
                        break
                    out[name] = value
                    i += 1
        except OSError:
            pass
        return out


def _startup_folders():
    user = os.path.join(os.environ.get("APPDATA", ""), r"Microsoft\Windows\Start Menu\Programs\Startup")
    common = os.path.join(os.environ.get("PROGRAMDATA", ""), r"Microsoft\Windows\Start Menu\Programs\StartUp")
    return [(user, "user"), (common, "machine")]


def list_items() -> list[StartupItem]:
    if not IS_WINDOWS:
        return []
    items: list[StartupItem] = []
    sources = [
        (winreg.HKEY_CURRENT_USER, RUN, "Run", "user", "Registry (current user)"),
        (winreg.HKEY_LOCAL_MACHINE, RUN, "Run", "machine", "Registry (all users)"),
        (winreg.HKEY_LOCAL_MACHINE, RUN32, "Run32", "machine", "Registry (all users, 32-bit)"),
    ]
    for root, path, sub, scope, label in sources:
        approved = _values(root, APPROVED + "\\" + sub)
        for name, cmd in _values(root, path).items():
            if not isinstance(cmd, str):
                continue
            items.append(StartupItem(
                name=name, command=cmd, location=label, scope=scope, approved_subkey=sub,
                enabled=parse_approved(approved.get(name)),
                locked_reason=safety.classify_startup(name, cmd)))
    for folder, scope in _startup_folders():
        root = winreg.HKEY_CURRENT_USER if scope == "user" else winreg.HKEY_LOCAL_MACHINE
        approved = _values(root, APPROVED + r"\StartupFolder")
        try:
            files = os.listdir(folder)
        except OSError:
            continue
        for f in files:
            if f.lower() == "desktop.ini":
                continue
            items.append(StartupItem(
                name=f, command=os.path.join(folder, f),
                location="Startup folder (current user)" if scope == "user" else "Startup folder (all users)",
                scope=scope, approved_subkey="StartupFolder",
                enabled=parse_approved(approved.get(f)),
                locked_reason=safety.classify_startup(f, f)))
    items.sort(key=lambda i: i.name.lower())
    return items


def read_approved(ref: dict) -> bytes | None:
    """Raw StartupApproved value for an entry (None when the value does not exist)."""
    if not IS_WINDOWS:
        return None
    root = winreg.HKEY_CURRENT_USER if ref["scope"] == "user" else winreg.HKEY_LOCAL_MACHINE
    try:
        with winreg.OpenKey(root, APPROVED + "\\" + ref["subkey"], 0, winreg.KEY_READ) as key:
            value, _ = winreg.QueryValueEx(key, ref["name"])
            return bytes(value) if value is not None else None
    except OSError:
        return None


def write_approved(ref: dict, data: bytes | None) -> tuple[bool, str]:
    """Write (or, for None, remove) a StartupApproved value."""
    if not IS_WINDOWS:
        return False, "Startup management is only available on Windows."
    root = winreg.HKEY_CURRENT_USER if ref["scope"] == "user" else winreg.HKEY_LOCAL_MACHINE
    try:
        with winreg.CreateKeyEx(root, APPROVED + "\\" + ref["subkey"], 0,
                                winreg.KEY_SET_VALUE) as key:
            if data is None:
                try:
                    winreg.DeleteValue(key, ref["name"])
                except FileNotFoundError:
                    pass
            else:
                winreg.SetValueEx(key, ref["name"], 0, winreg.REG_BINARY, bytes(data))
        return True, ""
    except PermissionError:
        return False, "This entry is set for all users; restart CoolCore as administrator to change it."
    except OSError as exc:
        return False, str(exc)


def set_enabled(item: StartupItem, enabled: bool) -> tuple[bool, str]:
    if not IS_WINDOWS:
        return False, "Startup management is only available on Windows."
    if item.locked_reason and not enabled:
        return False, f"{item.name} is protected ({item.locked_reason}) and cannot be disabled here."
    root = winreg.HKEY_CURRENT_USER if item.scope == "user" else winreg.HKEY_LOCAL_MACHINE
    try:
        with winreg.CreateKeyEx(root, APPROVED + "\\" + item.approved_subkey, 0,
                                winreg.KEY_SET_VALUE) as key:
            winreg.SetValueEx(key, item.name, 0, winreg.REG_BINARY, approved_bytes(enabled))
        item.enabled = enabled
        return True, f"{'Enabled' if enabled else 'Disabled'} {item.name} at Windows startup."
    except PermissionError:
        return False, (f"{item.name} is set for all users. Restart CoolCore as administrator "
                       "to change it.")
    except OSError as exc:
        return False, f"Could not change {item.name}: {exc}"


# ---------------------------------------------------------------------------
# CoolCore's own autostart
# ---------------------------------------------------------------------------
def coolcore_autostart_enabled() -> bool:
    if not IS_WINDOWS:
        return False
    return COOLCORE_VALUE in _values(winreg.HKEY_CURRENT_USER, RUN)


def set_coolcore_autostart(enabled: bool) -> tuple[bool, str]:
    if not IS_WINDOWS:
        return False, "Launching at Windows startup is only available on Windows."
    try:
        with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, RUN, 0, winreg.KEY_SET_VALUE) as key:
            if enabled:
                winreg.SetValueEx(key, COOLCORE_VALUE, 0, winreg.REG_SZ,
                                  launch_command("--minimised"))
            else:
                try:
                    winreg.DeleteValue(key, COOLCORE_VALUE)
                except FileNotFoundError:
                    pass
        return True, ("CoolCore will start with Windows (minimised to the tray)." if enabled
                      else "CoolCore will no longer start with Windows.")
    except OSError as exc:
        return False, f"Could not change CoolCore autostart: {exc}"
