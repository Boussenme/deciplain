@echo off
rem First logon runs elevated. The test itself runs without administrator rights, as a person's clicks do; helper.ps1 is
rem its only elevated part and changes settings of this throwaway machine for the different cases.
mkdir C:\dptest
mkdir C:\dptest\req
copy /y %1\*.ps1 C:\dptest\ >nul
copy /y %1\new-setup.exe C:\dptest\ >nul
powercfg /change monitor-timeout-ac 0
powercfg /change standby-timeout-ac 0
schtasks /create /f /tn dphelper /sc once /st 00:00 /rl HIGHEST /it /tr "powershell -NoProfile -WindowStyle Minimized -ExecutionPolicy Bypass -File C:\dptest\helper.ps1" <nul
schtasks /create /f /tn dptest /sc once /st 00:00 /rl LIMITED /it /tr "powershell -NoProfile -WindowStyle Minimized -ExecutionPolicy Bypass -File C:\dptest\test.ps1" <nul
schtasks /run /tn dphelper <nul
schtasks /run /tn dptest <nul
