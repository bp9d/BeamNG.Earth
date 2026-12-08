@echo off
rem Starts the world server with the Japan settings: japan\run_server.ps1 (double-click, or from a console).
rem Its options pass through:
rem   run_server.bat                       aerial photos (GSI in Japan), cache E:\Cache\beamng-earth
rem   run_server.bat -Ground generated     upstream's generated ground
rem   run_server.bat -CacheDir D:\bne-cache -CacheCapGb 200
rem   run_server.bat --offline             (earthd's own options too)
rem Stop: Ctrl+C (a second Ctrl+C leaves at once).
setlocal
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0run_server.ps1" %*
set RC=%ERRORLEVEL%
if not "%RC%"=="0" (
    echo.
    echo world server ended with code %RC%
    pause
)
exit /b %RC%
