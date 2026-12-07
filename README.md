# CoolCore – Intelligent PC Performance & Cooling Manager

**Developed by Artful Images** · Windows 10 / 11 · Python + PySide6 + psutil · 100% offline

CoolCore keeps Windows PCs cool and responsive, especially older computers and thin laptops that
get hot when several apps run at once. It uses only real system readings and real, reversible
Windows controls, and it is designed to stay light (measured in development with the dashboard
open and refreshing every second: about 1.6% of one CPU core and ~110 MB RAM; in the tray it
samples five times less often and skips all drawing).

![Dashboard](docs/screenshots/01-dashboard.png)

---

## Features

| Area | What it does | How (real Windows mechanisms) |
|---|---|---|
| **Dashboard** | CPU, CPU temp, RAM, GPU, battery, apps in efficiency mode (gradient gauges), GPU temp, disk, power mode, process count, uptime, live temperature and CPU graphs | psutil, Windows performance counters, NVML, LibreHardwareMonitor |
| **Optimise My PC** | Scans, puts background CPU hogs into efficiency mode, shows CPU/RAM before and after (measured), lists the actions, tracks CPU temperature for 3 minutes, suggests memory-heavy background apps you *may* close (only with confirmation) | EcoQoS + priority class |
| **Smart Optimiser** | Continuous rule-based engine: smoothed CPU per process, a sustained-use requirement, restores apps instantly when you switch to them, explains every action in the activity log | `SetProcessInformation(ProcessPowerThrottling)`, `SetPriorityClass` |
| **Modes** | Smart, Cooling, Performance, Battery Saver; switch any time (app, tray menu) | Power mode overlay, maximum processor state, turbo boost mode (with your consent; originals backed up and restored) |
| **Overheating protection** | Detects *sustained* heat with hysteresis (brief spikes are ignored), warns, notifies, recommends or auto-applies Cooling Mode, names the biggest CPU users, switches back when temperatures stabilise. Thresholds are configurable | Rule-based state machine |
| **Process Manager** | Name, CPU, RAM, PID, efficiency status, priority, status; sort and search; enable efficiency, restore, protect, close (after confirmation) | psutil + Win32 |
| **Protected Apps** | Your never-restrict list (FL Studio, Photoshop, Premiere Pro, OBS, DAWs and more preloaded), automatic game protection (Steam, Epic, GOG, Xbox, Riot, EA, Ubisoft, Battle.net folders) | |
| **Startup Manager** | Lists Run keys and Startup folders, enable/disable with confirmation. Security software, drivers and Windows components are locked | `StartupApproved` registry flags (same as Task Manager; reversible) |
| **Background** | Tray icon (turns coral when hot), notifications, keeps monitoring when closed, optional start with Windows, full exit from the tray | `QSystemTrayIcon`, HKCU Run key |
| **History** | 1 h / 24 h / 7 d graphs and averages / peaks, stored locally | SQLite, 10 s samples, auto-pruned |
| **Settings** | Thresholds, auto cooling, notifications, power-change consent, refresh rates, history retention, restart as administrator, **Restore Defaults** | |

### Safety guarantees (built into the code)

* Never modifies CPU voltage, never overclocks, never touches BIOS or hardware thermal protection.
* Never disables antivirus/security software, never cleans the registry, never "frees" RAM for show.
* Never terminates anything automatically. Closing an app always needs your confirmation, and
  essential Windows processes and security software are locked (`coolcore/safety.py`).
* Efficiency mode and priority changes are per-process and temporary. CoolCore reverses them when
  you switch to the app, change modes, disable the optimiser, click Restore, or exit.
* Power plan changes need your consent. Originals are saved to `power_backup.json` *before* any
  change and restored on Smart mode, Restore Defaults and exit; if CoolCore ever crashes they are
  restored on the next start.
* Runs as a normal user. Administrator rights are only requested when you press
  **Restart as administrator** (needed for all-users startup entries and elevated processes).

---

## Temperature readings (important)

Windows has no standard API that gives normal apps the CPU temperature, and CoolCore never shows
estimated or simulated values. It uses the best real source available:

1. **LibreHardwareMonitor** (free, open source) – most accurate, works on most Intel/AMD CPUs and
   GPUs. Install it from <https://github.com/LibreHardwareMonitor/LibreHardwareMonitor/releases>,
   run it **as administrator**, and enable *Options → Run On Windows Startup* and
   *Start Minimized*. CoolCore reads it automatically via WMI (`root\LibreHardwareMonitor`), or via
   its web server if you enable *Options → Remote Web Server* (port 8085, configurable).
2. **NVIDIA driver (NVML)** – NVIDIA GPU temperature and load, no extra software needed.
3. **Windows performance counters** – GPU load for any vendor (same source as Task Manager), and
   the ACPI thermal zone, shown as *"ACPI thermal zone (approximate)"* because it reports a
   firmware sensor that is not always the CPU core.
4. Otherwise the UI shows **"Sensor unavailable"**. Overheating protection then stays idle and
   says so; everything else keeps working.

---

## Install and run from source

Requirements: Windows 10 (1709+) or Windows 11, Python 3.10–3.13 (64-bit) from python.org.

```bat
cd CoolCore
py -3 -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
python -m coolcore
```

Or just double-click **`run_from_source.bat`** (it creates the environment on first run).

Command-line options: `--minimised` (start in the tray), `--debug` (verbose log file).

## Build the Windows executable (.exe)

Double-click **`build_exe.bat`**, or run:

```bat
.venv\Scripts\activate
pip install -r requirements-dev.txt
python -m pytest -q tests
pyinstaller coolcore.spec --noconfirm --clean
```

The app is created in **`dist\CoolCore\CoolCore.exe`** (one-folder build: starts faster and
triggers fewer antivirus false positives than one-file builds). Copy the whole `dist\CoolCore`
folder anywhere, e.g. `C:\Program Files\CoolCore` or `%LOCALAPPDATA%\Programs\CoolCore`, and pin
`CoolCore.exe` to Start. To distribute it as an installer, point Inno Setup or NSIS at that folder.

Note: an unsigned new `.exe` may show a SmartScreen "Windows protected your PC" prompt the first
time (*More info → Run anyway*). Signing the exe with a code-signing certificate removes this.

To regenerate the icon after changing the logo: `python tools\make_icon.py`.

---

## Where data is stored

`%LOCALAPPDATA%\CoolCore\` (nothing leaves the PC):

* `settings.json` – settings and protected apps
* `coolcore.db` – performance history (pruned to your retention period) and activity log (last 5,000 entries)
* `power_backup.json` – only exists while CoolCore has changed power settings
* `coolcore.log` – small rotating diagnostic log

**Uninstall:** exit CoolCore from the tray (this restores everything), turn off *Start CoolCore with
Windows* in Settings (or delete the `CoolCore` value under
`HKCU\Software\Microsoft\Windows\CurrentVersion\Run`), then delete the program folder and
`%LOCALAPPDATA%\CoolCore`.

---

## Lightweight by design

* One low-priority monitoring thread; the UI thread never blocks on system calls.
* 1 s refresh while visible, 5 s in the tray (both configurable). Process scans only run when the
  Process Manager / Temperature page is open, the optimiser is on (every 5–10 s), or during
  one-click optimisation.
* Pages only repaint while visible; animations are short and stop when hidden.
* Bounded buffers everywhere; history is down-sampled and pruned; no AI models, only simple rules.

## Modes in detail

| Mode | Process rules | Power settings (with consent) |
|---|---|---|
| **Smart** | Background apps above 15% of total CPU (configurable) for 15–30 s → efficiency mode; released after 2 calm minutes. When the CPU runs hot the limit drops by 40% | Your own settings. While hot (and allowed): max processor state 90% / 85% |
| **Cooling** | Background apps above 8% → efficiency mode + Low priority | Best power efficiency, max processor state 80% plugged in / 70% on battery, turbo boost off |
| **Performance** | Only background apps above 25%; protected apps in use get Above-normal priority | Best performance, max processor state 100% |
| **Battery Saver** | Background apps above 5% → efficiency mode + Low priority | Best power efficiency, 70% max processor state and turbo off **on battery only** |

The foreground app, other processes of the same app (e.g. browser tabs), protected apps, games,
essential processes and security software are never restricted in any mode.

---

## Testing status

**Tested (Linux, in the development environment):**
* 15 automated tests (`tests/`): thermal hysteresis, optimiser rules (sustained use, protected /
  essential / security / foreground exclusions, instant restore on focus, mode changes, restore
  all, one-click flow), storage & settings, StartupApproved flag format, and an integration test
  that detects a real busy process, lowers its priority and restores it.
* The full UI was launched and every page rendered with live data (screenshots in
  `docs/screenshots/`), including a real one-click optimisation.
* The PyInstaller spec was verified by building and launching the frozen app.

**Not yet tested on real Windows hardware** (the code follows the documented APIs, but please
check these on your PC first):
* EcoQoS (`SetProcessInformation`), priority classes, power overlay / processor settings writes
  and their restoration, `GetProcessInformation` efficiency status.
* LibreHardwareMonitor WMI/web readings, NVML, PDH GPU and thermal-zone counters.
* Startup Manager registry reads/writes, CoolCore autostart, tray toast notifications,
  UAC relaunch, and the Windows `.exe` build itself.

**Known limitations**
* CPU temperature needs LibreHardwareMonitor on most PCs (see above).
* Windows only allows the power mode slider (overlay) while the **Balanced** plan is active; on
  other plans CoolCore logs this and still applies processor settings.
* Some laptops hide or lock processor power settings (OEM firmware); CoolCore reports this in the
  activity log instead of failing silently.
* Elevated processes (games with anti-cheat, some launchers) can only be optimised when CoolCore
  runs as administrator; CoolCore skips them otherwise.
* Efficiency mode affects CPU scheduling and clocks. It does not reduce GPU heat.

---

## Project structure

```
coolcore/
  app.py            entry point, tray, notifications, single instance, wiring
  monitor.py        background sampling thread (adaptive intervals)
  sensors.py        temperatures & GPU (LibreHardwareMonitor, NVML, PDH, lm-sensors)
  processes.py      process scanning and safe actions
  optimizer.py      rule engine, modes, overheating protection, one-click optimisation
  thermal.py        sustained-temperature state machine with hysteresis
  power.py          reversible power-plan changes with backup/restore
  winapi.py         ctypes wrappers for the Windows APIs
  startup.py        startup apps (StartupApproved) and CoolCore autostart
  safety.py         essential / security / driver / game rules
  storage.py        SQLite history + activity log
  config.py         settings & protected apps
  ui/               theme, icons, custom widgets, main window, 8 pages
  assets/           Inter fonts (SIL OFL 1.1) and app icon
tests/              pytest suite
coolcore.spec       PyInstaller build spec
build_exe.bat       one-step Windows build
```

## Design

Dark charcoal (#101010 / #171717), white oversized headings, grey secondary text and five gradients
(cyan→blue CPU, coral→orange temperature, pink→purple RAM, turquoise→green GPU, yellow→lime battery,
efficiency and the main action). Typography is **Inter Display / Inter** (bundled, SIL Open Font
License, see `coolcore/assets/fonts/Inter-LICENSE-OFL.txt`) as the licensed substitute for SF Pro,
which Apple does not license for Windows applications.
