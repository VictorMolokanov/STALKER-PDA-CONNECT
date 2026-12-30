@echo off
chcp 65001 >nul
cd /d "%~dp0"
if not exist "python\python.exe" goto unpack
"python\python.exe" "app\pc_windows.py" %*
if errorlevel 1 pause
exit /b
:unpack
echo Extract the whole ZIP first, then run START-PDA.bat again.
echo Спершу розпакуй увесь архів, потім запусти START-PDA.bat ще раз.
pause
