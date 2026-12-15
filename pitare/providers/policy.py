"""Politique de providers appliquee au demarrage : desactive les providers
bloques par defaut (voir blocked_providers.json). Idempotent : on ne touche
qu'aux providers actuellement actifs.
"""

from __future__ import annotations

import logging
from importlib import resources

from ..daemon.client import DaemonError, ElementumClient

log = logging.getLogger(__name__)


def load_blocked_providers(kind: str | None = None) -> list[dict]:
    """Providers bloqués. kind='junk' : désactivés statiquement (contenu hors sujet).
    kind='network' : NON désactivés statiquement — ils le sont par le compteur
    d'échecs mesuré (seuil), donc réactivables sous VPN."""
    import json

    ref = resources.files("pitare.providers").joinpath("blocked_providers.json")
    try:
        providers = json.loads(ref.read_text(encoding="utf-8")).get("providers", [])
    except Exception:
        return []
    if kind is None:
        return providers
    return [p for p in providers if p.get("kind", "network") == kind]


# Auto-désactivation : un provider qui échoue FAIL_THRESHOLD fois de suite
# (statuts 'timeout'/'error' du patch 0009) est désactivé au prochain démarrage.
FAIL_THRESHOLD = 3


def _failures_path():
    from ..config import default_config_dir

    return default_config_dir() / "provider_failures.json"


def load_provider_failures() -> dict:
    import json

    try:
        data = json.loads(_failures_path().read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _save_provider_failures(data: dict) -> None:
    import json

    try:
        path = _failures_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(data), encoding="utf-8")
    except Exception as exc:
        log.warning("provider failures: %s", exc)


def record_provider_failure(pid: str, status: str) -> int:
    """Enregistre le statut d'un provider (événements provider_result, patch 0009) :
    'ok' remet le compteur à zéro, 'timeout'/'error' l'incrémente et persiste.
    Retourne le compteur courant."""
    if not pid:
        return 0
    data = load_provider_failures()
    if status == "ok":
        data.pop(pid, None)
        count = 0
    else:
        count = int(data.get(pid, 0)) + 1
        data[pid] = count
    _save_provider_failures(data)
    return count


def reset_provider_failures() -> None:
    """Remet tous les compteurs d'échec à zéro (bouton 'réinitialiser' des réglages)."""
    _save_provider_failures({})


def apply_provider_policy(client: ElementumClient) -> list[str]:
    """Desactive les providers bloques. Retourne les ids desactives."""
    # Seuls les providers 'junk' sont désactivés statiquement au démarrage.
    # Les 'network' (blocage FAI) suivent le compteur d'échecs mesuré : sous VPN
    # ils répondent, le compteur retombe à 0 et ils restent actifs.
    blocked = {p.get("id") for p in load_blocked_providers(kind="junk") if p.get("id")}
    if not blocked and not load_provider_failures():
        return []
    disabled: list[str] = []
    try:
        providers = client.list_providers()
    except DaemonError as exc:
        log.warning("policy providers: daemon injoignable (%s)", exc)
        return disabled
    for p in providers:
        pid = p.get("id")
        if pid in blocked and p.get("enabled"):
            try:
                client.set_provider_enabled(pid, False)
                disabled.append(pid)
                log.info("provider bloque desactive: %s", pid)
            except DaemonError as exc:
                log.warning("impossible de desactiver le provider %s: %s", pid, exc)
    # auto-désactivation : provider en échec récurrent (>= FAIL_THRESHOLD timeouts)
    failures = load_provider_failures()
    for p in providers:
        pid = p.get("id")
        if not pid or not p.get("enabled"):
            continue
        if int(failures.get(pid, 0)) >= FAIL_THRESHOLD:
            try:
                client.set_provider_enabled(pid, False)
                disabled.append(pid)
                data = load_provider_failures()
                data.pop(pid, None)
                _save_provider_failures(data)
                log.info("provider %s desactive apres %d echecs", pid, FAIL_THRESHOLD)
            except DaemonError as exc:
                log.warning("impossible de desactiver le provider %s: %s", pid, exc)
    return disabled
