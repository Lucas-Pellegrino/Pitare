"""Tests offscreen de la grille de résultats torrents de l'onglet recherche
(mêmes patterns que la fiche détail : lots A/B/C)."""

import os

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

from pitare.daemon.client import ElementumClient, TorrentResult
from pitare.ui.search_tab import SearchTab


@pytest.fixture(scope="module")
def app():
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
    application = QApplication.instance() or QApplication([])
    os.environ.pop("QT_QPA_PLATFORM", None)
    yield application
    application.quit()


@pytest.fixture(autouse=True)
def _no_anime_network(monkeypatch):
    import pitare.ui.search_tab as st
    monkeypatch.setattr(st, "search_anime", lambda *a, **k: [])


def _tab(tmp_path, monkeypatch):
    import pitare.ui.search_tab as st
    monkeypatch.setattr(st, "default_config_dir", lambda: tmp_path)
    monkeypatch.setattr("pitare.config.default_config_dir", lambda: tmp_path)
    return SearchTab(ElementumClient())


def _results():
    return [
        TorrentResult(title="Ranma 1/2 S01E34 1080p", uri="magnet:?xt=1", quality="1080p", size=1500 * 1024**2, seeders=120, source="LimeTorrents"),
        TorrentResult(title="Ranma 1/2 S01E34 720p", uri="magnet:?xt=2", quality="720p", size=700 * 1024**2, seeders=30, source="RuTor"),
        TorrentResult(title="Autre E34 1080p", uri="magnet:?xt=3", quality="1080p", size=3 * 1024**3, seeders=5, source="LimeTorrents"),
    ]


def test_raw_grid_chips_dots_recommended_no_actions_column(app, tmp_path, monkeypatch):
    """Lots A+B : chip qualité, pastille seeders, ligne recommandée — plus de colonne actions
    (2026-12-16) : les actions passent par le clic droit."""
    tab = _tab(tmp_path, monkeypatch)
    tab.results = _results()
    tab._render()
    assert tab.table.columnCount() == 5  # 5 colonnes métier, plus d'actions
    # 2026-12-16 : qualité en texte simple dans l'item, sans pastille cellWidget
    assert tab.table.item(0, 1).text() == "1080p"
    assert tab.table.cellWidget(0, 1) is None
    from PySide6.QtGui import QColor
    from pitare.ui.tokens import tokens as _tokens
    d = tab.table.item(0, 3)
    assert d.foreground().color() == QColor(_tokens("dark")["ok"]) and d.font().bold()
    ratio = 120 / (1500 * 1024**2 / 1024**3)
    assert f"{ratio:.1f}" in d.toolTip()
    assert tab.table.item(0, 0).data(Qt.ItemDataRole.UserRole + 1) == "true"  # recommandée (page 0, tri pertinence)
    assert tab.table.item(1, 0).data(Qt.ItemDataRole.UserRole + 1) != "true"
    # clic droit couvre play/queue
    menu = tab._build_raw_context_menu(tab.results[0])
    datas = [a.data() for a in menu.actions() if a.data() is not None]
    assert "play" in datas and "queue" in datas
    tab.close()
    tab.deleteLater()


def test_raw_context_menu_enriched_and_exclude(app, tmp_path, monkeypatch):
    """Lot B : menu contextuel 6 actions + exclusion persistée qui filtre immédiatement."""
    tab = _tab(tmp_path, monkeypatch)
    tab.results = _results()
    tab._render()
    menu = tab._build_raw_context_menu(tab.results[1])
    datas = [a.data() for a in menu.actions() if a.data() is not None]
    assert datas == ["play", "queue", "magnet", "title", "page", "exclude"]
    tab._excluded_sources = {"RuTor"}
    assert [r.uri for r in tab._sorted()] == ["magnet:?xt=1", "magnet:?xt=3"]
    tab.close()
    tab.deleteLater()


def test_raw_include_text_filter(app, tmp_path, monkeypatch):
    """Lot B : champ « Filtrer… » (inclusion) combiné à l'exclusion existante."""
    tab = _tab(tmp_path, monkeypatch)
    tab.results = _results()
    tab.incl_edit.setText("ranma")
    tab._render()
    assert [r.uri for r in tab._sorted()] == ["magnet:?xt=1", "magnet:?xt=2"]
    tab.close()
    tab.deleteLater()


def test_raw_columns_hideable_and_persisted(app, tmp_path, monkeypatch):
    """Lot C : colonnes masquables via menu en-tête, persistées (search_columns)."""
    from pitare.config import load_settings
    tab = _tab(tmp_path, monkeypatch)
    tab.results = _results()
    tab._render()
    assert not tab.table.isColumnHidden(2)  # Taille visible par défaut
    menu = tab._build_raw_header_menu()
    acts = {a.data(): a for a in menu.actions() if a.data() is not None}
    assert set(acts) == {0, 1, 2, 3, 4}  # plus de colonne actions (5) depuis 2026-12-16
    acts[2].setChecked(False)  # décoche "Taille"
    tab._apply_raw_header_menu(menu)
    assert tab.table.isColumnHidden(2)
    cols = load_settings(tmp_path / "settings.json").search_columns
    assert "size" not in cols and "title" in cols
    tab.close()
    tab.deleteLater()
