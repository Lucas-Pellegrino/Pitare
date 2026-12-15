#!/usr/bin/env bash
# Pin l'image cross-compiler elementumorg/libtorrent-go par DIGEST.
#
# Les tags platform (:linux-x64, :linux-arm64, :windows-x64) sont MUTABLES :
# re-pousses upstream le 2026-12-14 (build.yml de libtorrent-go tourne sur chaque
# push) avec libtorrent 1.2.20 (commit fb0e059 "Migrate to libtorrent 1.2.20"),
# alors que notre go.mod épingle libtorrent-go dbbd9f146d13 prévu pour RC_1_1 :
# le build swig casse ("Unable to find 'libtorrent/export.hpp'").
#
# Les digests ci-dessous = images utilisées par le dernier run build-packages
# vert (run 49315380139, 2026-12-14, log "Digest: sha256:..." au docker pull).
# Le Makefile d'elementum fait `docker run elementumorg/libtorrent-go:<platform>`
# : docker utilise l'image locale si elle existe, donc on pull le digest puis
# on le re-taggue sous le nom de tag attendu.
set -euo pipefail

PLATFORM="${1:?usage: pin_libtorrent_image.sh <linux-x64|linux-arm64|windows-x64>}"

case "$PLATFORM" in
  linux-x64)   DIGEST="sha256:66873c74967a3fd4e3fca51bac405b1ab8ccb4236b25cbcb59600ad199844e4e" ;;
  linux-arm64) DIGEST="sha256:bbf48d72026183e6b372ce1d25706f8d5238622e2228cb9bdc33a70ea7496ce7" ;;
  windows-x64) DIGEST="sha256:5141c46be46e07c78ba5f1983bd6106fbb9894fd9d83d50b549aea1d16947363" ;;
  *) echo "pas de digest épinglé pour la plateforme '$PLATFORM'" >&2; exit 1 ;;
esac

docker pull "elementumorg/libtorrent-go@${DIGEST}"
docker tag "elementumorg/libtorrent-go@${DIGEST}" "elementumorg/libtorrent-go:${PLATFORM}"
echo "image épinglée: elementumorg/libtorrent-go:${PLATFORM} -> ${DIGEST}"
