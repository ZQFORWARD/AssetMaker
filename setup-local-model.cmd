@echo off
setlocal
set PYTHONUTF8=1
cd /d "%~dp0"
".venv\Scripts\python.exe" -u scripts\setup_local_model.py
if errorlevel 1 (
  echo Local model setup failed. See the output above.
  pause
  exit /b 1
)
echo Local model setup completed.
pause
