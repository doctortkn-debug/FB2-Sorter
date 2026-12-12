@echo off
setlocal
cd /d "%~dp0"
set "PYEXE=%~dp0.venv\Scripts\python.exe"
if exist "%PYEXE%" goto install
where py >nul 2>nul
if errorlevel 1 (
  python -m venv .venv
) else (
  py -3 -m venv .venv
)
if errorlevel 1 goto failed
:install
"%PYEXE%" -m pip install -r requirements.txt
if errorlevel 1 goto failed
"%PYEXE%" preflight428.py
if errorlevel 1 goto failed
exit /b 0
:failed
echo Dependency installation or validation failed. Check Python and internet access.
pause
exit /b 1
