@echo off
setlocal
cd /d "%~dp0"
title Pulse - Fraud detection lab
echo First setup needs internet to download the Python packages.
py -3.12 -c "import sys" >nul 2>&1
if errorlevel 1 goto fallback
py -3.12 launch.py
goto finish
:fallback
python -c "import sys" >nul 2>&1
if errorlevel 1 goto missing
python launch.py
goto finish
:missing
echo Install 64-bit Python 3.12. Read START_HERE.txt.
pause
exit /b 1
:finish
if not errorlevel 1 exit /b 0
echo Check the error above and see START_HERE.txt.
pause
exit /b 1
