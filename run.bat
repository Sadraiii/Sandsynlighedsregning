@echo off
rem One-click start for the DTU 02405 study app. Double-click, or pass options: run.bat -Desktop
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0run.ps1" %*
if errorlevel 1 pause
