"""Annulation coopérative des QThread : JAMAIS de terminate().

Un QThread détruit ou terminé de force pendant qu'il tourne dans un appel
HTTP provoque 'QThread: Destroyed while thread is still running' → abort natif
du process. Pattern : poser `cancelled`, déconnecter les signaux, garder la
référence dans un graveyard jusqu'à la fin réelle du thread.
"""

from __future__ import annotations

_SIGNALS = ("done", "failed", "progress", "partial")


def cancel_worker(worker, graveyard: list) -> None:
    """Annule un worker proprement : flag + déconnexion + ref gardée + wait borné."""
    if worker is None:
        return
    worker.cancelled = True
    for name in _SIGNALS:
        sig = getattr(worker, name, None)
        if sig is None:
            continue
        try:
            sig.disconnect()
        except (TypeError, RuntimeError):
            pass
    graveyard.append(worker)
    finished = getattr(worker, "finished", None)
    if finished is not None:
        finished.connect(lambda w=worker: drop_from_graveyard(graveyard, w))
    wait = getattr(worker, "wait", None)
    if wait is not None:
        wait(5000)  # borné ; le thread a ses propres timeouts HTTP internes


def drop_from_graveyard(graveyard: list, worker) -> None:
    """Lâche la référence d'un worker terminé (slot sur finished)."""
    try:
        graveyard.remove(worker)
    except ValueError:
        pass
