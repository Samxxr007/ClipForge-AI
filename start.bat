@echo off
cd /d "%~dp0"
where ffmpeg >nul 2>nul || (echo Install FFmpeg and add it to PATH & pause & exit /b 1)
if not exist .venv\Scripts\python.exe py -3 -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
if errorlevel 1 exit /b 1
if not exist config.json copy config.example.json config.json >nul
start "" "http://127.0.0.1:8765"
.venv\Scripts\python.exe app.py
pause
