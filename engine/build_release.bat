@echo off
setlocal

set "ROOT=%~dp0"
cd /d "%ROOT%"

if defined PYTHON_EXE (
  set "PYTHON_CMD=%PYTHON_EXE%"
) else if exist "%USERPROFILE%\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe" (
  set "PYTHON_CMD=%USERPROFILE%\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe"
) else (
  set "PYTHON_CMD=python"
)

"%PYTHON_CMD%" build_release.py
exit /b %ERRORLEVEL%
