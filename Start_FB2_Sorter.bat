@echo off
setlocal
cd /d "%~dp0"
rem Use a separate environment; do not modify previous installations.
set "PYEXE=%~dp0.venv\Scripts\python.exe"
if not "%~1"=="" goto explicit_env
if exist "%PYEXE%" goto dependencies
where py >nul 2>nul
if errorlevel 1 (
  python -m venv .venv
) else (
  py -3 -m venv .venv
)
if errorlevel 1 goto failed
:dependencies
"%PYEXE%" -c "import PIL,lxml,tkinter,psutil,pypdfium2,reportlab" >nul 2>nul
if errorlevel 1 (
  "%PYEXE%" -m pip install -r requirements.txt
  if errorlevel 1 goto failed
)
goto run
:explicit_env
set "PYEXE=%~1"
"%PYEXE%" -c "import PIL,lxml,tkinter,psutil,pypdfium2,reportlab" >nul 2>nul
if errorlevel 1 goto failed
:run
"%PYEXE%" FB2_Sorter.py
if errorlevel 1 goto failed
exit /b 0
:failed
echo Failed to start. Install 64-bit Python with Tcl/Tk, or supply a compatible environment.
echo Internet is needed only if dependencies must be installed.
pause
exit /b 1
