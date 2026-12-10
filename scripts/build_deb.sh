#!/usr/bin/env bash
# Build d'un paquet .deb autonome (Debian/Ubuntu, amd64 et arm64 pour Raspberry Pi 5).
# Le paquet embarque Pitare (Python+Qt via PyInstaller) ET le binaire Elementum :
# un seul fichier .deb suffit. mpv et les libs graphiques restent des
# dependances apt declarees (installees automatiquement par dpkg/apt).
set -euo pipefail
export PIP_BREAK_SYSTEM_PACKAGES=1
cd "$(dirname "$0")/.."

ARCH="$(dpkg --print-architecture)"
case "${ARCH}" in
  arm64) KEY="linux_arm64" ;;
  amd64) KEY="linux_amd64" ;;
  *) echo "architecture non supportee: ${ARCH}" >&2; exit 1 ;;
esac

# Version unique : lue depuis pyproject.toml (le tag v* porte la meme version).
VERSION="$(python3 -c "import tomllib; print(tomllib.load(open('pyproject.toml','rb'))['project']['version'])")"

pip install pyinstaller PySide6 requests subliminal
pyinstaller --onefile --name pitare \
    --add-data "pitare/providers/legal_providers.json:pitare/providers" \
    --add-data "pitare/providers/blocked_providers.json:pitare/providers" \
    --add-data "pitare/daemon/elementum_default_settings.json:pitare/daemon" \
    --hidden-import PySide6.QtCore --hidden-import PySide6.QtWidgets --hidden-import PySide6.QtGui \
    main.py

# Embarque le daemon buildé depuis vendor/elementum + nos patches (artefact CI
# elementum-linux-<arch>) : seule source avec l'API /api. PAS le binaire officiel.
cp "build/bin/elementum-${KEY}" deb/pitare/usr/bin/elementum

mkdir -p deb/pitare/DEBIAN deb/pitare/usr/share/applications
cp dist/pitare deb/pitare/usr/bin/pitare
cat > deb/pitare/usr/share/applications/pitare.desktop <<'EOF'
[Desktop Entry]
Name=Pitare
Exec=pitare
Type=Application
Categories=AudioVideo;
EOF
cat > deb/pitare/DEBIAN/control <<EOF
Package: pitare
Version: ${VERSION}
Architecture: ${ARCH}
Maintainer: Lucas Pellegrino
Depends: mpv, libgl1, libegl1, libxkbcommon0, libdbus-1-3, libfontconfig1
Description: Client natif de recherche et lecture de torrents (daemon Elementum embarque)
 Pitare embarque son interface Qt et le daemon Elementum : un seul paquet suffit.
EOF
dpkg-deb --build --root-owner-group deb/pitare "pitare_${VERSION}_${ARCH}.deb"
echo "Paquet autonome genere : pitare_${VERSION}_${ARCH}.deb"
