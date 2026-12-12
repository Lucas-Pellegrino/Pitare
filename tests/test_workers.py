"""Annulation coopérative des workers : JAMAIS de wait() bloquant sur le thread
GUI (régression : l'ancien wait(5000) de cancel_worker gelait l'UI jusqu'à 5 s
à chaque back()/changement de fiche pendant une recherche de streams)."""

import os
import time

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from pitare.ui.workers import PollWorker, cancel_worker  # noqa: E402


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


def test_cancel_worker_returns_immediately_on_slow_worker(app):
    """cancel_worker ne bloque PAS le thread appelant, même si le worker met
    2 s à finir (avant le fix : wait(5000) -> ~2 s de gel ici, 5 s en prod)."""
    worker = PollWorker(lambda: (time.sleep(2.0), "ok")[1])
    worker.start()
    QTest.qWait(50)  # le worker est en vol
    graveyard = []
    t0 = time.monotonic()
    cancel_worker(worker, graveyard)
    elapsed = time.monotonic() - t0
    assert elapsed < 0.5
    assert worker.cancelled
    assert worker in graveyard
    worker.wait(3000)  # fin réelle pour le teardown propre du test
    QTest.qWait(50)
    assert graveyard == []  # finished -> drop_from_graveyard


def test_cancel_worker_disconnects_signals(app):
    """Après annulation, aucun signal du worker n'est livré (pas d'effet tardif)."""
    calls = []
    worker = PollWorker(lambda: (time.sleep(0.3), "ok")[1])
    worker.done.connect(lambda r: calls.append(r))
    worker.start()
    QTest.qWait(50)
    graveyard = []
    cancel_worker(worker, graveyard)
    worker.wait(2000)
    QTest.qWait(80)  # laisse passer une éventuelle émission en file
    assert calls == []


def test_drain_graveyards_waits_bounded(app):
    """Teardown : drain_graveyards attend la fin réelle (bornée) des workers annulés."""
    from pitare.ui.workers import drain_graveyards

    worker = PollWorker(lambda: (time.sleep(0.3), "ok")[1])
    worker.start()
    QTest.qWait(30)

    class Owner:
        pass

    owner = Owner()
    owner._graveyard = []
    cancel_worker(worker, owner._graveyard)
    drain_graveyards((owner,), timeout_ms=3000)
    assert not worker.isRunning()
    QTest.qWait(50)  # laisse l'event loop livrer le signal finished -> drop_from_graveyard
    assert owner._graveyard == []
