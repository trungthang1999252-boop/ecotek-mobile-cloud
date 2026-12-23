@echo off
chcp 65001 >nul
cd /d "%~dp0"

where pythonw.exe >nul 2>&1
if errorlevel 1 (
    echo Khong tim thay pythonw.exe! Vui long cai dat Python 3.12+ va them vao PATH.
    pause
    exit /b 1
)

start "" pythonw.exe app.py
