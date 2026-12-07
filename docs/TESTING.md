# Testing CoolCore safely

Test CoolCore in this order, and only move to the next level when the previous one passes.
Never test new builds on your main computer first.

## 1. Automated tests (mocked system operations)

```bat
pip install -r requirements-dev.txt
python -m pytest -v tests
```

* `tests/mocks.py` replaces every system call (priority, EcoQoS, power settings, startup
  registry) with an in-memory fake, so these tests cannot change anything on the PC.
* They cover: Safe Test Mode is read-only, automatic optimisation is off by default and gated,
  allowlist-only automation, protected / audio / driver / security processes are never touched,
  the foreground app is never restricted, approval → apply → verify → journal → restore,
  failed and unverifiable writes are rolled back, a setting changed after review is not applied,
  restore never overwrites values changed by the user or Windows, crash recovery from the
  journal, STOP & RESTORE reporting (restored / left unchanged / failed), missing temperature
  sensors disable temperature-based actions, and settings migration to safe defaults.
* `tests/test_real_os.py` changes the priority of a throw-away child process it starts itself and
  restores it (safe on any machine).
* `tests/test_windows_system.py` does real round-trips of power settings, EcoQoS and the startup
  switch. It only runs when `COOLCORE_ALLOW_SYSTEM_TESTS=1` is set, which is meant for a
  disposable machine (CI runner, Windows Sandbox or VM).

## 2. Disposable Windows machine (automatic)

Every push to `main` runs `.github/workflows/windows-build.yml` on a fresh GitHub-hosted
Windows Server VM that is deleted afterwards. It:

1. runs all tests, including the real Windows API round-trips;
2. builds `CoolCore.exe` (PyInstaller) and `CoolCore_Setup.exe` (Inno Setup);
3. writes the SHA-256 checksum and the signing status;
4. runs `tools/ci_install_test.ps1`: silent per-user install, shortcuts, Installed-apps entry,
   no autostart, version info, first launch in Safe Test Mode with no changes, reading accuracy
   cross-checked against psutil, missing-sensor handling, measured RAM / CPU, crash recovery from
   the journal using the installed exe, "don't overwrite unrelated changes", uninstall (files,
   shortcuts, registry entry removed, restore helper ran).

Download the installer and the results from the run's **Artifacts**
(`CoolCore-Setup-and-test-results`). The results table is also shown on the run's summary page.

Limits of this stage: the runner is a virtual machine without real temperature sensors, battery
or a physical GPU, so those readings show the "Sensor unavailable" path. Laptop-specific power
behaviour must be checked on real hardware (stage 4).

## 3. Windows Sandbox (on your PC, isolated)

Windows Sandbox is a throw-away copy of Windows. Nothing you do inside it affects your PC.
It needs Windows 10/11 **Pro, Enterprise or Education**.

1. Turn it on once: Start → "Turn Windows features on or off" → tick **Windows Sandbox** → restart.
2. Create the folder `C:\CoolCoreTest` and put `CoolCore_Setup.exe` and
   `CoolCore_Setup.exe.sha256` in it.
3. Check the checksum in PowerShell:
   `Get-FileHash C:\CoolCoreTest\CoolCore_Setup.exe -Algorithm SHA256`
   and compare it with the `.sha256` file.
4. Double-click `tools\CoolCore-Sandbox.wsb`. The sandbox opens with the folder on its desktop
   (read-only, networking off).
5. Inside the sandbox, run the checklist below.
6. Close the sandbox. Everything inside it is deleted.

**Windows Home:** use a virtual machine instead (Hyper-V is not available on Home; use the free
VirtualBox or VMware Workstation Player with a Windows evaluation image from Microsoft). Take a
snapshot before installing so you can roll back.

### Manual checklist (Sandbox or VM)

| # | Test | Expected |
|---|---|---|
| 1 | Run the installer | Wizard shows safety info, licence, shortcut option; no admin prompt |
| 2 | First launch | Safe Test Mode banner: "CoolCore is monitoring your computer safely. No system settings have been changed." |
| 3 | Dashboard | CPU, RAM, disk, processes, uptime update every second; temperature / GPU / battery show values or "Sensor unavailable" |
| 4 | Compare with Task Manager | CPU and RAM within a few % of Task Manager |
| 5 | Safe Test Mode page | Recommendations show "Not applied"; "Preview" opens a preview only |
| 6 | Choose Cooling mode while in Safe Test Mode | Preview of power changes, nothing applied |
| 7 | Leave Safe Test Mode | Safety information must be ticked first |
| 8 | Process Manager → select a harmless app (e.g. Notepad) → Efficiency mode… | Review dialog lists original → new values and disadvantages |
| 9 | Approve | Result report; Recovery page lists the change; Task Manager shows the new priority / efficiency |
| 10 | Restore normal | Restoration report; values back to original; Safe Test Mode page shows "Manual test completed" |
| 11 | Try audiodg.exe / MsMpEng.exe / csrss.exe | Locked, buttons disabled |
| 12 | Switch to Cooling mode and approve | Power changes listed and applied; `powercfg /q` shows them |
| 13 | STOP & RESTORE | Report lists everything restored, anything left unchanged or failed |
| 14 | Crash test: apply a change, then end CoolCore in Task Manager, start it again | "Unfinished changes found" dialog; Restore now restores them |
| 15 | Permission error: optimise an app running as administrator | Skipped with a clear explanation, nothing changed |
| 16 | Close the window | Keeps running in the tray, monitoring slows to every 5 s |
| 17 | Tray → Exit | Temporary changes restored, app exits |
| 18 | Uninstall from Settings → Apps | CoolCore restores changes, asks about deleting its data, removes shortcuts |

## 4. Your own computer

Only after stages 1–3 pass:

1. Install, stay in Safe Test Mode for a day or two and compare readings with Task Manager.
2. Try one manual optimisation on a non-critical background app, then restore it.
3. Only then consider automatic optimisation, and only for apps you approve.
4. If anything feels wrong, press **STOP & RESTORE**.

## Resource usage

Measured, never estimated. `CoolCore.exe --selftest report.json --selftest-seconds 95`
measures CoolCore's own CPU and memory after start-up, with the window open and in the
background, and writes them to the report. See the README for the latest measured values and
where they came from.
