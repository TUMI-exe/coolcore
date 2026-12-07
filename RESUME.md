# Where to resume CoolCore development

Last updated: 7 December 2026 (version 1.1.0).

## State right now

* **Phase 1 (read-only monitoring + Safe Test Mode) is built.** On first launch CoolCore runs in
  Safe Test Mode. It only reads the system, and the optimiser refuses to apply anything while that
  mode is on.
* **Windows CI** (`.github/workflows/windows-build.yml`, runs on every push to `main`):
  1. `pytest`: all 39 tests pass on `windows-latest`. These include real EcoQoS, priority, power
     settings and StartupApproved round-trips, run on the disposable runner.
  2. PyInstaller builds `dist\CoolCore\CoolCore.exe`.
  3. Inno Setup builds `dist\installer\CoolCore_Setup.exe` plus a SHA-256 file. The build is
     **not code-signed**.
  4. `tools/ci_install_test.ps1` installs CoolCore, runs a 95-second first-launch self-test, tests
     crash recovery, then uninstalls. The results table appears in the run's summary page.
  5. The artifact **CoolCore-Windows** contains the Setup.exe, its checksum, test output and the
     install-test results.
* To download the installer, open the repository's **Actions** tab, then the latest green
  "Windows build and test" run, then **Artifacts → CoolCore-Windows**.

## Open items, in order

1. **Uninstall check in CI.** Earlier runs: the silent uninstaller exited 1 and wrote no log. Likely cause: a relative `/LOG=` path, which fails because the uninstaller re-runs from a temp folder. The script now passes an absolute path and prints `uninstall.log`. If it still fails, read that log in the job output.
2. **RAM target.** The measured RSS after start-up on the Windows runner was **107.2 MB**, which is
   over the 100 MB target. Background CPU was 0.01% of total, which meets the target. Options:
   * exclude unused Qt plugins/modules in `coolcore.spec`;
   * defer importing pages, which is already lazy;
   * or accept the result and document it.
   Do not change the measurement.
3. **Manual test in Windows Sandbox** using `tools/CoolCore-Sandbox.wsb` and the checklist in
   `docs/TESTING.md`. Only after that passes should Phase 2 (user-approved, reversible
   optimisation) be switched on by the user in the app.
4. **README.md** still describes v1.0 in places: the Testing status section and the
   install-from-folder instructions. Update it from this file and `docs/TESTING.md`.
5. Optional: code signing. Until then SmartScreen will warn on first run. This is disclosed in
   `installer/SAFETY.txt`.

## Note for test authors

GitHub's Windows runners start processes at **Below normal** priority. Tests that measure a
"restore to Normal" must set the child to Normal first (see `tests/test_real_os.py`).
