@echo off
chcp 65001 >nul
cd /d "%~dp0"

set "PYTHON_EXE="
for /f "delims=" %%I in ('where python.exe 2^>nul') do (
    if not defined PYTHON_EXE set "PYTHON_EXE=%%I"
)

if not defined PYTHON_EXE (
    echo [LOI] Khong tim thay python.exe! Vui long cai dat Python 3.12+ va them vao PATH.
    pause
    exit /b 1
)

echo Dang khoi chay EcoTek PC Server...
"%PYTHON_EXE%" "%~dp0pc_server\run_pc_server.py" %*
set "EXIT_CODE=%ERRORLEVEL%"

if not "%EXIT_CODE%"=="0" (
    echo.
    echo [LOI] EcoTek PC Server da dung voi ma loi %EXIT_CODE%.
    pause
    exit /b %EXIT_CODE%
)
