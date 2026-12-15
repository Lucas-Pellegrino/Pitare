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

# Libs X11/wayland requises par les plugins Qt embarques (libqxcb, libqwayland...)
# : on les installe dans l'ENV DE BUILD pour que PyInstaller les RESOLVE et les
# bundle dans l'exe (sinon warnings 'Library not found' et plugin illisible sur
# un systeme minimal type Raspberry Pi). Sans elles, `import PySide6.QtCore`
# echoue aussi dans un conteneur minimal -> le hook ne collecte AUCUN plugin Qt.
if [ "$(id -u)" = "0" ]; then APT="apt-get"; else APT="sudo apt-get"; fi
"$APT" update -qq && "$APT" install -y -qq \
    libxcb1 libxcb-cursor0 libxcb-icccm4 libxcb-image0 libxcb-keysyms1 \
    libxcb-render-util0 libxcb-shape0 libxcb-xkb1 libxcb-util1 libxkbcommon-x11-0 \
    libwayland-client0 libwayland-cursor0 libwayland-egl1 \
    libgl1 libegl1 libxkbcommon0 libdbus-1-3 libfontconfig1 libfreetype6 libglib2.0-0

pip install pyinstaller PySide6 requests subliminal
# Spec versionné (collect_submodules subliminal/babelfish/... : sinon l'exe du deb
# aurait 'subliminal non installe'). Daemon NON embarque dans l'exe (PITARE_DAEMON_BIN
# vide) : il est installe a part dans /usr/bin/elementum, trouve via le PATH.
PITARE_DAEMON_BIN="" pyinstaller --clean --noconfirm pitare.spec

mkdir -p deb/pitare/usr/bin deb/pitare/DEBIAN deb/pitare/usr/share/applications

# Embarque le daemon buildé depuis vendor/elementum + nos patches (artefact CI
# elementum-linux-<arch>) : seule source avec l'API /api. PAS le binaire officiel.
cp "build/bin/elementum-${KEY}" deb/pitare/usr/bin/elementum

cp dist/pitare deb/pitare/usr/bin/pitare

# Les deux binaires DOIVENT etre executables dans le paquet : l'artefact CI
# elementum est livre en 644, et sans le bit x shutil.which() ne le trouve pas
# -> le daemon ne demarre jamais ("daemon non joignable" au lancement).
chmod 0755 deb/pitare/usr/bin/pitare deb/pitare/usr/bin/elementum
# Vérification ELF de l'en-tête avec `od` (coreutils, présent partout) et PAS le
# paquet `file` : absent du conteneur arm64 (scripts/Dockerfile.arm64), le build
# deb-arm64 plantait en CI ("file: command not found"). Octets : magic 7f 45 4c 46,
# classe 02 = 64-bit, e_machine en 18-19 (3e00 = x86-64, b700 = aarch64).
ELF_MAGIC="$(od -An -tx1 -N4 deb/pitare/usr/bin/elementum | tr -d ' \n')"
ELF_CLASS="$(od -An -tx1 -j4 -N1 deb/pitare/usr/bin/elementum | tr -d ' \n')"
ELF_MACHINE="$(od -An -tx1 -j18 -N2 deb/pitare/usr/bin/elementum | tr -d ' \n')"
case "${ARCH}" in
  arm64) WANT_MACHINE="b700" ;;
  amd64) WANT_MACHINE="3e00" ;;
esac
if [ "${ELF_MAGIC}" != "7f454c46" ] || [ "${ELF_CLASS}" != "02" ] || [ "${ELF_MACHINE}" != "${WANT_MACHINE}" ]; then
  echo "ERREUR: le binaire elementum embarque n'est pas un ELF 64-bit ${ARCH} valide (magic=${ELF_MAGIC} class=${ELF_CLASS} machine=${ELF_MACHINE})" >&2
  exit 1
fi
test -x deb/pitare/usr/bin/pitare && test -x deb/pitare/usr/bin/elementum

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
Depends: mpv, libgl1, libegl1, libxkbcommon0, libdbus-1-3, libfontconfig1, libxcb1, libxcb-cursor0, libxcb-icccm4, libxcb-image0, libxcb-keysyms1, libxcb-render-util0, libxcb-shape0, libxcb-xkb1, libxcb-util1, libxkbcommon-x11-0, libwayland-client0, libwayland-cursor0, libwayland-egl1
Description: Client natif de recherche et lecture de torrents (daemon Elementum embarque)
 Pitare embarque son interface Qt et le daemon Elementum : un seul paquet suffit.
EOF
dpkg-deb --build --root-owner-group deb/pitare "pitare_${VERSION}_${ARCH}.deb"
echo "Paquet autonome genere : pitare_${VERSION}_${ARCH}.deb"
