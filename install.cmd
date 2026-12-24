@echo off
rem Double-click to install gt3-mcp. Options are passed on, e.g.  install.cmd -NoRegister  /  install.cmd -Uninstall
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0install.ps1" %*
echo.
pause
