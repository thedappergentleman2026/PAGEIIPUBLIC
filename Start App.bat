@echo off
REM Opens the Social Content App.
cd /d "%~dp0"
python app\main.py
if errorlevel 1 pause
