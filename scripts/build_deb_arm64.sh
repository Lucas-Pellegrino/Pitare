#!/usr/bin/env bash
# Construit pitare_0.1.0_arm64.deb sur un runner x64 via Docker/QEMU (arm64).
set -euo pipefail
cd "$(dirname "$0")/.."
docker build --platform linux/arm64 -f scripts/Dockerfile.arm64 -t pitare-deb-arm64 .
CID="$(docker create --platform linux/arm64 pitare-deb-arm64)"
docker cp "${CID}:/src/pitare_0.1.0_arm64.deb" .
docker rm "${CID}" >/dev/null
echo "Paquet arm64 genere : pitare_0.1.0_arm64.deb"
