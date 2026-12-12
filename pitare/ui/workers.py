"""Annulation coopérative des QThread : JAMAIS de terminate().

Un QThread détruit ou terminé de force pendant qu'il tourne dans un appel
HTTP provoque 'QThread: Destroyed while thread is still running' → abort natif
du process. Pattern : poser `cancelled`, déconnecter les signaux, garder la
référence dans un graveyard jusqu'à la fin réelle du thread.
"""

from __future__ import annotations

from PySide6.QtCore import QThread, Signal

_SIGNALS = ("done", "failed", "progress", "partial")


class PollWorker(QThread):
    """Petite tâche réseau en arrière-plan (health, poll playback, status...).

    Évite d'appeler le daemon (timeout 30 s) directement dans le thread GUI.
    """

    done = Signal(object)
    failed = Signal(str)

    def __init__(self, fn, parent=None) -> None:
        super().__init__(parent)
        self._fn = fn
        self.cancelled = False

    def run(self) -> None:
        try:
            result = self._fn()
        except Exception as exc:
            if not self.cancelled:
                self.failed.emit(str(exc))
            return
        if not self.cancelled:
            self.done.emit(result)


def cancel_worker(worker, graveyard: list, wait_ms: int = 0) -> None:
    """Annule un worker proprement : flag + déconnexion + ref gardée dans le graveyard.

    NON BLOQUANT par défaut (wait_ms=0) : un wait() ici s'exécute sur le thread
    GUI et gèle l'UI (une recherche de streams peut tourner 180 s -> l'ancien
    wait(5000) bloquait 5 s à chaque back()/changement de fiche). Les chemins de
    teardown passent wait_ms borné ou drain_graveyards() pour garder la garantie
    « jamais de QThread détruit en vol » à la sortie du process.
    """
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
    if wait_ms:
        wait = getattr(worker, "wait", None)
        if wait is not None:
            wait(wait_ms)


def drain_graveyards(owners, timeout_ms: int = 2000) -> None:
    """Teardown : attend (borné, deadline global) la fin réelle de tous les workers
    annulés des `owners` (objets avec un attribut `_graveyard`), pour ne jamais
    détruire de QThread en cours d'exécution à la fermeture du process."""
    import time

    deadline = time.monotonic() + timeout_ms / 1000.0
    for owner in owners:
        graveyard = getattr(owner, "_graveyard", None)
        if not graveyard:
            continue
        for w in list(graveyard):
            remaining_ms = int(max(0.0, deadline - time.monotonic()) * 1000)
            w.wait(remaining_ms)


def drop_from_graveyard(graveyard: list, worker) -> None:
    """Lâche la référence d'un worker terminé (slot sur finished)."""
    try:
        graveyard.remove(worker)
    except ValueError:
        pass


def bind_worker(owner, attr: str, worker) -> None:
    """Stocke le worker dans owner.attr et ne libère la ref qu'au 'finished' REEL.

    Mettre l'attribut à None dans le slot 'done' lâche la ref alors que le
    thread Qt n'est pas encore terminé -> 'QThread: Destroyed while running'.
    """
    setattr(owner, attr, worker)
    worker.finished.connect(lambda w=worker: _clear_attr(owner, attr, w))


def _clear_attr(owner, attr: str, worker) -> None:
    if getattr(owner, attr, None) is worker:
        setattr(owner, attr, None)
