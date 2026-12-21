@echo off
setlocal
chcp 65001 >nul
cd /d "%~dp0.."
set "PYTHONUTF8=1"
set "PYTHONDONTWRITEBYTECODE=1"

if defined AGENTLAB_PYTHON goto :run_agentlab
py -3 --version >nul 2>nul
if not errorlevel 1 goto :run_py
python --version >nul 2>nul
if not errorlevel 1 goto :run_python
if exist "%LOCALAPPDATA%\Programs\Python\Python311\python.exe" goto :run_local

echo [agent-lab] Python 3 was not found. Set AGENTLAB_PYTHON to python.exe.
exit /b 1

:run_agentlab
"%AGENTLAB_PYTHON%" -B -m unittest discover -s agent-lab\tests -v %*
exit /b %ERRORLEVEL%

:run_py
py -3 -B -m unittest discover -s agent-lab\tests -v %*
exit /b %ERRORLEVEL%

:run_python
python -B -m unittest discover -s agent-lab\tests -v %*
exit /b %ERRORLEVEL%

:run_local
"%LOCALAPPDATA%\Programs\Python\Python311\python.exe" -B -m unittest discover -s agent-lab\tests -v %*
exit /b %ERRORLEVEL%
