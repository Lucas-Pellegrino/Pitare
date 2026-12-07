#!/usr/bin/env bash
# Build d'un paquet .deb (Debian/Ubuntu, amd64 et arm64 pour Raspberry Pi 5).
set -euo pipefail
cd "$(dirname "$0")/.."
pip install pyinstaller
pyinstaller --onefile --name pitare \
    --add-data "pitare/providers/legal_providers.json:pitare/providers" \
    pitare/__main__.py
ARCH="$(dpkg --print-architecture)"
mkdir -p "deb/pitare/DEBIAN" "deb/pitare/usr/bin" "deb/pitare/usr/share/applications"
cp dist/pitare "deb/pitare/usr/bin/pitare"
cat > "deb/pitare/usr/share/applications/pitare.desktop" <<'EOF'
[Desktop Entry]
Name=Pitare
Exec=pitare
Type=Application
Categories=AudioVideo;
EOF
cat > "deb/pitare/DEBIAN/control" <<EOF
Package: pitare
Version: 0.1.0
Architecture: ${ARCH}
Depends: mpv
Description: Client natif de recherche et lecture de torrents (daemon Elementum)
EOF
dpkg-deb --build deb/pitare "pitare_0.1.0_${ARCH}.deb"
