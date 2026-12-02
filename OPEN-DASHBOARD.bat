@echo off
setlocal
cd /d "%~dp0"
title NSE Day Trader - Dashboard (keep this window open)

set "PY="
where python >nul 2>&1 && set "PY=python"
if not defined PY where py >nul 2>&1 && set "PY=py"
if not defined PY goto NOPY

echo ==================================================================
echo   NSE DAY TRADER DASHBOARD
echo ==================================================================
echo.
echo   Opening http://127.0.0.1:8765/dashboard.html
echo.
echo   Keep this window open while you use the dashboard.
echo   Close this window when you are done.
echo.
echo ==================================================================
echo.

start "" "http://127.0.0.1:8765/dashboard.html"
%PY% -m http.server 8765 --bind 127.0.0.1
goto END

:NOPY
echo.
echo  Python was not found, so the dashboard cannot start.
echo  Install Python from https://python.org and tick "Add to PATH".
echo.
pause

:END
endlocal
