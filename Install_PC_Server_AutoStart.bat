@echo off
chcp 65001 >nul
cd /d "%~dp0"

set "PYTHONW_EXE="
for /f "delims=" %%I in ('where pythonw.exe 2^>nul') do (
    if not defined PYTHONW_EXE set "PYTHONW_EXE=%%I"
)

if not defined PYTHONW_EXE (
    echo [LOI] Khong tim thay pythonw.exe! Vui long cai dat Python 3.12+ va them vao PATH.
    pause
    exit /b 1
)

set "WORKDIR=%~dp0"
set "RUNNER_SCRIPT=%~dp0pc_server\run_pc_server.py"
if not exist "%RUNNER_SCRIPT%" (
    echo [LOI] Khong tim thay file: %RUNNER_SCRIPT%
    pause
    exit /b 1
)

set "STARTUP_DIR=%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup"
set "SHORTCUT_PATH=%STARTUP_DIR%\EcoTek-PC-Server.lnk"

echo Dang tao shortcut tu dong khoi dong "%SHORTCUT_PATH%"...
powershell -NoProfile -ExecutionPolicy Bypass -Command "$ws = New-Object -ComObject WScript.Shell; $sc = $ws.CreateShortcut($env:SHORTCUT_PATH); $sc.TargetPath = $env:PYTHONW_EXE; $sc.Arguments = ('\"' + $env:RUNNER_SCRIPT + '\"'); $sc.WorkingDirectory = $env:WORKDIR.TrimEnd('\'); $sc.WindowStyle = 7; $sc.Description = 'EcoTek PC Server AutoStart'; $sc.Save()"
if errorlevel 1 (
    echo.
    echo [LOI] Khong the tao shortcut "%SHORTCUT_PATH%".
    pause
    exit /b 1
)

echo.
echo [THANH CONG] Da cai dat tu dong chay EcoTek PC Server khi dang nhap Windows!
echo - Shortcut: %SHORTCUT_PATH%
echo - File log: %~dp0cloud_data\pc_server.log
echo - Khong can quyen Administrator va ho tro duong dan co dau/khoang trang.
echo.
pause
