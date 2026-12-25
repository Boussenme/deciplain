# Runs the requests of test.ps1 that need administrator rights, one at a time.
while ($true) {
  foreach ($f in Get-ChildItem C:\dptest\req\*.ps1 -ErrorAction SilentlyContinue) {
    & $f.FullName *> ($f.FullName -replace '\.ps1$', '.out')
    Move-Item $f.FullName ($f.FullName -replace '\.ps1$', '.done') -Force
  }
  Start-Sleep -Milliseconds 500
}
