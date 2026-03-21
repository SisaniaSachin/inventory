@echo off
SETLOCAL ENABLEDELAYEDEXPANSION

REM ================= CONFIG =================
SET SERVER=http://192.168.4.56:3000/agent/installer
SET TARGET_DIR=C:\do_not_touch_system
SET TASK_NAME=AgentUpdater
SET LOGFILE=%TARGET_DIR%\install.log

REM ================= CREATE FOLDER =================
if not exist "%TARGET_DIR%" (
    mkdir "%TARGET_DIR%"
)

echo [%DATE% %TIME%] Starting agent installation > "%LOGFILE%"

REM ================= DOWNLOAD FILES =================
for %%F in (agent.exe agent_updater.exe agent_updater.xml) do (
    echo Downloading %%F...
    curl -L "%SERVER%/%%F" -o "%TARGET_DIR%\%%F" >> "%LOGFILE%" 2>&1

    if errorlevel 1 (
        echo ❌ Failed to download %%F
        exit /b 1
    )
)

REM ================= IMPORT SCHEDULED TASK =================
echo Importing scheduled task... >> "%LOGFILE%"
schtasks /create /tn "%TASK_NAME%" /xml "%TARGET_DIR%\agent_updater.xml" /f >> "%LOGFILE%" 2>&1

if errorlevel 1 (
    echo ❌ Failed to create scheduled task
    exit /b 1
)

REM ================= RUN TASK =================
echo Running scheduled task... >> "%LOGFILE%"
schtasks /run /tn "%TASK_NAME%" >> "%LOGFILE%" 2>&1

echo ✅ Agent installation completed successfully >> "%LOGFILE%"
echo Installation completed successfully.

ENDLOCAL
exit /b 0
