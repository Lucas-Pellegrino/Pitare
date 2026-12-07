"""Mise a jour automatique du daemon Elementum au lancement.

Interroge l'API GitHub des releases officielles (elgatito/elementum-binaries),
telecharge le binaire adapte a la plateforme (linux arm64 pour RPi5, linux amd64,
windows amd64) s'il est absent ou plus ancien, l'installe dans un repertoire gere
par l'application, puis laisse le DaemonManager le lancer.
"""

from __future__ import annotations

import json
import logging
import os
import platform
import sys
import tempfile
import zipfile
from pathlib import Path

import requests

log = logging.getLogger(__name__)

RELEASES_API = "https://api.github.com/repos/elgatito/elementum-binaries/releases/latest"

ASSET_HINTS = {
    "linux_arm64": [("linux",), ("arm64", "aarch64")],
    "linux_amd64": [("linux",), ("amd64", "x86_64", "x64")],
    "windows_amd64": [("windows", "win"), ("amd64", "x86_64", "x64")],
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


def pick_asset(assets: list[dict], key: str) -> dict | None:
    hints = ASSET_HINTS.get(key)
    if not hints:
        return None
    best, best_score = None, float("-inf")
    for asset in assets:
        name = asset.get("name", "").lower()
        if all(any(h in name for h in group) for group in hints):
            score = len(name)
            if name.endswith((".zip", ".tar.gz", ".tgz")):
                score -= 1000
            if score > best_score:
                best, best_score = asset, score
    return best


def latest_release(session: requests.Session | None = None, timeout: float = 10.0) -> dict:
    sess = session or requests.Session()
    try:
        resp = sess.get(RELEASES_API, timeout=timeout, headers={"Accept": "application/vnd.github+json"})
    except requests.RequestException as exc:
        raise UpdaterError(f"impossible de contacter l'API GitHub: {exc}") from exc
    if resp.status_code >= 400:
        raise UpdaterError(f"API GitHub: HTTP {resp.status_code}")
    try:
        return resp.json()
    except ValueError as exc:
        raise UpdaterError("reponse GitHub non JSON") from exc


def _download_binary(asset: dict, dest: Path, session: requests.Session, timeout: float) -> None:
    url = asset.get("browser_download_url")
    if not url:
        raise UpdaterError("asset sans URL de telechargement")
    try:
        resp = session.get(url, stream=True, timeout=timeout)
    except requests.RequestException as exc:
        raise UpdaterError(f"telechargement echoue: {exc}") from exc
    if resp.status_code >= 400:
        raise UpdaterError(f"telechargement: HTTP {resp.status_code}")
    with tempfile.NamedTemporaryFile(delete=False) as tmp:
        for chunk in resp.iter_content(chunk_size=1 << 20):
            tmp.write(chunk)
        tmp_path = Path(tmp.name)
    try:
        if zipfile.is_zipfile(tmp_path):
            with zipfile.ZipFile(tmp_path) as zf:
                members = [m for m in zf.namelist() if "elementum" in m.lower() and not m.endswith("/")]
                if not members:
                    raise UpdaterError("archive sans binaire elementum")
                with zf.open(members[0]) as src, open(dest, "wb") as out:
                    out.write(src.read())
        else:
            os.replace(tmp_path, dest)
            tmp_path = None
    finally:
        if tmp_path is not None and tmp_path.exists():
            tmp_path.unlink()


def download_release(
    key: str,
    dest_dir: Path,
    session: requests.Session | None = None,
    timeout: float = 60.0,
) -> tuple[str, str]:
    """Telecharge la derniere release pour la plateforme donnee.

    Retourne (chemin du binaire installe, tag de la release).
    Utilise aussi bien par l'updater au lancement que par les scripts de build.
    """
    sess = session or requests.Session()
    release = latest_release(sess, timeout=timeout)
    tag = release.get("tag_name", "")
    if not tag:
        raise UpdaterError("release sans tag")
    asset = pick_asset(release.get("assets", []), key)
    if asset is None:
        raise UpdaterError(f"aucun asset pour la plateforme {key} dans {tag}")
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest = dest_dir / binary_name()
    log.info("telechargement d'Elementum %s (%s) depuis %s", tag, key, asset.get("name"))
    _download_binary(asset, dest, sess, timeout)
    if not sys.platform.startswith("win"):
        dest.chmod(0o755)
    return str(dest), tag


def ensure_elementum(
    install_dir: Path,
    session: requests.Session | None = None,
    force: bool = False,
    timeout: float = 30.0,
) -> str:
    """Retourne le chemin du binaire elementum, en l'installant/maj si besoin."""
    install_dir.mkdir(parents=True, exist_ok=True)
    binary = install_dir / binary_name()
    stamp = install_dir / "elementum.version"
    sess = session or requests.Session()

    release = latest_release(sess, timeout=timeout)
    tag = release.get("tag_name", "")
    if not tag:
        raise UpdaterError("release sans tag")

    if binary.exists() and not force:
        try:
            if stamp.read_text(encoding="utf-8").strip() == tag:
                return str(binary)
        except OSError:
            pass

    path, tag = download_release(platform_key(), install_dir, sess, timeout)
    stamp.write_text(tag, encoding="utf-8")
    return path


def read_installed_version(install_dir: Path) -> str | None:
    try:
        return (install_dir / "elementum.version").read_text(encoding="utf-8").strip() or None
    except OSError:
        return None
