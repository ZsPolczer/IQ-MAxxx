@echo off
setlocal
cd /d "%~dp0"
set "PY=%USERPROFILE%\miniconda3\envs\alzheimer_env\python.exe"
if not exist "%PY%" set "PY=python"
set ZOMI_MOCK=1
echo Starting ZOMI IQ MAXXING quiz (mock chat)...
echo Stream: http://127.0.0.1:8789/quiz
echo Control: http://127.0.0.1:8789/control
echo Press Ctrl+C to stop.
echo.
"%PY%" -m uvicorn server.app:app --host 127.0.0.1 --port 8789
pause
