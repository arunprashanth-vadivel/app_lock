@echo off
REM AppLock uninstaller. Runs uninstall.py when Python is available, and
REM falls back to removing what it can without it.
setlocal
title AppLock Uninstaller
cd /d "%~dp0"

where python >/dev/null 2>&1
if errorlevel 1 goto trypy
python "%~dp0uninstall.py" %*
goto done

:trypy
where py >/dev/null 2>&1
if errorlevel 1 goto fallback
py "%~dp0uninstall.py" %*
goto done

:fallback
echo.
echo   Python was not found on this computer.
echo   AppLock cannot run without it, so there is nothing active to stop.
echo   Removing the leftovers instead.
echo.
taskkill /F /IM pythonw.exe >/dev/null 2>&1
reg delete "HKCU\Software\Microsoft\Windows\CurrentVersion\Run" /v AppLock /f >/dev/null 2>&1
echo   Startup entry removed.
echo.
echo   Delete your saved settings, PIN and locked-app list?
echo       %APPDATA%\AppLock
echo.
set "REPLY="
set /p REPLY=  Type YES to delete, or press Enter to keep it: 
if /i "%REPLY%"=="YES" goto wipe
echo   Kept.
goto lastword

:wipe
rmdir /s /q "%APPDATA%\AppLock" 2>nul
echo   Deleted.

:lastword
echo.
echo   Finally, delete this folder by hand:
echo       %~dp0

:done
echo.
pause
endlocal
