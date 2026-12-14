@echo off
rem Double-click to start Kuroko Stills in Unreal with the Stills Editor tab open.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0tools\start_stills.ps1" -Editor %*
if errorlevel 1 pause
