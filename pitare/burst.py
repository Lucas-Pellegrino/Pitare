"""Installation/mise a jour automatique de script.elementum.burst (providers tiers).

La liste des providers n'est JAMAIS hebergee dans ce depot : elle est lue a la
volee depuis le providers.json embarque dans le zip officiel de Burst, puis
poussee vers le daemon via son API. L'activation de providers tiers reste sous
la responsabilite de l'utilisateur (avertissement affiche dans l'UI).
"""

from __future__ import annotations

import io
import json
import logging
import os
import zipfile
from pathlib import Path

import requests

def _github_headers() -> dict:
    import os

    headers = {"Accept": "application/vnd.github+json"}
    token = os.environ.get("GITHUB_TOKEN")
    if token:
        headers["Authorization"] = f"Bearer {token}"
    return headers

log = logging.getLogger(__name__)

BURST_REPO = "elgatito/script.elementum.burst"
RELEASES_API = f"https://api.github.com/repos/{BURST_REPO}/releases/latest"


class BurstError(Exception):
    pass


def latest_release(session: requests.Session | None = None, timeout: float = 15.0) -> dict:
    sess = session or requests.Session()
    try:
        resp = sess.get(RELEASES_API, timeout=timeout, headers=_github_headers())
    except requests.RequestException as exc:
        raise BurstError(f"API GitHub injoignable: {exc}") from exc
    if resp.status_code >= 400:
        raise BurstError(f"API GitHub: HTTP {resp.status_code}")
    return resp.json()


def pick_zip_asset(release: dict) -> dict:
    for asset in release.get("assets", []):
        name = asset.get("name", "").lower()
        if name.startswith("script.elementum.burst") and name.endswith(".zip"):
            return asset
    raise BurstError("aucun zip script.elementum.burst dans la release")


def download_burst(dest_dir: Path, session: requests.Session | None = None, timeout: float = 120.0) -> tuple[Path, str]:
    """Telecharge et extrait le dernier Burst. Retourne (dossier extrait, tag)."""
    release = latest_release(session, timeout)
    tag = release.get("tag_name", "")
    asset = pick_zip_asset(release)
    sess = session or requests.Session()
    try:
        resp = sess.get(asset["browser_download_url"], stream=True, timeout=timeout)
    except requests.RequestException as exc:
        raise BurstError(f"telechargement echoue: {exc}") from exc
    if resp.status_code >= 400:
        raise BurstError(f"telechargement: HTTP {resp.status_code}")
    try:
        zf = zipfile.ZipFile(io.BytesIO(resp.content))
    except zipfile.BadZipFile as exc:
        raise BurstError("asset recu n'est pas un zip valide") from exc
    dest_dir.mkdir(parents=True, exist_ok=True)
    zf.extractall(dest_dir)
    return dest_dir, tag


def read_providers_from(dest_dir: Path) -> list[dict]:
    """Lit providers.json depuis le zip extrait (jamais stocke dans le repo).

    Formats acceptes : liste de providers, {"providers": [...]}, ou dict
    indexe par id de provider (format actuel de Burst : {"yts": {...}, ...}).
    """
    candidates = list(dest_dir.rglob("providers.json"))
    if not candidates:
        raise BurstError("providers.json introuvable dans le zip Burst")
    data = json.loads(candidates[0].read_text(encoding="utf-8"))
    if isinstance(data, list):
        providers = data
    elif isinstance(data, dict):
        if isinstance(data.get("providers"), (list, dict)):
            data = data["providers"]
        if isinstance(data, dict):
            providers = [{**v, "id": pid} if isinstance(v, dict) else {"id": pid} for pid, v in data.items()]
        else:
            providers = data
    else:
        raise BurstError("format providers.json inattendu")
    if not isinstance(providers, list):
        raise BurstError("format providers.json inattendu")
    return providers


def enable_all_providers(client, providers: list[dict], blocked_ids=None) -> dict:
    """Active chaque provider Burst via l'API du daemon, SAUF les ids bloqués
    (blocked_providers.json : hors sujet ou bloqués réseau). Retourne un récap."""
    blocked = set(blocked_ids or ())
    enabled, failed, skipped = [], [], []
    for p in providers:
        pid = p.get("id") or p.get("name")
        if not pid:
            continue
        if pid in blocked:
            skipped.append(pid)
            continue
        try:
            client.enable_provider(pid)
            enabled.append(pid)
        except Exception as exc:
            log.warning("activation provider %s echouee: %s", pid, exc)
            failed.append(pid)
    return {"enabled": enabled, "failed": failed, "skipped": skipped, "total": len(providers)}


def installed_version(dest_dir: Path) -> str | None:
    try:
        return (dest_dir / ".burst_version").read_text(encoding="utf-8").strip() or None
    except OSError:
        return None


def ensure_burst(dest_dir: Path, client=None, session: requests.Session | None = None) -> dict:
    """Installe ou met a jour Burst, active tous ses providers. Retourne un récap."""
    dest_dir, tag = download_burst(dest_dir, session)
    (dest_dir / ".burst_version").write_text(tag, encoding="utf-8")
    providers = read_providers_from(dest_dir)
    result = {"version": tag, "providers_count": len(providers)}
    if client is not None:
        from .providers.policy import apply_provider_policy, load_blocked_providers

        # Install : on ignore seulement les providers 'junk' (hors sujet). Les
        # 'network' sont activés : sous VPN ils répondent, sans VPN le compteur
        # d'échecs les désactive tout seul au seuil.
        blocked = {p.get("id") for p in load_blocked_providers(kind="junk") if p.get("id")}
        result["activation"] = enable_all_providers(client, providers, blocked_ids=blocked)
        # Réapplique la policy juste après l'activation : un provider bloqué encore
        # actif (install précédente) est re-désactivé immédiatement.
        try:
            result["blocked_disabled"] = apply_provider_policy(client)
        except Exception as exc:
            log.warning("reapply provider policy: %s", exc)
            result["blocked_disabled"] = []
    return result
