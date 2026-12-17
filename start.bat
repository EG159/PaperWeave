@echo off
chcp 65001 >nul
cd /d "%~dp0"
where py >nul 2>nul
if %errorlevel%==0 (
  py -3 scripts\bootstrap.py
) else (
  python scripts\bootstrap.py
)
if errorlevel 1 goto error
exit /b 0
:error
echo Startup failed. Please check the message above and ensure Python 3.11.8+ is installed.
echo 启动失败。请查看上方提示，确认已安装 Python 3.11.8 或更新版本。
pause
exit /b 1
