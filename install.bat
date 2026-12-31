@echo off
REM Install the three dependencies AppLock needs.
REM No --upgrade: these are shared libraries, and bumping a version that
REM already works can break other Python projects on this machine.
echo Installing AppLock dependencies...
python -m pip install -r "%~dp0requirements.txt"
if errorlevel 1 (
    echo.
    echo Install failed. Make sure Python 3.9+ is on your PATH.
    pause
    exit /b 1
)
echo.
echo Done. Run AppLock.bat to start.
pause
