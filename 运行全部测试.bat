@echo off
chcp 65001 >nul
cd /d "%~dp0"
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\run_tests.ps1"
if errorlevel 1 (
  echo.
  echo Tests failed. Review the messages above.
  pause
  exit /b 1
)
echo.
echo All tests passed.
pause
