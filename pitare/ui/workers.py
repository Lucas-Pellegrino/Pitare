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
