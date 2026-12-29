@echo off
setlocal
cd /d "%~dp0"
if defined MOMENTUM_PYTHON goto run
if not exist ".venv\Scripts\python.exe" (
    where py >nul 2>nul
    if errorlevel 1 (
        python -m venv .venv
    ) else (
        py -3.12 -m venv .venv
        if errorlevel 1 py -3 -m venv .venv
    )
    if errorlevel 1 goto failed
)
".venv\Scripts\python.exe" -c "import flask, pandas, numpy, yfinance, yaml, exchange_calendars, curl_cffi, pytest, tzdata" >nul 2>nul
if errorlevel 1 ".venv\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 goto failed
set "MOMENTUM_PYTHON=.venv\Scripts\python.exe"
:run
"%MOMENTUM_PYTHON%" app.py %*
if errorlevel 1 goto failed
exit /b 0

:failed
echo Echec du lancement. Voir le README et les messages ci-dessus.
pause
exit /b 1

