"""Filesystem locations used by CoolCore (all local, no cloud)."""
from __future__ import annotations

import os
import sys
from pathlib import Path

IS_WINDOWS = sys.platform == "win32"


def data_dir() -> Path:
    """Per-user writable folder for settings, history and the activity log."""
    if IS_WINDOWS:
        base = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~\\AppData\\Local")
        path = Path(base) / "CoolCore"
    else:
        base = os.environ.get("XDG_DATA_HOME") or os.path.expanduser("~/.local/share")
        path = Path(base) / "coolcore"
    override = os.environ.get("COOLCORE_DATA_DIR")
    if override:
        path = Path(override)
    path.mkdir(parents=True, exist_ok=True)
    return path


def resource_path(*parts: str) -> Path:
    """Locate bundled assets both from source and from a PyInstaller build."""
    base = getattr(sys, "_MEIPASS", None)
    if base:
        return Path(base, "coolcore", "assets", *parts)
    return Path(__file__).resolve().parent.joinpath("assets", *parts)


def is_frozen() -> bool:
    return bool(getattr(sys, "frozen", False))


def launch_command(extra_args: str = "") -> str:
    """Command line Windows should use to start CoolCore (for autostart)."""
    if is_frozen():
        cmd = f'"{sys.executable}"'
    else:
        exe = Path(sys.executable)
        pyw = exe.with_name("pythonw.exe")
        interpreter = pyw if pyw.exists() else exe
        cmd = f'"{interpreter}" -m coolcore'
    return f"{cmd} {extra_args}".strip()
