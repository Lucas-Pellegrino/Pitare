#!/usr/bin/env bash
# Build d'un paquet .deb autonome (Debian/Ubuntu, amd64 et arm64 pour Raspberry Pi 5).
# Le paquet embarque Pitare (Python+Qt via PyInstaller) ET le binaire Elementum :
# aucune installation manuelle, seul mpv reste une dependance apt (declaree Depends).
set -euo pipefail
cd "$(dirname "$0")/.."

ARCH="$(dpkg --print-architecture)"
case "${ARCH}" in
  arm64) KEY="linux_arm64" ;;
  amd64) KEY="linux_amd64" ;;
  *) echo "architecture non supportee: ${ARCH}" >&2; exit 1 ;;
esac

pip install pyinstaller
pyinstaller --onefile --name pitare \
    --add-data "pitare/providers/legal_providers.json:pitare/providers" \
    pitare/__main__.py

# Embarque le binaire Elementum de la bonne archi dans /usr/bin (donc dans le PATH).
python scripts/fetch_elementum.py --platform-key "${KEY}" --dest deb/pitare/usr/bin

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
Version: 0.1.0
Architecture: ${ARCH}
Depends: mpv
Description: Client natif de recherche et lecture de torrents (daemon Elementum embarque)
EOF
dpkg-deb --build deb/pitare "pitare_0.1.0_${ARCH}.deb"
echo "Paquet autonome genere : pitare_0.1.0_${ARCH}.deb (mpv installe automatiquement via apt)"
