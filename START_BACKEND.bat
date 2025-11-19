@echo off
echo ============================================================
echo    NSE Volume Burst Screener - Starting Backend Server
echo ============================================================
echo.
echo Checking Python installation...
python --version
echo.
echo Starting backend server...
echo Press Ctrl+C to stop the server
echo.
python backend.py
pause
