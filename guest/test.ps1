# Runs inside Windows 10: download, install and open Deciplain as a person would. Everything is written to the RESULTS disk.
$ErrorActionPreference = "Continue"
Start-Sleep -Seconds 60   # let the first desktop settle
$R = (Get-Volume -FileSystemLabel RESULTS | Select-Object -First 1).DriveLetter + ":"
$inst = "$env:LOCALAPPDATA\Programs\Deciplain"
$data = "$env:LOCALAPPDATA\Deciplain"
$name = "Deciplain-0.1.0-rc.6-windows-x64-experimental-setup.exe"
$url = "https://github.com/Boussenme/deciplain/releases/download/v0.1.0-rc.6/$name"

function Log($text) { $line = "$(Get-Date -Format HH:mm:ss) $($text | Out-String)".TrimEnd(); Add-Content "$R\log.txt" $line }
function Verdict($text) { Add-Content "$R\log.txt" "VERDICT $text" }
function Windows-Open { Get-Process | Where-Object { $_.MainWindowTitle } | Select-Object Id, ProcessName, MainWindowTitle | Format-Table -AutoSize }

function Security-Events {
  foreach ($l in 'Microsoft-Windows-Windows Defender/Operational', 'Microsoft-Windows-CodeIntegrity/Operational', 'Application') {
    Get-WinEvent -LogName $l -MaxEvents 500 -ErrorAction SilentlyContinue | Where-Object { $_.Message -match 'Deciplain|pythonw?\.exe' } |
      Select-Object -First 10 | Format-List TimeCreated, Id, ProviderName, Message
  }
}

function Try-Deciplain($tag, $setup) {
  Log "== ${tag}: installing"
  $p = Start-Process $setup -ArgumentList '/VERYSILENT', '/SUPPRESSMSGBOXES', '/NORESTART', "/LOG=$R\$tag-install.log" -PassThru
  if (-not $p.WaitForExit(300000)) { Log "installer did not finish"; Verdict "${tag}: installer hangs"; return }
  Log "installer exit code $($p.ExitCode)"
  $lnk = "$env:APPDATA\Microsoft\Windows\Start Menu\Programs\Deciplain.lnk"
  if (-not (Test-Path $lnk)) { Verdict "${tag}: not installed"; return }
  Log "== ${tag}: opening from the Start menu"
  Start-Process $lnk
  $page = $null
  $deadline = (Get-Date).AddSeconds(150)
  while ((Get-Date) -lt $deadline) {
    Start-Sleep -Seconds 3
    try { $page = (Invoke-WebRequest "http://127.0.0.1:8000/" -UseBasicParsing -TimeoutSec 3).StatusCode } catch { $page = $null }
    $own = Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -like '*backend.desktop_window*' }
    $browser = Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -like '*--app=http://127.0.0.1:8000*' }
    $starting = Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -match 'backend\.(start_guard|orchestrator_launcher)' }
    if ($page -eq 200 -and ($own -or $browser) -and -not $starting) { break }
  }
  Start-Sleep -Seconds 30   # time for screenshots of the opened window
  $kind = if ($own) { "own window" } elseif ($browser) { "browser window" } else { "no window" }
  Log "page answer: $page; window: $kind; still starting: $([bool]$starting)"
  Log (Windows-Open)
  if ($page -eq 200 -and ($own -or $browser)) { Verdict "${tag}: opened ($kind)" } else { Verdict "${tag}: DID NOT OPEN" }
  New-Item -ItemType Directory "$R\$tag" -Force | Out-Null
  Copy-Item "$data\start.log", "$data\state\server.log", "$data\state\window.log" "$R\$tag" -ErrorAction SilentlyContinue
  Push-Location "$inst\app"
  cmd /c "..\runtime\python.exe -I -X utf8 -m backend.doctor > $R\$tag\doctor.txt 2>&1"
  if ($page -ne 200 -or -not ($own -or $browser)) {
    $s = Start-Process cmd -ArgumentList "/c ..\runtime\python.exe -I -u -X utf8 -X faulthandler -m backend.orchestrator_launcher > $R\$tag\console.txt 2>&1" -WorkingDirectory "$inst\app" -PassThru
    [void]$s.WaitForExit(120000)
  }
  Pop-Location
  Log (Security-Events)
}

try {
  Log (Get-CimInstance Win32_OperatingSystem | Format-List Caption, Version, OSArchitecture)
  Log "administrator rights: $(([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole('Administrators'))"
  $wv = 'HKLM:\SOFTWARE\WOW6432Node\Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}'
  Log "WebView2 runtime: $((Get-ItemProperty $wv -ErrorAction SilentlyContinue).pv)"

  Log "== downloading with Microsoft Edge"
  $file = "$env:USERPROFILE\Downloads\$name"
  Start-Process msedge -ArgumentList '--no-first-run', $url
  $deadline = (Get-Date).AddSeconds(180)
  while (-not (Test-Path $file) -and (Get-Date) -lt $deadline) { Start-Sleep -Seconds 3 }
  Start-Sleep -Seconds 20
  Log (Get-ChildItem "$env:USERPROFILE\Downloads" -Force | Format-Table Name, Length -AutoSize)
  if (Test-Path $file) { Verdict "browser download: file arrived" }
  else {
    Verdict "browser download: FILE DID NOT ARRIVE (see the screenshots)"
    curl.exe -fsSL -o $file $url
  }
  Log "SHA-256 $((Get-FileHash $file).Hash)"
  Get-Process msedge -ErrorAction SilentlyContinue | Stop-Process -Force

  Log "== double-clicking the installer (with the Windows warning a person sees)"
  $before = (Get-Process).Id
  $sh = Start-Process explorer.exe -ArgumentList "`"$file`"" -PassThru
  Start-Sleep -Seconds 45
  Log (Windows-Open)
  $seen = Get-Process | Where-Object { $before -notcontains $_.Id } | Select-Object Id, ProcessName
  Log ($seen | Format-Table -AutoSize)
  Get-Process | Where-Object { $_.ProcessName -like 'Deciplain-*' -or $_.ProcessName -eq 'smartscreen' } | Stop-Process -Force -ErrorAction SilentlyContinue
  Start-Sleep -Seconds 5

  # A person clicks "Run anyway" here. The test continues with its own copy in this throwaway machine.
  Copy-Item $file C:\dptest\released-setup.exe
  Unblock-File C:\dptest\released-setup.exe
  Try-Deciplain "released" "C:\dptest\released-setup.exe"
  Try-Deciplain "new" "C:\dptest\new-setup.exe"
} catch { Log "TEST ERROR: $_ $($_.ScriptStackTrace)" }
Log "finished"
Start-Sleep -Seconds 5
shutdown /s /t 5 /f
