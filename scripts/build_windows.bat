@echo off
REM Build d'un exe Windows x64 100%% autonome : Pitare + Elementum + mpv embarques.
REM Necessite Python + pip. Le exe resultant n'a besoin de RIEN d'autre sur la cible.
cd /d "%~dp0.."
REM Installe TOUTES les deps du projet (PySide6, subliminal, requests) : sans
REM PySide6, PyInstaller construit un exe qui plante au lancement (ImportError).
pip install pyinstaller .

REM 1. Binaire Elementum embarque, PULLE DE LA CI (artefact elementum-windows-x64 du
REM dernier run build-packages.yml en succes) - le daemon n'est PAS compile en local.
REM scripts/ensure_daemon.py verifie que le binaire contient les routes de nos patches
REM (patches/elementum/*.patch). Le binaire publie upstream (v0.1.119) n'a PAS l'API
REM /api : ne jamais l'utiliser.
REM   /rebuild-daemon = force le re-pull ; /sync = si les patches locaux sont plus recents
REM   que l'artefact, dispatche la CI sur la branche courante (push requise) et attend.
set "NEED_DAEMON="
set "DAEMON_ARGS="
if "%~1"=="/rebuild-daemon" set "NEED_DAEMON=1" & set "DAEMON_ARGS=--force"
if "%~1"=="/sync" set "DAEMON_ARGS=--sync"
if not exist build\bin\elementum.exe set "NEED_DAEMON=1"
if not "%NEED_DAEMON%"=="1" (
  findstr /c:"movies/discover" build\bin\elementum.exe >nul 2>&1 || set "NEED_DAEMON=1"
  findstr /c:"shows/discover" build\bin\elementum.exe >nul 2>&1 || set "NEED_DAEMON=1"
)
if "%NEED_DAEMON%"=="1" (
  REM NB: pas de parentheses dans un echo a l'interieur d'un bloc if (...)
  REM -> le parser cmd les prend pour des delimiteurs de bloc et plante.
  echo Pull du daemon CI - artefact elementum-windows-x64...
  py -3.12 scripts\ensure_daemon.py --output build\bin\elementum.exe %DAEMON_ARGS%
  if errorlevel 1 (
    echo ECHEC: pull du daemon CI a echoue
    exit /b 1
  )
) else (
  echo INFO: build\bin\elementum.exe deja patche, reutilise
)
REM 2. mpv embarque (dernier zip 'full' x86_64 de mpv-player/mpv : mpv.exe + DLLs).
REM    Le nom d'asset varie selon les releases : on le resout via l'API GitHub.
if not exist build\mpv.exe (
  for /f "delims=" %%u in ('python -c "from pitare.player import mpv_portable_url; print(mpv_portable_url())"') do set "MPV_URL=%%u"
  if defined MPV_URL (
    powershell -Command "Invoke-WebRequest -Uri '%MPV_URL%' -OutFile build\mpv.zip" 2>nul || echo "Telechargement mpv a faire manuellement dans build\mpv.zip"
  )
  if exist build\mpv.zip powershell -Command "Expand-Archive -Path build\mpv.zip -DestinationPath build\mpv -Force"
  if exist build\mpv\mpv.exe copy /y build\mpv\mpv.exe build\mpv.exe
)

REM Exe LEGER volontairement : mpv n'est PAS embarque, il est telecharge au
REM premier lancement dans %APPDATA%\pitare\bin\mpv - voir ensure_portable_mpv.
if not exist build\mpv.exe (
  echo INFO: mpv non embarque - choix exe leger, telecharge au premier lancement
)

REM 3. Exe onefile via le SPEC versionne (pitare.spec) : collect_submodules/
REM collect_data_files pour subliminal/babelfish/guessit - sinon l'exe CI aurait
REM 'subliminal non installe' (imports dans des try/except non detectes).
REM Daemon embarque : build\bin\elementum.exe (binaire par defaut du spec).
REM mpv NON embarque (exe leger) : telecharge au premier lancement.
pyinstaller --clean --noconfirm pitare.spec
if not exist dist\pitare.exe (
  echo ECHEC: dist\pitare.exe introuvable & exit /b 1
)
powershell -Command "Compress-Archive -Path dist\pitare.exe -DestinationPath pitare-windows-x64.zip -Force"
echo Exe autonome genere : dist\pitare.exe et pitare-windows-x64.zip
