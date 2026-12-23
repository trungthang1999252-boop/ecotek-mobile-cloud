@echo off
chcp 65001 >nul
cd /d "%~dp0"

where python.exe >nul 2>&1
if errorlevel 1 (
    echo Khong tim thay python.exe! Vui long cai dat Python 3.12+ va them vao PATH.
    pause
    exit /b 1
)

python.exe app.py
if errorlevel 1 (
    echo.
    echo Ung dung da thoat voi ma loi %errorlevel%.
    pause
)
