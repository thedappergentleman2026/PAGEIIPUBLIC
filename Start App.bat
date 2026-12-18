@echo off
REM Opens the Social Content App.
REM The first time (and after the app fails to open) it runs the start-up check first: Python, pip, the app's
REM packages and Ollama (app\startup_check.ps1). It asks before installing anything. To run the check again,
REM delete user\setup-ok.txt.
cd /d "%~dp0"
if not exist "user\setup-ok.txt" goto check
set /p PY=<"user\setup-ok.txt"
if not exist "%PY%" goto check
goto start

:check
powershell -NoProfile -ExecutionPolicy Bypass -File "app\startup_check.ps1"
if errorlevel 1 exit /b 1
set /p PY=<"user\setup-ok.txt"

:start
"%PY%" app\main.py
if errorlevel 1 goto failed
exit /b 0

:failed
del "user\setup-ok.txt" >nul 2>&1
echo.
echo The app closed with an error. Details: user\logs\errors.txt
echo The start-up check will run the next time you open the app.
pause
exit /b 1
