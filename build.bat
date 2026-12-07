@echo off
cd /d "%~dp0"
title Build MultiCopy.exe
python -m pip install --upgrade pyinstaller
python -m PyInstaller --noconfirm --windowed --onefile --name MultiCopy --icon assets\icon.ico --add-data "assets;assets" main.py
echo Done. You will find the program in dist\MultiCopy.exe
pause
