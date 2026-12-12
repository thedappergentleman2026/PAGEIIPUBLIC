@echo off
REM Runs the regression tests (unit, system, UI). Real-model checks: python -m pytest -m model
cd /d "%~dp0"
python -m pytest %*
echo.
if errorlevel 1 (
  echo SOME TESTS FAILED. The newest "failed ..." file in the test-results folder has the details.
) else (
  echo ALL TESTS PASSED.
)
echo Log of this run: test-results\last-run.txt
pause
