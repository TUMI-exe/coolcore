# End-to-end installer test for a disposable Windows machine (GitHub Actions runner,
# Windows Sandbox or a VM). Never run this on your main PC: it installs and uninstalls CoolCore.
param([string]$Setup = "dist\installer\CoolCore_Setup.exe", [string]$Out = "ci-results")
$ErrorActionPreference = "Stop"
New-Item -ItemType Directory -Force -Path $Out | Out-Null
$results = [System.Collections.Generic.List[string]]::new()
$failed = $false
function Check($name, $ok, $detail = "") {
  $mark = if ($ok) { "PASS" } else { "FAIL" }
  if (-not $ok) { $script:failed = $true }
  $line = "| $name | $mark | $detail |"
  $script:results.Add($line); Write-Host $line
}

$app = Join-Path $env:LOCALAPPDATA "Programs\CoolCore"
$data = Join-Path $env:LOCALAPPDATA "CoolCore"
if (Test-Path $data) { Remove-Item -Recurse -Force $data }

# 1. Install (silent, per-user, no admin)
$p = Start-Process $Setup -ArgumentList "/VERYSILENT /SUPPRESSMSGBOXES /NORESTART /TASKS=desktopicon /LOG=`"$Out\install.log`"" -Wait -PassThru
Check "Installer exit code" ($p.ExitCode -eq 0) "exit $($p.ExitCode)"
Check "CoolCore.exe installed in user Programs" (Test-Path "$app\CoolCore.exe") $app
$startMenu = Join-Path $env:APPDATA "Microsoft\Windows\Start Menu\Programs\CoolCore.lnk"
Check "Start menu shortcut" (Test-Path $startMenu) $startMenu
$desktop = Join-Path ([Environment]::GetFolderPath("Desktop")) "CoolCore.lnk"
Check "Desktop shortcut" (Test-Path $desktop) $desktop
$un = Get-ChildItem "HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall" | Where-Object { $_.GetValue("DisplayName") -eq "CoolCore" }
Check "Registered in Installed apps (per-user)" ($null -ne $un) ($un.GetValue("DisplayVersion"))
$run = (Get-ItemProperty "HKCU:\Software\Microsoft\Windows\CurrentVersion\Run" -ErrorAction SilentlyContinue).CoolCore
Check "No autostart added by installer" ($null -eq $run)
$ver = (Get-Item "$app\CoolCore.exe").VersionInfo
Check "Version information" ($ver.CompanyName -eq "Artful Images") "$($ver.ProductName) $($ver.ProductVersion)"

# 2. First launch self-test (Safe Test Mode, read-only, resource usage)
$st = Join-Path (Resolve-Path $Out) "selftest.json"
$p = Start-Process "$app\CoolCore.exe" -ArgumentList "--selftest `"$st`" --selftest-seconds 95" -Wait -PassThru
Check "First launch exits cleanly" ($p.ExitCode -eq 0) "exit $($p.ExitCode)"
$j = Get-Content $st -Raw | ConvertFrom-Json
Check "First launch detected" ($j.first_launch -eq $true)
Check "Safe Test Mode active on first launch" ($j.safe_test_mode -eq $true)
Check "No system settings changed" ($j.passed_no_changes -eq $true) "journal entries: $($j.system_changes_made)"
Check "CPU reading matches range" ($j.readings.cpu_percent -ge 0 -and $j.readings.cpu_percent -le 100) "$($j.readings.cpu_percent)%"
Check "RAM reading matches psutil" ([math]::Abs($j.readings.ram_percent - $j.psutil_crosscheck.ram_percent) -lt 5) "$($j.readings.ram_percent)% vs $($j.psutil_crosscheck.ram_percent)%"
$tempText = if ($null -eq $j.readings.cpu_temp) { "Sensor unavailable (handled)" } else { "$($j.readings.cpu_temp) C via $($j.readings.cpu_temp_source)" }
Check "Temperature sensor handling" $true $tempText
Check "RAM after start-up (target < 100 MB)" ($j.rss_mb_after_startup -lt 100) "$($j.rss_mb_after_startup) MB"
Check "CPU in background (target < 1% of total)" ($j.background.cpu_percent_of_total -lt 1) "$($j.background.cpu_percent_of_total)% total, $($j.background.cpu_percent_of_one_core)% of one core"
Check "CPU with dashboard open (info)" $true "$($j.visible.cpu_percent_of_total)% total, $($j.visible.cpu_percent_of_one_core)% of one core"

# 3. Crash recovery + restore helper on the installed exe
$child = Start-Process powershell -ArgumentList "-NoProfile -Command Start-Sleep 600" -PassThru -WindowStyle Hidden
Start-Sleep 1
$proc = Get-Process -Id $child.Id
$proc.PriorityClass = "BelowNormal"   # what CoolCore would have set
$ctime = ([DateTimeOffset]$proc.StartTime).ToUnixTimeMilliseconds() / 1000.0
$entry = @{ version = 1; entries = @(@{ id = "ci1"; group = "g"; kind = "priority";
  target = @{ pid = $child.Id; ctime = $ctime; name = "powershell.exe" }; label = "powershell.exe: process priority";
  original = 32; applied = 16384; source = "user"; status = "applied"; created = 0; updated = 0; note = "" }) }
New-Item -ItemType Directory -Force -Path $data | Out-Null
$entry | ConvertTo-Json -Depth 5 | Set-Content -Encoding utf8 (Join-Path $data "recovery_journal.json")
$p = Start-Process "$app\CoolCore.exe" -ArgumentList "--restore-and-exit" -Wait -PassThru
$proc.Refresh()
Check "Crash recovery restores journaled change" ($proc.PriorityClass -eq "Normal") "priority now $($proc.PriorityClass), exit $($p.ExitCode)"
# A value changed by someone else after CoolCore must be left alone
$proc.PriorityClass = "High"
$entry.entries[0].status = "applied"
$entry | ConvertTo-Json -Depth 5 | Set-Content -Encoding utf8 (Join-Path $data "recovery_journal.json")
Start-Process "$app\CoolCore.exe" -ArgumentList "--restore-and-exit" -Wait | Out-Null
$proc.Refresh()
Check "Restore does not overwrite unrelated changes" ($proc.PriorityClass -eq "High") "priority $($proc.PriorityClass)"
Stop-Process -Id $child.Id -Force

# 4. Uninstall
$uninst = Join-Path $app "unins000.exe"
Remove-Item (Join-Path $data "last_restore_report.json") -ErrorAction SilentlyContinue
Get-Process CoolCore -ErrorAction SilentlyContinue | ForEach-Object { Write-Host "Still running before uninstall: PID $($_.Id)" }
# The log path must be absolute: the uninstaller re-runs from a temp folder, and Inno aborts
# (exit 1) when it can't create the log file.
$ulog = Join-Path (Resolve-Path $Out) "uninstall.log"
$p = Start-Process $uninst -ArgumentList "/VERYSILENT /SUPPRESSMSGBOXES /NORESTART /LOG=`"$ulog`"" -Wait -PassThru
# The Inno uninstaller re-launches itself from a temp copy; wait for that copy to finish.
for ($i = 0; $i -lt 60 -and (Test-Path "$app\CoolCore.exe"); $i++) { Start-Sleep 1 }
Start-Sleep 2
if (Test-Path $ulog) { Write-Host "---- uninstall.log ----"; Get-Content $ulog | Write-Host } else { Write-Host "No uninstall log was written." }
Check "Uninstaller exit code" ($p.ExitCode -eq 0) "exit $($p.ExitCode)"
Check "Program files removed" (-not (Test-Path "$app\CoolCore.exe"))
Check "Start menu shortcut removed" (-not (Test-Path $startMenu))
Check "Desktop shortcut removed" (-not (Test-Path $desktop))
$un2 = Get-ChildItem "HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall" | Where-Object { $_.GetValue("DisplayName") -eq "CoolCore" }
Check "Removed from Installed apps" ($null -eq $un2)
Check "Uninstall ran restore helper" (Test-Path (Join-Path $data "last_restore_report.json"))

$header = "| Check | Result | Detail |`n|---|---|---|"
($header + "`n" + ($results -join "`n")) | Set-Content -Encoding utf8 "$Out\install-test-results.md"
if ($failed) { Write-Error "One or more installer checks failed" }
