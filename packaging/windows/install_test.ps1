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

# Wait for the setup program itself only ("-Wait" would also wait for programs it starts afterwards).
$p = Start-Process $Setup -ArgumentList '/VERYSILENT', '/SUPPRESSMSGBOXES', '/NORESTART', '/LOG=install.log' -PassThru
if (-not $p.WaitForExit(300000)) { throw "the installer did not finish" }
if ($p.ExitCode -ne 0) { throw "installer exit code $($p.ExitCode)" }
if (-not (Test-Path "$env:APPDATA\Microsoft\Windows\Start Menu\Programs\Deciplain.lnk")) { throw "Start-menu entry missing" }

python -B packaging/common/smoke_test.py --python "$inst\runtime\python.exe" --app "$inst\app" --report $Report
if ($LASTEXITCODE -ne 0) { throw "installed smoke test failed" }

$unins = (Get-ChildItem "$inst\unins*.exe" | Select-Object -First 1).FullName
$u = Start-Process $unins -ArgumentList '/VERYSILENT', '/SUPPRESSMSGBOXES', '/NORESTART' -PassThru
if (-not $u.WaitForExit(300000)) { throw "the uninstaller did not finish" }
# The uninstaller hands over to a temporary copy of itself; wait until the files are really gone.
$deadline = (Get-Date).AddMinutes(3)
while ((Test-Path "$inst\app") -and ((Get-Date) -lt $deadline)) { Start-Sleep -Seconds 3 }
if (Test-Path "$inst\app") { throw "application files left after uninstall" }
if (-not (Test-Path "$env:LOCALAPPDATA\Deciplain\state")) { throw "user data was not kept" }
"Installer round trip passed: install, Start menu, smoke test, uninstall, data kept."
