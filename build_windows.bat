@echo off
setlocal
cd /d "%~dp0"

py -m pip install --upgrade pip
py -m pip install -r requirements.txt pyinstaller
if errorlevel 1 goto :error

py -m PyInstaller --noconfirm --clean --onefile --windowed --collect-all openpyxl --name RI-Gardes gui.py
if errorlevel 1 goto :error

echo.
echo Exe cree : dist\RI-Gardes.exe
pause
exit /b 0

:error
echo.
echo Echec de la construction.
pause
exit /b 1
