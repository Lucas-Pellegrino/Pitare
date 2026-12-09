"""Politique de providers appliquee au demarrage : desactive les providers
bloques par defaut (voir blocked_providers.json). Idempotent : on ne touche
qu'aux providers actuellement actifs.
"""

from __future__ import annotations

import logging
from importlib import resources

from ..daemon.client import DaemonError, ElementumClient

log = logging.getLogger(__name__)


def load_blocked_providers() -> list[dict]:
    import json

    ref = resources.files("pitare.providers").joinpath("blocked_providers.json")
    try:
        return json.loads(ref.read_text(encoding="utf-8")).get("providers", [])
    except Exception:
        return []


def apply_provider_policy(client: ElementumClient) -> list[str]:
    """Desactive les providers bloques. Retourne les ids desactives."""
    blocked = {p.get("id") for p in load_blocked_providers() if p.get("id")}
    if not blocked:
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
    return disabled
