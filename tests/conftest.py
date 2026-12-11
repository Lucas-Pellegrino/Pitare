"""Fixtures globales : aucun appel réseau de sous-titres pendant les tests."""

import pytest


@pytest.fixture(autouse=True)
def _no_subtitle_network(monkeypatch):
    monkeypatch.setattr("pitare.ui.main_window.download_subtitle", lambda *a, **k: None)
