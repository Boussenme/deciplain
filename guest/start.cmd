@echo off
rem First logon runs elevated. The test itself runs as a scheduled task without administrator rights, as a person's clicks do.
mkdir C:\dptest
copy /y %1\test.ps1 C:\dptest\ >nul
copy /y %1\new-setup.exe C:\dptest\ >nul
powercfg /change monitor-timeout-ac 0
powercfg /change standby-timeout-ac 0
schtasks /create /f /tn dptest /sc once /st 00:00 /rl LIMITED /it /tr "powershell -NoProfile -ExecutionPolicy Bypass -File C:\dptest\test.ps1"
schtasks /change /tn dptest /ri 0 >nul 2>&1
schtasks /run /tn dptest
