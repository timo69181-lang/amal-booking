@echo off
cd /d "%~dp0"
where python >nul 2>nul
if errorlevel 1 (
  where py >nul 2>nul
  if errorlevel 1 (
    echo Python 3 is required to run the booking app.
    pause
    exit /b 1
  )
  set "PYTHON=py -3"
) else (
  set "PYTHON=python"
)
echo Starting the app. Open http://127.0.0.1:8765/ in your browser.
echo Keep this window open while using the app. Press Ctrl+C to stop.
%PYTHON% server.py
if errorlevel 1 pause
