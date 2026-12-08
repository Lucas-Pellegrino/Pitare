@echo off
REM Build d'un exe Windows x64 100%% autonome : Pitare + Elementum + mpv embarques.
REM Necessite Python + pip. Le exe resultant n'a besoin de RIEN d'autre sur la cible.
cd /d "%~dp0.."
REM Installe TOUTES les deps du projet (PySide6, subliminal, requests) : sans
REM PySide6, PyInstaller construit un exe qui plante au lancement (ImportError).
pip install pyinstaller .

REM 1. Binaire Elementum embarque : celui buildé depuis master par la CI si
REM present, sinon repli sur le binaire publie (v0.1.119, sans l'API /api).
if not exist build\bin\elementum.exe (
  python scripts\fetch_elementum.py --platform-key windows_amd64 --dest build\bin || exit /b 1
)
if not exist build\bin\elementum.exe (
  echo ECHEC: elementum.exe non telecharge & exit /b 1
)

REM 2. mpv embarque (build officiel mpv-x86_64, zip contenant mpv.exe + DLLs)
if not exist build\mpv.exe (
  powershell -Command "Invoke-WebRequest -Uri 'https://github.com/mpv-player/mpv/releases/download/latest/mpv-x86_64.zip' -OutFile build\mpv.zip" 2>nul || echo "Telechargement mpv a faire manuellement dans build\mpv.zip"
  if exist build\mpv.zip powershell -Command "Expand-Archive -Path build\mpv.zip -DestinationPath build\mpv -Force"
  if exist build\mpv\mpv.exe copy /y build\mpv\mpv.exe build\mpv.exe
)

REM 3. Exe onefile avec binaires embarques (--windowed : pas de console, les
REM erreurs sont journalisees dans %APPDATA%\pitare\pitare-crash.log)
if exist build\mpv.exe (
  pyinstaller --onefile --windowed --name pitare ^
    --add-data "pitare\providers\legal_providers.json;pitare\providers" ^
    --add-data "pitare\daemon\elementum_default_settings.json;pitare\daemon" ^
    --add-binary "build\bin\elementum.exe;." ^
    --add-binary "build\mpv.exe;." ^
    main.py
) else (
  pyinstaller --onefile --windowed --name pitare ^
    --add-data "pitare\providers\legal_providers.json;pitare\providers" ^
    --add-data "pitare\daemon\elementum_default_settings.json;pitare\daemon" ^
    --add-binary "build\bin\elementum.exe;." ^
    main.py
  echo "ATTENTION: mpv non embarque, installez mpv sur la cible ou fournissez build\mpv.exe"
)
if not exist dist\pitare.exe (
  echo ECHEC: dist\pitare.exe introuvable & exit /b 1
)
powershell -Command "Compress-Archive -Path dist\pitare.exe -DestinationPath pitare-windows-x64.zip -Force"
echo Exe autonome genere : dist\pitare.exe et pitare-windows-x64.zip
