@echo off
powershell.exe -NoLogo -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\install-windows.ps1" -BundleSource "%~dp0." %*
set "INSTALL_EXIT_CODE=%ERRORLEVEL%"
echo.
pause
exit /b %INSTALL_EXIT_CODE%
