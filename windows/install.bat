@echo off
cd /d "%~dp0"
rem Remove the "downloaded from the internet" mark so Windows does not block the scripts.
powershell -NoProfile -Command "Get-ChildItem -LiteralPath '%~dp0' -Recurse -ErrorAction SilentlyContinue | Unblock-File -ErrorAction SilentlyContinue" 2>nul
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0install.ps1" %*
echo.
pause
