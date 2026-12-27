@echo off
chcp 65001 >nul
cd /d "%~dp0"

set "TASK_NAME=EcoTek-PC-Server"
echo Dang go bo tac vu tu dong khoi dong "%TASK_NAME%"...
schtasks /Delete /F /TN "%TASK_NAME%"
if errorlevel 1 (
    echo.
    echo [THONG BAO] Khong tim thay tac vu "%TASK_NAME%" hoac khong the xoa.
    pause
    exit /b 1
)

echo.
echo [THANH CONG] Da go bo tac vu tu dong khoi dong "%TASK_NAME%".
echo.
pause
