@echo off
setlocal
set PYTHONUTF8=1
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo Please follow README.md to install the Python environment.
  pause
  exit /b 1
)
if not exist "dist\index.html" (
  call npm.cmd run build
  if errorlevel 1 exit /b 1
)
echo AssetMaker: http://127.0.0.1:8787
".venv\Scripts\python.exe" -m assetmaker serve
