# Installs a Deciplain installer silently on a clean Windows machine (CI), checks the Start-menu entry, runs the
# package smoke test with the installed Python, uninstalls, and checks that the application is gone and the user's
# data is kept. Used by build.yml (unsigned) and release.yml (signed). Exit code 0 only when every step passed.
#
#   pwsh packaging/windows/install_test.ps1 -Setup dist\Deciplain-...-setup.exe [-Report installed_smoke.json]
param(
  [Parameter(Mandatory = $true)][string]$Setup,
  [string]$Report = "installed_smoke.json"
)
$ErrorActionPreference = "Stop"
$inst = "$env:LOCALAPPDATA\Programs\Deciplain"

function Show-Diagnostics([string]$log) {
  # What is still running with a window, and the end of the setup log: enough to see a hidden prompt or a hang.
  Get-Process | Where-Object { $_.MainWindowTitle } | Format-Table Id, ProcessName, MainWindowTitle -AutoSize | Out-String | Write-Host
  if ($log -and (Test-Path $log)) { Get-Content $log -Tail 40 | Write-Host }
}

# Wait for the setup program itself only ("-Wait" would also wait for programs it starts afterwards).
$p = Start-Process $Setup -ArgumentList '/VERYSILENT', '/SUPPRESSMSGBOXES', '/NORESTART', '/LOG=install.log' -PassThru
if (-not $p.WaitForExit(300000)) { Show-Diagnostics "install.log"; throw "the installer did not finish" }
if ($p.ExitCode -ne 0) { throw "installer exit code $($p.ExitCode)" }
$menu = "$env:APPDATA\Microsoft\Windows\Start Menu\Programs"
if (-not (Get-ChildItem $menu -Recurse -Filter "Deciplain.lnk" -ErrorAction SilentlyContinue)) {
  Get-ChildItem $menu -Recurse | Select-Object -ExpandProperty FullName | Write-Host
  throw "Start-menu entry missing"
}

python -B packaging/common/smoke_test.py --python "$inst\runtime\python.exe" --app "$inst\app" --report $Report
if ($LASTEXITCODE -ne 0) { throw "installed smoke test failed" }

function Show-State([string]$when) {
  Write-Host "--- Deciplain data folder $when ($env:LOCALAPPDATA\Deciplain):"
  Get-ChildItem "$env:LOCALAPPDATA\Deciplain" -Force -ErrorAction SilentlyContinue | Select-Object -ExpandProperty FullName | Write-Host
}
# Where the installed copy keeps its data, in its own words (state folder from diagnostics), before uninstalling.
& "$inst\runtime\python.exe" -I -X utf8 -m backend.doctor --json --no-version-probe 2>$null | Select-String -Pattern 'state' | Select-Object -First 5 | Write-Host
Show-State "before uninstall"
$unins = (Get-ChildItem "$inst\unins*.exe" | Select-Object -First 1).FullName
$u = Start-Process $unins -ArgumentList '/VERYSILENT', '/SUPPRESSMSGBOXES', '/NORESTART', "/LOG=$PWD\uninstall.log" -PassThru
if (-not $u.WaitForExit(300000)) { Show-Diagnostics "uninstall.log"; throw "the uninstaller did not finish" }
# The uninstaller hands over to a temporary copy of itself; wait until the files are really gone.
$deadline = (Get-Date).AddMinutes(3)
while ((Test-Path "$inst\app") -and ((Get-Date) -lt $deadline)) { Start-Sleep -Seconds 3 }
if (Test-Path "$inst\app") { throw "application files left after uninstall" }
Show-State "after uninstall"
if (-not (Test-Path "$env:LOCALAPPDATA\Deciplain\state")) { throw "user data was not kept" }
"Installer round trip passed: install, Start menu, smoke test, uninstall, data kept."
