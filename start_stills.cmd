@echo off
rem Double-click to start Kuroko Stills: Unreal, the producer page, then the page in your browser.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0tools\start_stills.ps1" %*
if errorlevel 1 pause
