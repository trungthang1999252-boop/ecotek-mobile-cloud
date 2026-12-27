@echo off
chcp 65001 >nul
cd /d "%~dp0"

set "SHORTCUT_PATH=%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup\EcoTek-PC-Server.lnk"

echo Dang go bo shortcut tu dong khoi dong "%SHORTCUT_PATH%"...
if not exist "%SHORTCUT_PATH%" (
    echo.
    echo [THONG BAO] Khong tim thay shortcut "%SHORTCUT_PATH%".
    pause
    exit /b 0
)

powershell -NoProfile -ExecutionPolicy Bypass -Command "$ws = New-Object -ComObject WScript.Shell; $lnk = $env:SHORTCUT_PATH; if (Test-Path -LiteralPath $lnk) { Remove-Item -LiteralPath $lnk -Force }"
if errorlevel 1 (
    echo.
    echo [LOI] Khong the xoa shortcut "%SHORTCUT_PATH%".
    pause
    exit /b 1
)

echo.
echo [THANH CONG] Da go bo tu dong khoi dong EcoTek PC Server.
echo.
pause
