@echo off
title Building Dynamic Island
cd /d "%~dp0"
echo.
echo  [1/2] Installing build tools (first time takes a minute)...
python -m pip install --upgrade pyinstaller -r requirements.txt
if errorlevel 1 goto fail

echo.
echo  [2/2] Building DynamicIsland.exe ...
python -m PyInstaller --noconfirm --clean --onefile --noconsole ^
  --name DynamicIsland --icon island.ico ^
  --collect-submodules winrt --hidden-import truststore --hidden-import certifi ^
  --hidden-import island_extras --hidden-import island_video --hidden-import island_ai --hidden-import island_devices --hidden-import island_call --hidden-import island_update --hidden-import island_together --hidden-import island_remind --hidden-import island_notify --hidden-import island_cricket --hidden-import island_pet --hidden-import island_circle --hidden-import psutil --add-data "peerjs.min.js;." --hidden-import PySide6.QtMultimedia --hidden-import PySide6.QtWebEngineWidgets --hidden-import PySide6.QtWebEngineCore --collect-submodules pycaw --collect-submodules screen_brightness_control ^
  --hidden-import wmi --hidden-import pythoncom --collect-data tzdata --collect-all icalendar ^
  --collect-submodules recurring_ical_events --exclude-module tkinter ^
  dynamic_island.py
if errorlevel 1 goto fail

echo.
echo  Done!  Your app is here:  %~dp0dist\DynamicIsland.exe
if defined CI exit /b 0
explorer "%~dp0dist"
pause
exit /b 0

:fail
echo.
echo  Build failed - scroll up to see the error, or send a screenshot.
if not defined CI pause
exit /b 1
