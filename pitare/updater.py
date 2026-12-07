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
import shutil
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


def _github_headers() -> dict:
    headers = {"Accept": "application/vnd.github+json"}
    token = os.environ.get("GITHUB_TOKEN")
    if token:
        headers["Authorization"] = f"Bearer {token}"
    return headers


def remote_version(session: requests.Session | None = None, timeout: float = 10.0) -> str:
    sess = session or requests.Session()
    try:
        resp = sess.get(COMMITS_API, timeout=timeout, headers=_github_headers())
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
    try:
        version = remote_version(sess, timeout=min(timeout, 30.0))
    except UpdaterError:
        version = "unknown"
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
    if version == "unknown":
        version = resp.headers.get("Last-Modified", "unknown")
    with tempfile.NamedTemporaryFile(delete=False) as tmp:
        for chunk in resp.iter_content(chunk_size=1 << 20):
            tmp.write(chunk)
        tmp_path = Path(tmp.name)
    try:
        shutil.move(str(tmp_path), dest)
    finally:
        if tmp_path.exists():
            tmp_path.unlink()
    if not sys.platform.startswith("win"):
        dest.chmod(0o755)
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
