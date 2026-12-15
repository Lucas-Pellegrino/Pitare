"""Mise a jour automatique du daemon Elementum au lancement.

Les binaires officiels sont publies dans le depot GitHub
elgatito/elementum-binaries (un binaire par dossier de plateforme, ex.
linux_x64/elementum, linux_arm64/elementum, windows_x64/elementum.exe).
Au lancement : on compare le commit distant au stamp local, on telecharge
le binaire de la plateforme s'il manque ou est obsolete, on l'installe dans
un repertoire gere par l'application, puis le DaemonManager le lance.
"""

from __future__ import annotations

import logging
import os
import platform
import sys
import tempfile
from pathlib import Path

import requests

log = logging.getLogger(__name__)

BINARIES_REPO = "elgatito/elementum-binaries"
COMMITS_API = f"https://api.github.com/repos/{BINARIES_REPO}/commits/master"
RAW_BASE = f"https://raw.githubusercontent.com/{BINARIES_REPO}/master"

PLATFORM_DIRS = {
    "linux_arm64": "linux_arm64",
    "linux_amd64": "linux_x64",
    "windows_amd64": "windows_x64",
}

# e_machine ELF attendue par plateforme (evite d'embarquer un binaire
# d'une autre archi, ex. page d'erreur HTML ou build x64 sur un Pi arm64).
ELF_E_MACHINE = {
    "linux_arm64": 183,  # EM_AARCH64
    "linux_amd64": 62,   # EM_X86_64
}


def validate_binary(path: Path, key: str) -> None:
    """Verifie que le binaire telecharge correspond bien a la plateforme cible."""
    if key.startswith("windows"):
        with open(path, "rb") as fh:
            if fh.read(2) != b"MZ":
                raise UpdaterError(f"binaire windows invalide (pas un PE/MZ): {path}")
        return
    expected = ELF_E_MACHINE.get(key)
    if expected is None:
        return
    with open(path, "rb") as fh:
        head = fh.read(20)
    if len(head) < 20 or head[:4] != b"\x7fELF":
        raise UpdaterError(f"binaire linux invalide (pas un ELF): {path}")
    if head[4] != 2 or head[5] != 1:
        raise UpdaterError(f"binaire {key} attendu en ELF 64-bit little-endian: {path}")
    machine = int.from_bytes(head[18:20], "little")
    if machine != expected:
        raise UpdaterError(
            f"mauvaise architecture pour {key}: e_machine={machine}, attendu {expected} ({path})"
        )


class UpdaterError(Exception):
    pass


def platform_key() -> str:
    machine = platform.machine().lower()
    if sys.platform.startswith("win"):
        return "windows_amd64"
    if sys.platform.startswith("linux"):
        if machine in ("aarch64", "arm64"):
            return "linux_arm64"
        return "linux_amd64"
    raise UpdaterError(f"plateforme non supportee: {sys.platform} {machine}")


def binary_name() -> str:
    return "elementum.exe" if sys.platform.startswith("win") else "elementum"


def binary_url(key: str) -> str:
    if key not in PLATFORM_DIRS:
        raise UpdaterError(f"plateforme inconnue: {key}")
    name = "elementum.exe" if key.startswith("windows") else "elementum"
    return f"{RAW_BASE}/{PLATFORM_DIRS[key]}/{name}"


def remote_version(session: requests.Session | None = None, timeout: float = 10.0) -> str:
    sess = session or requests.Session()
    try:
        resp = sess.get(COMMITS_API, timeout=timeout, headers={"Accept": "application/vnd.github+json"})
    except requests.RequestException as exc:
        raise UpdaterError(f"impossible de contacter l'API GitHub: {exc}") from exc
    if resp.status_code >= 400:
        raise UpdaterError(f"API GitHub: HTTP {resp.status_code}")
    try:
        return resp.json()["sha"][:12]
    except (ValueError, KeyError, TypeError) as exc:
        raise UpdaterError("reponse GitHub inattendue") from exc


def download_release(
    key: str,
    dest_dir: Path,
    session: requests.Session | None = None,
    timeout: float = 120.0,
) -> tuple[str, str]:
    """Telecharge le binaire Elementum pour la plateforme donnee.

    Retourne (chemin du binaire installe, version distante).
    Utilise par l'updater au lancement et par les scripts de build.
    """
    sess = session or requests.Session()
    version = remote_version(sess, timeout=min(timeout, 30.0))
    url = binary_url(key)
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest = dest_dir / binary_name()
    log.info("telechargement d'Elementum %s (%s) depuis %s", version, key, url)
    try:
        resp = sess.get(url, stream=True, timeout=timeout)
    except requests.RequestException as exc:
        raise UpdaterError(f"telechargement echoue: {exc}") from exc
    if resp.status_code >= 400:
        raise UpdaterError(f"telechargement: HTTP {resp.status_code}")
    with tempfile.NamedTemporaryFile(delete=False) as tmp:
        for chunk in resp.iter_content(chunk_size=1 << 20):
            tmp.write(chunk)
        tmp_path = Path(tmp.name)
    try:
        os.replace(tmp_path, dest)
    finally:
        if tmp_path.exists():
            tmp_path.unlink()
    if not sys.platform.startswith("win"):
        dest.chmod(0o755)
    validate_binary(dest, key)
    return str(dest), version


def ensure_elementum(
    install_dir: Path,
    session: requests.Session | None = None,
    force: bool = False,
    timeout: float = 120.0,
) -> str:
    """Retourne le chemin du binaire elementum, en l'installant/maj si besoin."""
    install_dir.mkdir(parents=True, exist_ok=True)
    binary = install_dir / binary_name()
    stamp = install_dir / "elementum.version"
    sess = session or requests.Session()

    version = remote_version(sess, timeout=min(timeout, 30.0))

    if binary.exists() and not force:
        try:
            if stamp.read_text(encoding="utf-8").strip() == version:
                return str(binary)
        except OSError:
            pass

    path, version = download_release(platform_key(), install_dir, sess, timeout)
    stamp.write_text(version, encoding="utf-8")
    return path


def read_installed_version(install_dir: Path) -> str | None:
    try:
        return (install_dir / "elementum.version").read_text(encoding="utf-8").strip() or None
    except OSError:
        return None
