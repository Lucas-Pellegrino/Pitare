#!/usr/bin/env bash
# Build AppImage autonome (Linux x86_64 et Raspberry Pi 5 / arm64) :
# embarque Pitare (Python+Qt) ET le binaire Elementum. mpv reste une dependance
# systeme classique (present par defaut sur la plupart des distributions desktop).
set -euo pipefail
cd "$(dirname "$0")/.."

ARCH="$(uname -m)"
case "${ARCH}" in
  aarch64|arm64) KEY="linux_arm64" ;;
  x86_64) KEY="linux_amd64" ;;
  *) echo "architecture non supportee: ${ARCH}" >&2; exit 1 ;;
esac

pip install pyinstaller
python scripts/fetch_elementum.py --platform-key "${KEY}" --dest build/bin

pyinstaller --onefile --name pitare \
    --add-data "pitare/providers/legal_providers.json:pitare/providers" \
    --add-data "pitare/daemon/elementum_default_settings.json:pitare/daemon" \
    --add-binary "build/bin/elementum:." \
    main.py

# Etape AppImageKit (appimagetool) a executer sur la cible si disponible :
#   appimagetool dist/pitare Pitare-${ARCH}.AppImage
echo "Binaire autonome genere dans dist/ (elementum embarque)"
