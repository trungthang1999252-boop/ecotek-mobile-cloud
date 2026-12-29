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

set "RUNNER_SCRIPT=%~dp0pc_server\run_pc_server.py"
if not exist "%RUNNER_SCRIPT%" (
    echo [LOI] Khong tim thay file: %RUNNER_SCRIPT%
    pause
    exit /b 1
)

set "RUN_KEY=HKCU:\Software\Microsoft\Windows\CurrentVersion\Run"
set "VALUE_NAME=EcoTekPCServer"
set "SHORTCUT_PATH=%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup\EcoTek-PC-Server.lnk"

echo Dang cau hinh tu dong khoi dong qua Windows Registry + Task Scheduler self-healing...
powershell -NoProfile -ExecutionPolicy Bypass -Command "$wd = (Get-Location).Path; $runner = Join-Path $wd 'pc_server\run_pc_server.py'; if (-not (Test-Path -LiteralPath $runner)) { Write-Error ('Khong tim thay: ' + $runner); exit 1 }; $arg = '\"' + $runner + '\"'; $cmd = '\"' + $env:PYTHONW_EXE + '\" ' + $arg; New-Item -Path 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Run' -Force | Out-Null; Set-ItemProperty -Path 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Run' -Name 'EcoTekPCServer' -Value $cmd; if (Test-Path -LiteralPath $env:SHORTCUT_PATH) { Remove-Item -LiteralPath $env:SHORTCUT_PATH -Force }; $action = New-ScheduledTaskAction -Execute $env:PYTHONW_EXE -Argument $arg -WorkingDirectory $wd; $t1 = New-ScheduledTaskTrigger -AtLogOn -User $env:USERNAME; $t2 = New-ScheduledTaskTrigger -Once -At (Get-Date).AddMinutes(1) -RepetitionInterval (New-TimeSpan -Minutes 5); $settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -ExecutionTimeLimit ([TimeSpan]::Zero) -MultipleInstances IgnoreNew -StartWhenAvailable -RestartCount 999 -RestartInterval (New-TimeSpan -Minutes 1); Register-ScheduledTask -TaskName 'EcoTekPCServerRunner' -Action $action -Trigger @($t1, $t2) -Settings $settings -Force | Out-Null"
if errorlevel 1 (
    echo.
    echo [LOI] Khong the ghi cau hinh tu dong khoi dong (Registry / Task Scheduler).
    pause
    exit /b 1
)

echo.
echo [THANH CONG] Da cai dat tu dong chay & tu hoi sinh EcoTek PC Server!
echo - Registry: HKCU\Software\Microsoft\Windows\CurrentVersion\Run\%VALUE_NAME%
echo - Task Scheduler: EcoTekPCServerRunner (AtLogOn + tu kiem tra/bat lai moi 5 phut)
echo - File log: %~dp0cloud_data\pc_server.log
echo - Khong can quyen Administrator va ho tro day du duong dan tieng Viet/khoang trang.
echo.
pause
