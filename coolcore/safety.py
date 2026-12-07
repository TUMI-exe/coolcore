"""Safety rules: which processes and startup entries CoolCore must never touch."""
from __future__ import annotations

import os

# Core Windows processes. CoolCore never throttles, deprioritises or closes these.
ESSENTIAL_PROCESSES = {
    "system", "system idle process", "idle", "registry", "memory compression",
    "secure system", "smss.exe", "csrss.exe", "wininit.exe", "winlogon.exe",
    "services.exe", "lsass.exe", "lsaiso.exe", "svchost.exe", "dwm.exe",
    "explorer.exe", "fontdrvhost.exe", "sihost.exe", "ctfmon.exe", "taskhostw.exe",
    "runtimebroker.exe", "audiodg.exe", "spoolsv.exe", "conhost.exe", "dllhost.exe",
    "wudfhost.exe", "searchindexer.exe", "searchhost.exe", "startmenuexperiencehost.exe",
    "shellexperiencehost.exe", "textinputhost.exe", "applicationframehost.exe",
    "systemsettings.exe", "lockapp.exe", "logonui.exe", "userinit.exe", "wlanext.exe",
    "dashost.exe", "taskmgr.exe", "mmc.exe", "trustedinstaller.exe", "tiworker.exe",
    "wmiprvse.exe", "msiexec.exe", "consent.exe", "smartscreen.exe", "sgrmbroker.exe",
    "unsecapp.exe", "igfxem.exe", "nvdisplay.container.exe", "atiesrxx.exe", "atieclxx.exe",
    "rtkauduservice64.exe", "dptf_helper.exe", "esif_uf.exe", "ipf_uf.exe",
    # Linux / dev equivalents so the app behaves sensibly when run from source
    "systemd", "init", "kthreadd", "xorg", "gnome-shell", "plasmashell", "pulseaudio",
    "pipewire", "dbus-daemon",
}

# Security and antivirus software (matched as substrings of the exe name).
SECURITY_KEYWORDS = (
    "msmpeng", "mpdefendercoreservice", "nissrv", "securityhealth", "msseces", "mpcmdrun",
    "smartscreen", "avast", "avg", "avp", "kaspersky", "norton", "nortonsecurity", "mcafee",
    "mfe", "bdagent", "bdservicehost", "bitdefender", "vsserv", "ekrn", "egui", "eset",
    "mbam", "malwarebytes", "sophos", "savservice", "tmbmsrv", "trendmicro", "pccntmon",
    "webroot", "wrsa", "avira", "avguard", "psanhost", "panda", "fsecure", "fshoster",
    "cmdagent", "comodo", "sentinel", "crowdstrike", "csfalcon", "cylance", "carbonblack",
    "zonealarm", "emsisoft", "a2service", "hitmanpro", "gdata", "avkproxy",
)

# Startup entries that look like hardware drivers / utilities required by hardware.
DRIVER_KEYWORDS = (
    "realtek", "rtkaud", "rthdvcpl", "nvidia", "nvcontainer", "nvbackend", "amd", "radeon",
    "igfx", "intel", "synaptics", "syntp", "elan", "etdctrl", "alps", "dolby", "waves",
    "maxxaudio", "conexant", "smartaudio", "bluetooth", "btstack", "logi", "razer",
    "corsair", "icue", "asus", "armoury", "msi", "lenovo", "vantage", "dell", "hp ",
    "hpaudio", "hotkey", "touchpad", "thunderbolt", "wacom",
)

# Audio stack, audio-interface and ASIO helpers: never touched (no audio interference).
AUDIO_KEYWORDS = (
    "audiodg", "asio", "audio", "rtkaud", "realtek", "focusrite", "scarlett", "motu", "rme",
    "totalmix", "fireface", "steinberg", "yamaha", "presonus", "universal control", "uaudio",
    "uaconsole", "apollo", "behringer", "audient", "native instruments", "komplete", "roland",
    "voicemeeter", "vbcable", "waves", "maxxaudio", "dolby", "nahimic", "sonic studio",
    "soundblaster", "creative", "nvcontainer", "nvdisplay",
)

# Background processes that belong to hardware drivers / vendor utilities.
DRIVER_PROCESS_KEYWORDS = (
    "igfx", "intelgraphics", "igcc", "nvcontainer", "nvdisplay", "nvidia", "amdrs", "radeon",
    "atiesrxx", "atieclxx", "amdfendr", "synaptics", "syntp", "etdctrl", "elan", "wacom",
    "dptf", "esif", "ipf_", "lms.exe", "jhi_service", "thunderbolt", "bluetooth", "btservice",
    "hotkey", "armourycrate", "asus", "lenovo", "dell", "hpaudio", "msi", "corsair", "icue",
    "razer", "logi", "steelseries",
)

# Folders whose executables are games, treated as protected when enabled.
GAME_PATH_HINTS = (
    os.sep + "steamapps" + os.sep + "common" + os.sep,
    os.sep + "epic games" + os.sep,
    os.sep + "gog galaxy" + os.sep + "games" + os.sep,
    os.sep + "gog games" + os.sep,
    os.sep + "xboxgames" + os.sep,
    os.sep + "riot games" + os.sep,
    os.sep + "ubisoft game launcher" + os.sep + "games" + os.sep,
    os.sep + "ea games" + os.sep,
    os.sep + "battle.net" + os.sep,
    os.sep + "windowsapps" + os.sep + "microsoft.minecraft",
)


def is_essential(name: str | None) -> bool:
    return bool(name) and name.lower() in ESSENTIAL_PROCESSES


def is_security(name: str | None) -> bool:
    if not name:
        return False
    low = name.lower()
    return any(k in low for k in SECURITY_KEYWORDS)


def is_audio(name: str | None) -> bool:
    if not name:
        return False
    low = name.lower()
    return any(k in low for k in AUDIO_KEYWORDS)


def is_driver_process(name: str | None) -> bool:
    if not name:
        return False
    low = name.lower()
    return any(k in low for k in DRIVER_PROCESS_KEYWORDS)


def locked_reason(name: str | None) -> str | None:
    """Why a process may never be changed or closed by CoolCore (None = not locked)."""
    if is_essential(name):
        return "Essential Windows process"
    if is_security(name):
        return "Security software"
    if is_audio(name):
        return "Audio / ASIO component"
    if is_driver_process(name):
        return "Hardware driver or utility"
    return None


def is_game_path(exe_path: str | None) -> bool:
    if not exe_path:
        return False
    low = exe_path.lower()
    return any(h in low for h in GAME_PATH_HINTS)


def classify_startup(name: str, command: str) -> str | None:
    """Return a reason string when a startup entry must not be disabled."""
    text = f"{name} {command}".lower()
    if any(k in text for k in SECURITY_KEYWORDS) or "windows defender" in text:
        return "Security software"
    if any(k in text for k in DRIVER_KEYWORDS):
        return "Hardware driver or utility"
    if "\\windows\\system32\\" in text or "\\windows\\syswow64\\" in text:
        return "Windows component"
    if "coolcore" in text:
        return None
    return None
