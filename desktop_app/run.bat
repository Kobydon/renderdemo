@echo off
REM AssempaFie Graphics desktop app - needs only Python 3.7 or newer (nothing to pip install)
cd /d "%~dp0"
where py >nul 2>nul
if %errorlevel%==0 (
    py -3 main.py
) else (
    python main.py
)
if errorlevel 1 (
    echo.
    echo Could not start the app. Make sure Python 3.7 or newer is installed
    echo with the "tcl/tk and IDLE" option ticked, and "Add Python to PATH".
    pause
)
