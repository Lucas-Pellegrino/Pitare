"""Tests offscreen de l'écran d'accueil de l'onglet Recherche (SearchTab.home)."""


import os

import pytest
from PySide6.QtWidgets import QApplication

from pitare.daemon.client import TorrentResult
from pitare.i18n import tr
from pitare.ui.search_tab import SearchTab


@pytest.fixture(scope="module")
def app():
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
    application = QApplication.instance() or QApplication([])
    os.environ.pop("QT_QPA_PLATFORM", None)
    yield application
    application.quit()


class FakeClient:
    def list(self, kind, name, genre=None, page=1):
        return [
            TorrentResult(title=f"{kind} {i}", uri=f"magnet:?xt={kind}{i}", media_type=kind, extra={"year": 2026})
            for i in range(3)
        ]

    def search(self, query, media_type=None):
        return []

    def search_torrents(self, query, progress_cb=None, streams_cb=None):
        return []


class FakeLibrary:
    """Library factice avec la même surface que Library pour la home."""

    def __init__(self):
        self.data = {
            "history": {
                "magnet:?xt=9": {"title": "Film test", "progress": 0.4, "last_played": 100},
                "magnet:?xt=8": {"title": "Serie test", "progress": 0.8, "last_played": 200},
                "magnet:?xt=7": {"title": "Non commence", "progress": 0.0, "last_played": 300},
                "magnet:?xt=6": {"title": "Film fini", "progress": 1.0, "last_played": 400},
            }
        }

    def resumable_entries(self):
        out = [{"uri": u, **e} for u, e in self.data["history"].items()
               if 0.02 < float(e.get("progress") or 0) < 0.98]
        out.sort(key=lambda e: e.get("last_played") or 0, reverse=True)
        return out


def test_home_visible_at_start(app):
    tab = SearchTab(FakeClient(), FakeLibrary())
    tab.show()
    assert not tab._searched
    assert tab.home.isVisibleTo(tab)
    tab.stop()
    tab.close()


def test_run_search_hides_home(app):
    tab = SearchTab(FakeClient(), FakeLibrary())
    tab.show()
    tab.run_search("dune")
    assert tab._searched
    assert not tab.home.isVisibleTo(tab)
    tab.stop()
    tab.close()


def test_trend_click_emits_open_media(app):
    tab = SearchTab(FakeClient(), FakeLibrary())
    tab._on_trends_done([TorrentResult(title="Dune", uri="magnet:?xt=1", media_type="movie")])
    assert tab.trend_grid.count() == 1
    assert tab.trend_grid.isVisibleTo(tab.home)
    got = []
    tab.open_media.connect(lambda r: got.append(r))
    tab.trend_grid.setCurrentRow(0)
    tab._on_trend_clicked()
    assert got and got[0].title == "Dune"
    tab.close()


def test_resume_click_emits_play(app):
    tab = SearchTab(FakeClient(), FakeLibrary())
    tab._load_resume()
    assert tab.resume_list.count() == 2  # 0% et 100% exclus
    assert tab.resume_list.item(0).text().startswith("Serie test")  # tri last_played desc
    got = []
    tab.play_requested.connect(lambda r: got.append(r))
    tab.resume_list.setCurrentRow(0)
    tab._on_resume_clicked()
    assert got and got[0].uri == "magnet:?xt=8"
    tab.close()


def test_chip_launches_search(app, monkeypatch):
    tab = SearchTab(FakeClient(), FakeLibrary())
    calls = []
    monkeypatch.setattr(tab, "run_search", lambda q, local=None: calls.append(q))
    tab._chip_buttons[0].click()
    assert calls == [tr("home.query.movies2026")]
    tab.close()


def test_resume_hero_visible_and_click_plays(app):
    """Home : le hero « Reprendre » est visible si une lecture est en cours ; clic -> lecture."""
    tab = SearchTab(FakeClient(), FakeLibrary())
    tab._load_resume()
    assert tab.resume_hero.isVisibleTo(tab)
    assert "Serie test" in tab.resume_hero.title_label.text()  # la plus récente
    got = []
    tab.play_requested.connect(got.append)
    tab._on_resume_hero_clicked()
    assert got and got[0].uri == "magnet:?xt=8"
    tab.close()


def test_resume_hero_hidden_when_nothing_resumable(app):
    class EmptyLib:
        data = {"history": {}}

        def resumable_entries(self):
            return []

    tab = SearchTab(FakeClient(), EmptyLib())
    tab._load_resume()
    assert not tab.resume_hero.isVisibleTo(tab)
    tab.close()


def test_trend_grid_dynamic_only_in_grid_mode(app):
    """Grille home (2026-12-13) : cards dynamiques seulement en mode grille, CARD_SIZE en carrousel."""
    from PySide6.QtTest import QTest

    from pitare.ui.thumbnails import CARD_SIZE

    tab = SearchTab(FakeClient(), FakeLibrary())
    tab.resize(1400, 800)
    tab.show()
    QTest.qWait(50)
    g = tab.trend_grid
    assert g.card_size() == CARD_SIZE  # carrousel par défaut
    tab._grid_mode["home_trends"] = True
    tab._apply_grid_flow("home_trends")
    QTest.qWait(50)
    app.processEvents()
    assert g.card_size() == g.iconSize() and g.card_size().width() > 200
    tab._grid_mode["home_trends"] = False
    tab._apply_grid_flow("home_trends")
    assert g.card_size() == CARD_SIZE
    tab.close()


def test_run_search_records_recent(app, tmp_path, monkeypatch):
    """run_search enregistre la requête dans settings.recent_searches (mémoire + disque)."""
    from pitare.config import Settings, load_settings
    monkeypatch.setattr("pitare.ui.search_tab.default_config_dir", lambda: tmp_path)
    settings = Settings()
    tab = SearchTab(FakeClient(), FakeLibrary(), settings=settings)
    tab.run_search("dune")
    assert settings.recent_searches == ["dune"]
    assert load_settings(tmp_path / "settings.json").recent_searches == ["dune"]
    tab.run_search("dune")  # dédup
    tab.run_search("matrix")
    assert settings.recent_searches == ["matrix", "dune"]
    tab.stop()
    tab.close()


def test_home_recent_search_chips(app):
    """Accueil : chips des recherches récentes (settings.recent_searches) avant les suggestions."""
    from pitare.config import Settings
    settings = Settings(recent_searches=["dune", "matrix"])
    tab = SearchTab(FakeClient(), FakeLibrary(), settings=settings)
    tab.show()
    labels = [b.text() for b in tab._recent_chip_buttons]
    assert labels == ["dune", "matrix"]
    tab.close()


def test_home_recent_chip_click_runs_search(app, monkeypatch):
    from pitare.config import Settings
    settings = Settings(recent_searches=["dune"])
    tab = SearchTab(FakeClient(), FakeLibrary(), settings=settings)
    tab.show()
    calls = []
    monkeypatch.setattr(tab, "run_search", lambda q, local=None: calls.append(q))
    tab._recent_chip_buttons[0].click()
    assert calls == ["dune"]
    tab.close()


def test_query_label_shows_active_query(app):
    """Après une recherche, la requête active est affichée en haut de l'onglet."""
    tab = SearchTab(FakeClient(), FakeLibrary())
    tab.show()
    assert not tab.query_label.isVisibleTo(tab)  # pas de recherche -> caché
    tab.run_search("big buck bunny")
    assert tab.query_label.isVisibleTo(tab)
    assert "big buck bunny" in tab.query_label.text()
    tab.stop()
    tab.close()
