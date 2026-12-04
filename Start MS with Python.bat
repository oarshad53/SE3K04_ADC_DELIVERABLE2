@echo off
cd /d "%~dp0"
py -3 open_ms.py
if errorlevel 1 pause
