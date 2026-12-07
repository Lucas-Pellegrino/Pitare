@echo off
REM Build d'un zip Windows x64 via PyInstaller (necessite Python + mpv installes).
cd /d "%~dp0.."
pip install pyinstaller
pyinstaller --onefile --name pitare --add-data "pitare\providers\legal_providers.json;pitare\providers" pitare\__main__.py
powershell -Command "Compress-Archive -Path dist\pitare.exe -DestinationPath pitare-windows-x64.zip"
echo Binaire genere dans dist\ et pitare-windows-x64.zip
