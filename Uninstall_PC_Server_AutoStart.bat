@echo off
chcp 65001 >nul
cd /d "%~dp0"

set "SHORTCUT_PATH=%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup\EcoTek-PC-Server.lnk"

echo Dang go bo tu dong khoi dong EcoTek PC Server (Registry + Task Scheduler + shortcut cu)...
powershell -NoProfile -ExecutionPolicy Bypass -Command "$removed = $false; $key = 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Run'; if (Test-Path -LiteralPath $key) { $props = Get-ItemProperty -LiteralPath $key -ErrorAction SilentlyContinue; if ($null -ne $props.EcoTekPCServer) { Remove-ItemProperty -LiteralPath $key -Name 'EcoTekPCServer' -Force; $removed = $true } }; $task = Get-ScheduledTask -TaskName 'EcoTekPCServerRunner' -ErrorAction SilentlyContinue; if ($null -ne $task) { Unregister-ScheduledTask -TaskName 'EcoTekPCServerRunner' -Confirm:$false -ErrorAction SilentlyContinue; $removed = $true }; $lnk = $env:SHORTCUT_PATH; if (Test-Path -LiteralPath $lnk) { Remove-Item -LiteralPath $lnk -Force; $removed = $true }; if ($removed) { Write-Host '[THANH CONG] Da go bo tu dong khoi dong EcoTek PC Server.' } else { Write-Host '[THONG BAO] Khong tim thay cau hinh tu dong khoi dong nao.' }"
if errorlevel 1 (
    echo.
    echo [LOI] Khong the go bo cau hinh tu dong khoi dong.
    pause
    exit /b 1
)

echo.
pause
