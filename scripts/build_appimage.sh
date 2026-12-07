#!/usr/bin/env bash
# Build AppImage (Linux x86_64 et Raspberry Pi 5 / arm64) via PyInstaller.
set -euo pipefail
cd "$(dirname "$0")/.."
pip install pyinstaller
pyinstaller --onefile --name pitare \
    --add-data "pitare/providers/legal_providers.json:pitare/providers" \
    -m pitare || pyinstaller --onefile --name pitare \
    --add-data "pitare/providers/legal_providers.json:pitare/providers" \
    pitare/__main__.py
# Etape AppImageKit (appimagetool) a executer sur la cible si disponible :
# appimagetool dist/pitare Pitare.AppImage
echo "Binaire genere dans dist/"
