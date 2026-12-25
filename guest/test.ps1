# Runs inside Windows 10 and does what a person does with a file that came from a browser: double-clicks it, answers the
# Windows warning, clicks through the installer and opens Deciplain, under several Windows settings.
$ErrorActionPreference = "Continue"
Start-Sleep -Seconds 60   # let the first desktop settle
Add-Type -AssemblyName UIAutomationClient, UIAutomationTypes
$R = (Get-Volume -FileSystemLabel RESULTS | Select-Object -First 1).DriveLetter + ":"
$inst = "$env:LOCALAPPDATA\Programs\Deciplain"
$data = "$env:LOCALAPPDATA\Deciplain"
$desk = [Environment]::GetFolderPath('Desktop')
$name = "Deciplain-0.1.0-rc.6-windows-x64-experimental-setup.exe"
$url = "https://github.com/Boussenme/deciplain/releases/download/v0.1.0-rc.6/$name"
$file = "$desk\$name"
$lnk = "$env:APPDATA\Microsoft\Windows\Start Menu\Programs\Deciplain.lnk"
$keys = New-Object -ComObject WScript.Shell
$UIA = [System.Windows.Automation.AutomationElement]
$n = 0; $copies = 0

function Log($text) { Add-Content "$R\log.txt" "$(Get-Date -Format HH:mm:ss) $($text | Out-String)".TrimEnd() }
function Verdict($text) { Add-Content "$R\log.txt" "VERDICT $text" }

function Admin([string]$code) {
  $script:n++
  $f = "C:\dptest\req\r$($script:n)"
  Set-Content "$f.tmp" $code; Move-Item "$f.tmp" "$f.ps1"
  $end = (Get-Date).AddSeconds(240)
  while (-not (Test-Path "$f.done") -and (Get-Date) -lt $end) { Start-Sleep -Milliseconds 300 }
  Log "admin step ($code) -> $(Get-Content "$f.out" -Raw -ErrorAction SilentlyContinue)"
}

function Find-Element([string]$text) {
  $c = New-Object System.Windows.Automation.PropertyCondition($UIA::NameProperty, $text)
  foreach ($w in $UIA::RootElement.FindAll('Children', [System.Windows.Automation.Condition]::TrueCondition)) {
    try { $e = $w.FindFirst('Subtree', $c); if ($e) { return $e } } catch {}
  }
}
function Press-Element([string]$text) {
  $e = Find-Element $text
  if (-not $e) { return $false }
  try { $e.GetCurrentPattern([System.Windows.Automation.InvokePattern]::Pattern).Invoke(); return $true }
  catch { try { $e.SetFocus(); $keys.SendKeys("{ENTER}"); return $true } catch { Log "press '$text': $_"; return $false } }
}
function Screen-State {
  $setup = Get-Process | Where-Object { $_.ProcessName -like 'Deciplain-*' -and $_.MainWindowTitle }
  $blue = (Find-Element "Windows protected your PC") -or (Find-Element "More info") -or (Find-Element "Don$([char]0x2019)t run")
  if ($setup) { "INSTALLER OPENED" } elseif ($blue) { "BLUE WARNING SHOWN" } else { "NOTHING VISIBLE" }
}
function Top-Windows { ($UIA::RootElement.FindAll('Children', [System.Windows.Automation.Condition]::TrueCondition) | ForEach-Object { "$($_.Current.Name) [$($_.Current.ClassName)]" }) -join " | " }
function Close-Installer {
  if ((Screen-State) -eq "BLUE WARNING SHOWN") { Log "Don't run: $((Press-Element "Don't run") -or (Press-Element "Don$([char]0x2019)t run"))"; Start-Sleep -Seconds 3 }
  Admin "Get-Process | Where-Object { `$_.ProcessName -like 'Deciplain-*' -or `$_.ProcessName -eq 'smartscreen' } | Stop-Process -Force"
  Start-Sleep -Seconds 3
}
function Put-File {
  $script:copies++
  $folder = "$desk\case$($script:copies)"
  New-Item -ItemType Directory $folder -Force | Out-Null
  $script:file = "$folder\$name"; $to = $script:file
  # The same file and the same mark that a browser leaves on it.
  Copy-Item C:\dptest\rc6.exe $to -Force
  Set-Content -LiteralPath $to -Stream Zone.Identifier -Value "[ZoneTransfer]`r`nZoneId=3`r`nReferrerUrl=https://deciplain.boussen.me/`r`nHostUrl=$url"
}
function Double-Click([string]$tag, [int]$times = 1) {
  Put-File
  for ($i = 0; $i -lt $times; $i++) { Start-Process explorer.exe -ArgumentList "`"$($script:file)`""; Start-Sleep -Milliseconds 700 }
  $state = "NOTHING VISIBLE"; $t0 = Get-Date
  while ($state -eq "NOTHING VISIBLE" -and ((Get-Date) - $t0).TotalSeconds -lt 60) { Start-Sleep -Seconds 1; $state = Screen-State }
  $took = [int]((Get-Date) - $t0).TotalSeconds
  Start-Sleep -Seconds 6   # time for a screenshot
  Log "windows: $(Top-Windows)"
  Verdict "double-click, ${tag}: $state after $took s"
}
function App-State {
  try { $page = (Invoke-WebRequest "http://127.0.0.1:8000/" -UseBasicParsing -TimeoutSec 3).StatusCode } catch { $page = 0 }
  $w = @(Get-Process pythonw, python -ErrorAction SilentlyContinue | Where-Object { $_.MainWindowTitle -eq 'Deciplain' }).Count
  [pscustomobject]@{ Page = $page; Windows = $w }
}
function Wait-App([string]$tag) {
  $t0 = Get-Date
  do { Start-Sleep -Seconds 2; $s = App-State } while (($s.Page -ne 200 -or $s.Windows -lt 1) -and ((Get-Date) - $t0).TotalSeconds -lt 120)
  $took = [int]((Get-Date) - $t0).TotalSeconds
  Start-Sleep -Seconds 10
  $s = App-State
  Verdict "${tag}: $(if ($s.Page -eq 200 -and $s.Windows -ge 1) { 'OPENED' } else { 'DID NOT OPEN' }) after $took s (page $($s.Page), windows $($s.Windows))"
  $d = "$R\" + ($tag -replace '[^a-z0-9]+', '-')
  New-Item -ItemType Directory $d -Force | Out-Null
  Copy-Item "$data\start.log", "$data\state\server.log", "$data\state\window.log" $d -ErrorAction SilentlyContinue
}
function Stop-App {
  Admin "Get-CimInstance Win32_Process | Where-Object { `$_.ExecutablePath -like '*\Programs\Deciplain\*' } | ForEach-Object { Stop-Process -Id `$_.ProcessId -Force }"
  Start-Sleep -Seconds 3
}

function Part([string]$title, [scriptblock]$code) { Log "== $title"; try { . $code } catch { Log "TEST ERROR in ${title}: $_ $($_.ScriptStackTrace)" } }

  curl.exe -fsSL -o C:\dptest\rc6.exe $url
  Log "SHA-256 $((Get-FileHash C:\dptest\rc6.exe).Hash)"

Part "1. Google Chrome, download to the Desktop" {
  curl.exe -fsSL -o C:\dptest\chrome.msi https://dl.google.com/chrome/install/googlechromestandaloneenterprise64.msi
  Admin "Start-Process msiexec -ArgumentList '/i C:\dptest\chrome.msi /qn /norestart' -Wait; New-Item 'HKLM:\SOFTWARE\Policies\Google\Chrome' -Force | Out-Null; Set-ItemProperty 'HKLM:\SOFTWARE\Policies\Google\Chrome' DownloadDirectory '$desk'"
  $chrome = "$env:ProgramFiles\Google\Chrome\Application\chrome.exe"
  if (Test-Path $chrome) {
    Start-Process $chrome -ArgumentList '--no-first-run', '--no-default-browser-check', $url
    $end = (Get-Date).AddSeconds(90)
    while (-not (Test-Path $file) -and (Get-Date) -lt $end) { Start-Sleep -Seconds 2 }
    Start-Sleep -Seconds 8
    Log (Get-ChildItem $desk -Force | Format-Table Name, Length -AutoSize)
    Verdict "Chrome download: $(if (Test-Path $file) { 'file arrived on the Desktop' } else { 'FILE DID NOT ARRIVE' })"
    if (Test-Path $file) { Log "mark: $(Get-Content -LiteralPath $file -Stream Zone.Identifier -ErrorAction SilentlyContinue)" }
    Get-Process chrome -ErrorAction SilentlyContinue | Stop-Process -Force -ErrorAction SilentlyContinue
  } else { Log "Chrome could not be installed" }

}

Part "2. double-click under different Windows settings" {
  try { Double-Click "normal Windows"; Close-Installer } catch { Log "TEST ERROR: $_" }
  try { Double-Click "clicked 4 times" 4; Close-Installer } catch { Log "TEST ERROR: $_" }
  Admin "New-NetFirewallRule -DisplayName dpblock -Direction Outbound -Program C:\Windows\System32\smartscreen.exe -Action Block | Out-Null"
  try { Double-Click "security check has no internet"; Close-Installer } catch { Log "TEST ERROR: $_" }
  Admin "Remove-NetFirewallRule -DisplayName dpblock"
  Admin "Get-Process smartscreen -ErrorAction SilentlyContinue | Stop-Process -Force; takeown /f C:\Windows\System32\smartscreen.exe; icacls C:\Windows\System32\smartscreen.exe /grant '*S-1-5-32-544:F'; Rename-Item C:\Windows\System32\smartscreen.exe smartscreen.off"
  try { Double-Click "security check removed from Windows"; Close-Installer } catch { Log "TEST ERROR: $_" }
  Admin "Rename-Item C:\Windows\System32\smartscreen.off smartscreen.exe; Test-Path C:\Windows\System32\smartscreen.exe"
  Put-File
  Admin "Start-Process '$($script:file)'"
  Start-Sleep -Seconds 20
  Log "windows: $(Top-Windows)"
  Verdict "double-click, as Administrator: $(Screen-State)"
  Close-Installer

}

Part "3. the whole way by hand: warning, installer, open" {
  Double-Click "before Run anyway"
  if ((Screen-State) -eq "BLUE WARNING SHOWN") {
    Log "More info: $(Press-Element 'More info')"; Start-Sleep -Seconds 6
    Log "Run anyway: $(Press-Element 'Run anyway')"; Start-Sleep -Seconds 15
  }
  Verdict "after Run anyway: $(Screen-State)"
  $setup = Get-Process | Where-Object { $_.ProcessName -like 'Deciplain-*' -and $_.MainWindowTitle } | Select-Object -First 1
  if ($setup) {
    foreach ($k in '%a', '%n', '%n', '%i') { [void]$keys.AppActivate($setup.Id); Start-Sleep -Seconds 1; $keys.SendKeys($k); Start-Sleep -Seconds 5 }
    $end = (Get-Date).AddSeconds(90)
    while (-not (Test-Path $lnk) -and (Get-Date) -lt $end) { Start-Sleep -Seconds 2 }
    Start-Sleep -Seconds 12
    [void]$keys.AppActivate($setup.Id); Start-Sleep -Seconds 1; $keys.SendKeys('%f')
    Verdict "installed by hand: $(Test-Path $lnk)"
    Wait-App "released, opened by the installer"
  }
  if (-not (Test-Path $lnk)) {
    Unblock-File $script:file
    Start-Process $script:file -ArgumentList '/VERYSILENT', '/SUPPRESSMSGBOXES', '/NORESTART' -Wait
    Log "installed silently instead: $(Test-Path $lnk)"
  }

}

Part "4. the icon" {
  Stop-App
  1..4 | ForEach-Object { Start-Process explorer.exe -ArgumentList "`"$lnk`""; Start-Sleep -Milliseconds 700 }
  Wait-App "released, icon clicked 4 times"
  Stop-App
  Admin "Start-Process '$lnk'"
  Wait-App "released, icon as Administrator"
  Stop-App

}

Part "5. the new build over it" {
  Start-Process C:\dptest\new-setup.exe -ArgumentList '/VERYSILENT', '/SUPPRESSMSGBOXES', '/NORESTART' -Wait
  Start-Process explorer.exe -ArgumentList "`"$lnk`""
  Wait-App "new build, icon"
  Stop-App
  Admin "Start-Process '$lnk'"
  Wait-App "new build, icon as Administrator"
}
Log "finished"
Start-Sleep -Seconds 5
shutdown /s /t 5 /f
