@echo off
setlocal
cd /d "%~dp0"
python -c "import sys; raise SystemExit(sys.version_info < (3, 11))" 2>nul
if errorlevel 1 (
  echo Se requiere Python 3.11 o posterior en PATH.
  pause
  exit /b 1
)
python -m hi_open_lab --open %*
if errorlevel 1 pause
