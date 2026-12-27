@echo off
chcp 65001 >nul
cd /d "%~dp0"

set "TASK_NAME=EcoTek-PC-Server"
set "PYTHONW_EXE="
for /f "delims=" %%I in ('where pythonw.exe 2^>nul') do (
    if not defined PYTHONW_EXE set "PYTHONW_EXE=%%I"
)

if not defined PYTHONW_EXE (
    echo [LOI] Khong tim thay pythonw.exe! Vui long cai dat Python 3.12+ va them vao PATH.
    pause
    exit /b 1
)

set "RUNNER_SCRIPT=%~dp0pc_server\run_pc_server.py"
if not exist "%RUNNER_SCRIPT%" (
    echo [LOI] Khong tim thay file: %RUNNER_SCRIPT%
    pause
    exit /b 1
)

echo Dang dang ky tac vu tu dong khoi dong "%TASK_NAME%" khi dang nhap Windows...
schtasks /Create /F /SC ONLOGON /TN "%TASK_NAME%" /TR "\"%PYTHONW_EXE%\" \"%RUNNER_SCRIPT%\""
if errorlevel 1 (
    echo.
    echo [LOI] Khong the tao Scheduled Task "%TASK_NAME%".
    echo Hay thu chay file nay bang quyen Administrator neu Windows chan.
    pause
    exit /b 1
)

echo.
echo [THANH CONG] Da cai dat tu dong chay EcoTek PC Server khi dang nhap Windows!
echo - Ten tac vu: %TASK_NAME%
echo - File log: %~dp0cloud_data\pc_server.log
echo - De chay ngay bay gio khong can khoi dong lai may, chay lenh:
echo   schtasks /Run /TN "%TASK_NAME%"
echo.
pause
