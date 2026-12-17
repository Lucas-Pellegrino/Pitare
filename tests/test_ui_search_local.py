"""Tests offscreen : la recherche globale prefere les entrees locales (bibliotheque)."""

import os
import time

import pytest
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from pitare.daemon.client import TorrentResult
from pitare.i18n import tr
from pitare.ui.search_tab import SearchTab


@pytest.fixture(scope="module")
def app():
    """Une seule QApplication pour tout le module (Qt offscreen)."""
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
    application = QApplication.instance() or QApplication([])
    os.environ.pop("QT_QPA_PLATFORM", None)
    yield application
    application.quit()


@pytest.fixture(autouse=True)
def _no_anime_network(monkeypatch):
    """La recherche unifiée part en threads : on neutralise le réseau."""
    import pitare.ui.search_tab as st



class FakeClient:
    base_url = "http://127.0.0.1:65220"

    def search(self, query, media_type=None):
        return []  # pas de resultat TMDB : seuls les locaux doivent apparaitre

    def search_torrents(self, query, progress_cb=None, streams_cb=None):
        return []


def _wait_idle(tab, timeout=5.0):
    deadline = time.monotonic() + timeout
    while tab._workers and time.monotonic() < deadline:
        for w in list(tab._workers.values()):
            if w.isRunning():
                w.wait(100)
        QTest.qWait(20)
    QTest.qWait(50)


def test_local_results_prepended_and_play_direct(app, tmp_path, monkeypatch):
    monkeypatch.setattr("pitare.ui.search_tab.default_config_dir", lambda: tmp_path)
    tab = SearchTab(FakeClient())
    tab.show()
    local = [TorrentResult(title="Film Local", uri="magnet:?x=1", media_type="torrent", extra={"local": True})]
    played = []
    tab.play_requested.connect(played.append)

    tab.run_search("film", local=local)
    _wait_idle(tab)

    assert len(tab._local_results) == 1
    assert tab._local_results[0].title == "Film Local"
    assert tab.sec_local.isVisibleTo(tab)
    assert tab.local_grid.count() == 1

    tab.local_grid.setCurrentRow(0)
    tab._on_open_local()
    assert len(played) == 1
    assert played[0].uri == "magnet:?x=1"
    tab.close()
    tab.deleteLater()


def test_identified_local_card_opens_media(app, tmp_path, monkeypatch):
    """Un résultat local rattaché à une œuvre (tmdb_id) ouvre la fiche,
    comme une carte du catalogue — pas de lecture directe."""
    from pitare.daemon.client import TorrentResult

    monkeypatch.setattr("pitare.ui.search_tab.default_config_dir", lambda: tmp_path)
    tab = SearchTab(FakeClient())
    result = TorrentResult(
        title="Série locale", uri="magnet:show", media_type="tv",
        extra={"local": True, "tmdb_id": 42, "work_key": "tmdb:tv:42"},
    )
    tab._local_results = [result]
    tab._render()
    opened, played = [], []
    tab.open_media.connect(opened.append)
    tab.play_requested.connect(played.append)
    tab.local_grid.setCurrentRow(0)
    tab._on_open_local()
    assert opened == [result]
    assert played == []
    tab.close()
    tab.deleteLater()


def test_no_local_results_keeps_tmdb_only(app, tmp_path, monkeypatch):
    monkeypatch.setattr("pitare.ui.search_tab.default_config_dir", lambda: tmp_path)
    tab = SearchTab(FakeClient())
    tab.show()
    tab.run_search("rien")
    _wait_idle(tab)
    assert tab.results == []
    assert tab.tmdb_results == []
    assert tab.local_grid.count() == 0
    assert tab.grid.count() == 0
    tab.close()
    tab.deleteLater()


def test_grids_single_click_open_media(app, tmp_path, monkeypatch):
    """m1 : simple clic sur une carte = ouvrir la fiche (coherent avec
    Catalogue/Anime qui utilisent clicked, plus double-clic)."""
    monkeypatch.setattr("pitare.ui.search_tab.default_config_dir", lambda: tmp_path)
    tab = SearchTab(FakeClient())
    tab.show()
    r_media = TorrentResult(title="Film", uri="", media_type="movie", extra={"tmdb_id": 1})
    r_local = TorrentResult(title="Local", uri="magnet:?l=1", media_type="torrent", extra={"local": True})
    tab.tmdb_results = [r_media]
    tab._local_results = [r_local]
    tab._render()
    opened, played = [], []
    tab.open_media.connect(opened.append)
    tab.play_requested.connect(played.append)

    tab.grid.setCurrentRow(0)
    tab.grid.clicked.emit(tab.grid.item(0))
    tab.local_grid.setCurrentRow(0)
    tab.local_grid.clicked.emit(tab.local_grid.item(0))

    assert opened == [r_media]
    assert played == [r_local]  # entree locale avec uri : lecture directe au simple clic
    tab.close()
    tab.deleteLater()


def test_section_headers_have_no_count(app, tmp_path, monkeypatch):
    """m3 : le compteur de resultats n'apparait qu'une fois (barre de resume),
    pas en double dans chaque header de section."""
    monkeypatch.setattr("pitare.ui.search_tab.default_config_dir", lambda: tmp_path)
    tab = SearchTab(FakeClient())
    tab.show()
    tab.tmdb_results = [TorrentResult(title="Film", uri="", media_type="movie", extra={"tmdb_id": 1})]
    tab.results = [TorrentResult(title="T", uri="magnet:?t", seeders=3)]
    tab._loading = False
    tab._render()
    assert "1" not in tab.sec_media_header.text()  # header = titre de section seul
    assert "resultat" not in tab.sec_raw_header.text().lower()
    assert "1" in tab.count_label.text()  # le resume global garde le compteur
    tab.close()
    tab.deleteLater()


def test_raw_filters_quality_and_seeders(app, tmp_path, monkeypatch):
    """Lot C : filtres client-side de la section Torrents (qualite + seeders min)."""
    monkeypatch.setattr("pitare.ui.search_tab.default_config_dir", lambda: tmp_path)
    tab = SearchTab(FakeClient())
    tab.show()
    tab.results = [
        TorrentResult(title="A", uri="u1", quality="1080p", seeders=50),
        TorrentResult(title="B", uri="u2", quality="720p", seeders=500),
        TorrentResult(title="C", uri="u3", quality="1080p", seeders=2),
    ]
    tab.quality_box.setCurrentText("1080p")
    tab.seeders_box.setValue(10)
    assert [r.title for r in tab._sorted()] == ["A"]
    tab.quality_box.setCurrentText(tab.quality_box.itemText(0))  # Tous
    tab.seeders_box.setValue(0)  # Tous
    assert [r.title for r in tab._sorted()] == ["A", "B", "C"]
    tab.seeders_box.setValue(100)
    assert [r.title for r in tab._sorted()] == ["B"]
    tab.close()
    tab.deleteLater()


def _make_raw(title, source="", size=0, seeders=0, quality=""):
    return TorrentResult(title=title, uri="magnet:?xt=urn:btih:" + title,
                         quality=quality, size=size, seeders=seeders, source=source)


def test_raw_filters_source_size_exclusions(app, tmp_path, monkeypatch):
    """R1 : filtres torrents — source (provider), taille min (Go), exclusions de mots dans le titre."""
    monkeypatch.setattr("pitare.ui.search_tab.default_config_dir", lambda: tmp_path)
    tab = SearchTab(FakeClient())
    tab.show()
    tab.results = [
        TorrentResult(title="Movie.2020.1080p.WEB-DL.x264", uri="m1", quality="1080p", size=2 * 1024 ** 3, seeders=50, source="YTS"),
        TorrentResult(title="Movie.2020.1080p.CAM.x264", uri="m2", quality="1080p", size=700 * 1024 ** 2, seeders=12, source="1337x"),
        TorrentResult(title="Movie.2020.720p.WEB-DL", uri="m3", quality="720p", size=900 * 1024 ** 2, seeders=30, source="YTS"),
    ]
    tab._render()  # peuple la combo source depuis les résultats
    assert len(tab._sorted()) == 3
    tab.excl_edit.setText("cam")          # exclusion insensible à la casse sur le titre
    assert sorted(r.title for r in tab._sorted()) == ["Movie.2020.1080p.WEB-DL.x264", "Movie.2020.720p.WEB-DL"]
    tab.size_min_filter.setValue(1)       # 1 Go min
    assert [r.title for r in tab._sorted()] == ["Movie.2020.1080p.WEB-DL.x264"]
    tab.excl_edit.setText("")
    tab.size_min_filter.setValue(0)
    tab.source_filter.setCurrentText("YTS")  # combo peuplée dynamiquement depuis les résultats
    assert sorted(r.title for r in tab._sorted()) == ["Movie.2020.1080p.WEB-DL.x264", "Movie.2020.720p.WEB-DL"]
    tab.close()
    tab.deleteLater()


def test_source_filter_combo_repopulated_from_results(app, tmp_path, monkeypatch):
    """La combo source vaut « Toutes » + sources triées ; la sélection est conservée
    si la source est toujours présente après un nouveau rendu."""
    monkeypatch.setattr("pitare.ui.search_tab.default_config_dir", lambda: tmp_path)
    tab = SearchTab(FakeClient())
    tab.show()
    tab.results = [_make_raw("A", source="YTS"), _make_raw("B", source="1337x"), _make_raw("C", source="")]
    tab._render()
    assert [tab.source_filter.itemText(i) for i in range(tab.source_filter.count())] == [tr("raw.filter.all"), "1337x", "YTS"]
    assert tab.source_filter.currentData() is None
    tab.source_filter.setCurrentText("YTS")
    assert tab.source_filter.currentData() == "YTS"
    # nouveau rendu avec d'autres sources : « Toutes » + sources triées, sélection conservée
    tab.results = [_make_raw("D", source="RARBG"), _make_raw("E", source="YTS")]
    tab._render()
    items = [tab.source_filter.itemText(i) for i in range(tab.source_filter.count())]
    assert items == [tr("raw.filter.all"), "RARBG", "YTS"]
    assert tab.source_filter.currentText() == "YTS"
    # si la source sélectionnée disparaît, retour à « Toutes »
    tab.results = [_make_raw("F", source="RARBG")]
    tab._render()
    assert tab.source_filter.currentData() is None
    tab.close()
    tab.deleteLater()


def test_excl_edit_debounced(app, tmp_path, monkeypatch):
    """Le filtre d'exclusion passe par un debounce 300 ms : pas de re-rendu à chaque frappe."""
    monkeypatch.setattr("pitare.ui.search_tab.default_config_dir", lambda: tmp_path)
    tab = SearchTab(FakeClient())
    tab.show()
    assert tab._raw_filter_timer.isSingleShot() and tab._raw_filter_timer.interval() == 300
    tab.results = [_make_raw("Movie.CAM.x264", source="YTS"), _make_raw("Movie.WEB-DL.x264", source="YTS")]
    tab._render()
    assert tab.table.rowCount() == 2
    tab.excl_edit.setText("cam")
    assert tab._raw_filter_timer.isActive()   # debounce armé
    assert tab.table.rowCount() == 2          # pas de re-rendu immédiat
    QTest.qWait(400)                           # le timer expire -> re-rendu
    assert not tab._raw_filter_timer.isActive()
    assert tab.table.rowCount() == 1
    tab.close()
    tab.deleteLater()


def test_search_tab_has_no_duplicate_input(app, tmp_path, monkeypatch):
    """A1 : l'onglet Recherche n'a plus son propre champ (la topbar globale suffit)."""
    monkeypatch.setattr("pitare.ui.search_tab.default_config_dir", lambda: tmp_path)
    tab = SearchTab(FakeClient())
    assert not hasattr(tab, "search_input")
    assert hasattr(tab, "current_query")
    tab.deleteLater()


def test_size_filter_uses_gib_like_displayed_unit(app, tmp_path, monkeypatch):
    """Task 12 : le filtre « taille min (Go) » compare en 1024**3 comme l'affichage
    format_size (GiB libellé « Go ») : 2 GiB passe un filtre « 2 Go », 1,5 GiB non."""
    monkeypatch.setattr("pitare.ui.search_tab.default_config_dir", lambda: tmp_path)
    tab = SearchTab(FakeClient())
    tab.show()
    tab.results = [
        _make_raw("Big", size=2 * 1024 ** 3),            # 2,0 GiB -> affiché « 2.0 Go »
        _make_raw("Edge", size=2_050_000_000),            # 2,05 Go décimaux = 1,91 GiB -> PAS ≥ 2 Go
        _make_raw("Mid", size=int(1.5 * 1024 ** 3)),      # 1,5 GiB -> « 1.5 Go »
        _make_raw("Small", size=500 * 1024 ** 2),        # 500 Mo
    ]
    tab.size_min_filter.setValue(2)  # 2 Go = 2 * 1024**3 octets
    assert [r.title for r in tab._sorted()] == ["Big"]  # Edge (2,05e9 < 2 GiB) exclu
    tab.size_min_filter.setValue(1)  # 1 Go = 1 GiB : Edge (1,91 GiB) passe aussi
    assert sorted(r.title for r in tab._sorted()) == ["Big", "Edge", "Mid"]
    tab.close()
    tab.deleteLater()


def test_raw_chips_appear_for_active_filters_and_reset(app, tmp_path, monkeypatch):
    """Task 12 : filtres torrents actifs (qualité + taille) -> 2 chips ; clic chip
    qualité -> remise à « Toutes » ; « Tout effacer » -> tout par défaut, chips cachés."""
    from PySide6.QtWidgets import QPushButton

    monkeypatch.setattr("pitare.ui.search_tab.default_config_dir", lambda: tmp_path)
    tab = SearchTab(FakeClient())
    tab.show()
    tab.results = [_make_raw("A", quality="1080p", size=2 * 1024 ** 3, seeders=10, source="YTS")]
    tab._render()
    assert tab.raw_chips.isHidden()  # aucun filtre actif
    tab.quality_box.setCurrentText("1080p")
    tab.size_min_filter.setValue(1)
    btns = tab.raw_chips.findChildren(QPushButton, "chipSoft")
    assert len(btns) == 2
    qchip = next(b for b in btns if b.property("chipKey") == "quality")
    qchip.click()
    assert tab.quality_box.currentIndex() == 0
    assert len(tab.raw_chips.findChildren(QPushButton, "chipSoft")) == 1
    clear = tab.raw_chips.findChild(QPushButton, "secondary")
    assert clear is not None
    clear.click()
    assert tab.size_min_filter.value() == 0
    assert tab.quality_box.currentIndex() == 0
    assert tab.raw_chips.isHidden()
    assert tab.raw_chips.findChildren(QPushButton, "chipSoft") == []
    tab.close()
    tab.deleteLater()


def test_raw_table_header_alignment_matches_cells(app, tmp_path, monkeypatch):
    """F7 : table des torrents bruts — headers alignes comme les cellules
    (titre/qualite/provider a gauche, taille/seeds a droite)."""
    from PySide6.QtCore import Qt

    monkeypatch.setattr("pitare.ui.search_tab.default_config_dir", lambda: tmp_path)
    tab = SearchTab(FakeClient())
    tab.show()
    table = tab.table
    for col in (0, 1, 4):  # Titre, Qualite, Provider
        item = table.horizontalHeaderItem(col)
        assert item is not None
        assert item.textAlignment() & Qt.AlignmentFlag.AlignLeft
    for col in (2, 3):  # Taille, Seeds : cellules AlignRight
        item = table.horizontalHeaderItem(col)
        assert item is not None
        assert item.textAlignment() & Qt.AlignmentFlag.AlignRight
    tab.close()
    tab.deleteLater()


def test_raw_warning_is_info_icon_with_tooltip(app, tmp_path, monkeypatch):
    """L'avertissement torrents est une icône info : le texte complet passe en tooltip."""
    from pitare.i18n import tr
    from pitare.ui.search_tab import SearchTab
    monkeypatch.setattr("pitare.ui.search_tab.default_config_dir", lambda: tmp_path)
    tab = SearchTab(FakeClient())
    tab.show()
    assert tab.raw_info.toolTip() == tr("search.raw.warning")
    assert tab.raw_info.text() == ""  # plus de paragraphe permanent
    tab.stop()
    tab.close()


def test_raw_advanced_filters_toggle(app, tmp_path, monkeypatch):
    """Les filtres avancés (taille/inclure/exclure) sont repliés par défaut, dépliés au clic."""
    from pitare.ui.search_tab import SearchTab
    monkeypatch.setattr("pitare.ui.search_tab.default_config_dir", lambda: tmp_path)
    tab = SearchTab(FakeClient())
    tab.show()
    # la section Torrents est cachée tant qu'il n'y a pas de résultats : on teste
    # la visibilité propre (isHidden), pas la visibilité effective à l'écran
    assert tab.raw_advanced_widget.isHidden()  # replié par défaut
    tab.advanced_btn.click()
    assert not tab.raw_advanced_widget.isHidden()
    tab.advanced_btn.click()
    assert tab.raw_advanced_widget.isHidden()
    tab.stop()
    tab.close()
