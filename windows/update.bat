@echo off
rem Usage: update.bat new-igorsbox.zip   (you can also drag the .zip onto this file)
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0update.ps1" %*
echo.
pause
