@echo off
setlocal
cd /d "%~dp0\.."
where py >nul 2>nul
if %errorlevel%==0 (
    py -3 -m grafo %*
    exit /b %errorlevel%
)
where python >nul 2>nul
if %errorlevel%==0 (
    python -m grafo %*
    exit /b %errorlevel%
)
where python3 >nul 2>nul
if %errorlevel%==0 (
    python3 -m grafo %*
    exit /b %errorlevel%
)
echo Error: Python 3.12+ no encontrado en PATH (py, python o python3). 1>&2
exit /b 1
