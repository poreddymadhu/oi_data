@echo off
echo =========================================
echo  Starting NSE Option Chain Launcher
echo =========================================
echo.

REM --- Use full python path if needed ---
set PYTHON_EXE=python

set PROJECT_DIR=C:\oi_data
set SCRIPT=%PROJECT_DIR%\src\my_run.py

echo 🕒 Current date and time:
echo %DATE% %TIME%
echo.

cd /d %PROJECT_DIR%

echo 🚀 Running launcher script...
%PYTHON_EXE% "%SCRIPT%"

echo.
echo Launcher finished.
