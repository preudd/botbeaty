@echo off
setlocal EnableExtensions
cd /d "%~dp0"

powershell -NoProfile -ExecutionPolicy Bypass -Command ^
  "$ErrorActionPreference='SilentlyContinue'; ^
   $c = Get-NetTCPConnection -LocalPort 8000 -State Listen; ^
   if (-not $c) { Write-Host 'No LISTEN process on port 8000.'; exit 0 }; ^
   $c | ForEach-Object { ^
     Write-Host ('Stopping PID ' + $_.OwningProcess); ^
     Stop-Process -Id $_.OwningProcess -Force ^
   }"

endlocal
