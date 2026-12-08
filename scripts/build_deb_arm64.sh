#!/usr/bin/env bash
# Construit le .deb arm64 (Raspberry Pi 5) sur un runner x64 via Docker/QEMU (arm64).
# Le nom du paquet depend de la version courante : on le detecte dans le conteneur.
set -euo pipefail
cd "$(dirname "$0")/.."
docker build --platform linux/arm64 -f scripts/Dockerfile.arm64 -t pitare-deb-arm64 .
DEB="$(docker run --rm --platform linux/arm64 pitare-deb-arm64 sh -c 'ls /src/pitare_*_arm64.deb | head -n1')"
CID="$(docker create --platform linux/arm64 pitare-deb-arm64)"
trap 'docker rm -f "${CID}" >/dev/null 2>&1 || true' EXIT
docker cp "${CID}:${DEB}" .
echo "Paquet arm64 genere : $(basename "${DEB}")"
