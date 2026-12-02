@echo off
setlocal
cd /d "%~dp0"
title NSE Day Trader - Indian Market
color 0A

set "ROOT=%~dp0"
set "SK=%ROOT%.agents\skills"
set "OUT=%ROOT%reports"

set "PY="
where python >nul 2>&1 && set "PY=python"
if not defined PY where py >nul 2>&1 && set "PY=py"
if not defined PY goto NOPY

:MENU
cls
echo ==================================================================
echo.
echo            N S E   D A Y   T R A D E R      I N D I A
echo.
echo ==================================================================
echo   NSE data  ^|  prices in INR  ^|  times in IST
echo   Analysis only - nothing here ever places an order.
echo ==================================================================
echo.
echo    [1]  START  - Market overview, quick   (Nifty 50, ~1 min)
echo    [2]  START  - Market overview, full    (Nifty 100 + sectors + FII/DII)
echo    [3]  START  - Scan for setups          (Nifty 100, top 10)
echo    [4]  START  - Scan for setups          (full NSE equity, slow)
echo    [5]  OPEN   - Latest report
echo.
echo    [6]  FII / DII  - cash + F&O (index & stock futures/options)
echo    [7]  OPTIONS    - max pain, max OI, PCR (NIFTY, BANKNIFTY)
echo    [8]  F&O STOCKS - long AND short setups
echo    [9]  NEWS       - filings + headlines for the watchlist
echo.
echo    [0]  Exit
echo.
set "CH="
set /p "CH=  Type a number then press Enter: "
if "%CH%"=="1" goto MKT_QUICK
if "%CH%"=="2" goto MKT_FULL
if "%CH%"=="3" goto SCAN_100
if "%CH%"=="4" goto SCAN_ALL
if "%CH%"=="5" goto OPEN_REPORT
if "%CH%"=="6" goto FII
if "%CH%"=="7" goto OPTIONS
if "%CH%"=="8" goto FNO
if "%CH%"=="9" goto NEWS
if "%CH%"=="0" goto END
goto MENU

:MKT_QUICK
cls
echo.
echo  [ START ] Market overview - quick Nifty 50 check
echo  This takes about a minute. Leave this window open.
echo.
%PY% "%SK%\nse-trader-market\scripts\market.py" --universe nifty50 --out "%OUT%\market"
echo.
echo  Report written to: %OUT%\market\market.md
echo.
pause
goto MENU

:MKT_FULL
cls
echo.
echo  [ START ] Market overview - Nifty 100, sectors, FII/DII
echo  This is slower. Leave this window open.
echo.
%PY% "%SK%\nse-trader-market\scripts\market.py" --universe nifty100 --out "%OUT%\market"
echo.
echo  Report written to: %OUT%\market\market.md
echo.
pause
goto MENU

:SCAN_100
cls
echo.
echo  [ START ] Scanning Nifty 100 for daily setups, top 10
echo  Leave this window open.
echo.
%PY% "%SK%\nse-trader-scanner\scripts\scan.py" --mode daily --universe nifty100 --top 10 --out "%OUT%\scan"
echo.
echo  Report written to: %OUT%\scan
echo.
pause
goto MENU

:SCAN_ALL
cls
echo.
echo  [ START ] Full NSE equity scan - this can take several minutes
echo.
%PY% "%SK%\nse-trader-scanner\scripts\scan.py" --mode daily --universe eq --min-price 50 --min-turnover 5 --top 20 --out "%OUT%\scan"
echo.
echo  Report written to: %OUT%\scan
echo.
pause
goto MENU

:FII
cls
echo.
echo  [ START ] FII / DII - cash market plus equity derivatives
echo.
%PY% "%ROOT%tools\fii_all.py" --out "%OUT%\fii"
echo.
%PY% "%ROOT%tools\option_chain.py" --out "%OUT%\options"
echo.
%PY% "%ROOT%tools\fno_scanner.py" --top 10 --out "%OUT%\fno"
echo.
echo  Saved under: %OUT%
echo.
pause
goto MENU

:OPTIONS
cls
echo.
echo  [ START ] Index options - max pain, max OI walls, PCR
echo.
%PY% "%ROOT%tools\option_chain.py" --out "%OUT%\options"
echo.
%PY% "%ROOT%tools\fii_all.py" --out "%OUT%\fii"
echo.
%PY% "%ROOT%tools\fno_scanner.py" --top 10 --out "%OUT%\fno"
echo.
echo  Saved under: %OUT%
echo.
pause
goto MENU

:FNO
cls
echo.
echo  [ START ] F&O stocks - long and short setups
echo  Scans every F&O-eligible stock. A few minutes.
echo.
%PY% "%ROOT%tools\fno_scanner.py" --top 10 --out "%OUT%\fno"
echo.
echo  Saved under: %OUT%\fno
echo.
pause
goto MENU

:NEWS
cls
echo.
echo  [ START ] News for the current watchlist
set "TK=RELIANCE,TCS,HDFCBANK,ICICIBANK,INFY"
if exist "%OUT%\scan\watchlist.json" for /f "delims=" %%T in ('%PY% "%ROOT%tools\watchlist_tickers.py"') do set "TK=%%T"
echo  Tickers: %TK%
echo.
%PY% "%SK%\nse-trader-news\scripts\news.py" --tickers "%TK%" --hours 48 --out "%OUT%\news"
echo.
echo  Saved under: %OUT%\news
echo.
pause
goto MENU

:OPEN_REPORT
cls
if not exist "%OUT%" goto NOREPORT
start "" "%OUT%"
goto MENU

:NOREPORT
echo.
echo  No reports yet. Run option [1] first.
echo.
pause
goto MENU

:NOPY
cls
echo.
echo  Python was not found on this PC, so nothing can start.
echo  Install Python from https://python.org and tick "Add to PATH".
echo.
pause
goto END

:END
endlocal
