"""Tests offscreen de la fiche media enrichie : fiche film /api/movies/{id},
tagline, bande-annonce YouTube, cast cliquable (signal person_requested)."""

import os
import time

import pytest
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from pitare.daemon.client import TorrentResult
from pitare.ui.media_detail_page import MediaDetailPage


@pytest.fixture(scope="module")
def app():
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
    application = QApplication.instance() or QApplication([])
    os.environ.pop("QT_QPA_PLATFORM", None)
    yield application
    application.quit()


MOVIE_DETAIL = {
    "tmdb_id": 550, "title": "Fight Club", "runtime": 139, "tagline": "Mischief. Mayhem. Soap.",
    "release_date": "1999-10-15",
    "cast": [{"tmdb_id": 819, "name": "Edward Norton", "character": "The Narrator", "profile": None}],
    "videos": [{"name": "Official Trailer", "site": "YouTube", "key": "vKQi3bBA1y8", "type": "Trailer", "language": "en"}],
}


class StubClient:
    def __init__(self):
        self.movie_calls = []

    def show(self, tmdb_id, lang=None):
        return {"seasons": []}

    def movie(self, tmdb_id):
        self.movie_calls.append(tmdb_id)
        return dict(MOVIE_DETAIL)

    def streams_progressive(self, tmdb_id, kind, title="", progress_cb=None, streams_cb=None, providers_cb=None):
        return []

    def streams(self, *a, **k):
        return []


def _wait_workers(page, timeout=5.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        busy = (page._worker is not None and page._worker.isRunning()) or                (getattr(page, "_detail_worker", None) is not None and page._detail_worker.isRunning())
        if not busy:
            break
        QTest.qWait(30)
    QTest.qWait(60)


def _movie_result():
    return TorrentResult(title="Fight Club", uri="magnet:f", media_type="movie",
                         extra={"tmdb_id": 550, "poster": None, "backdrop": None})


def test_movie_detail_fetches_and_enriches_header(app, tmp_path, monkeypatch):
    monkeypatch.setattr("pitare.ui.media_detail_page.default_config_dir", lambda: tmp_path)
    client = StubClient()
    page = MediaDetailPage(client=client)
    page.show_media(_movie_result())
    _wait_workers(page)
    assert client.movie_calls == [550]
    media = page._stack[0][1]
    assert media.extra.get("runtime") == 139
    assert media.extra.get("tagline") == "Mischief. Mayhem. Soap."
    assert page.tagline_label.text() == "Mischief. Mayhem. Soap."
    assert not page.trailer_btn.isHidden()
    page.close()
    page.deleteLater()


def test_cast_link_emits_person_requested(app, tmp_path, monkeypatch):
    monkeypatch.setattr("pitare.ui.media_detail_page.default_config_dir", lambda: tmp_path)
    page = MediaDetailPage(client=StubClient())
    got = []
    page.person_requested.connect(got.append)
    page.show_media(_movie_result())
    _wait_workers(page)
    cast_chips = [page.cast_row.itemAt(i).widget() for i in range(page.cast_row.count())]
    link_chip = next(w for w in cast_chips if w is not None and "person:819" in w.text())
    assert link_chip.property("cast") is True  # badge acteur = texte blanc (QSS [cast="true"])
    link_chip.linkActivated.emit("person:819")
    assert got == [819]
    page.close()
    page.deleteLater()


def test_trailer_button_opens_youtube(app, tmp_path, monkeypatch):
    monkeypatch.setattr("pitare.ui.media_detail_page.default_config_dir", lambda: tmp_path)
    from PySide6.QtGui import QDesktopServices
    opened = []
    monkeypatch.setattr(QDesktopServices, "openUrl", lambda url: opened.append(url.toString()) or True)
    page = MediaDetailPage(client=StubClient())
    page.show_media(_movie_result())
    _wait_workers(page)
    page.trailer_btn.click()
    assert opened and "youtube.com/watch?v=vKQi3bBA1y8" in opened[0]
    page.close()
    page.deleteLater()


def test_no_detail_no_trailer_no_tagline(app, tmp_path, monkeypatch):
    """Sans fiche film (tmdb_id=0 ou erreur), pas de bouton BA ni de tagline, pas de crash."""
    monkeypatch.setattr("pitare.ui.media_detail_page.default_config_dir", lambda: tmp_path)

    class NoMovieClient(StubClient):
        def movie(self, tmdb_id):
            raise RuntimeError("pas de fiche")

    page = MediaDetailPage(client=NoMovieClient())
    page.show_media(TorrentResult(title="X", uri="magnet:x", media_type="movie", extra={"tmdb_id": 1}))
    _wait_workers(page)
    assert page.trailer_btn.isHidden()
    assert page.tagline_label.text() == ""
    page.close()
    page.deleteLater()


PERSON = {"tmdb_id": 819, "name": "Edward Norton", "biography": "Acteur americain.",
          "birthday": "1969-08-18", "place_of_birth": "Boston, USA",
          "known_for_department": "Acting", "profile": None}
CREDITS = {
    "movies": [{"type": "movie", "tmdb_id": 550, "title": "Fight Club", "year": 1999,
                "overview": "", "poster": None, "backdrop": None, "rating": 8.4, "genres": []}],
    "shows": [{"type": "show", "tmdb_id": 1399, "title": "Game of Thrones", "year": 2011,
               "overview": "", "poster": None, "backdrop": None, "rating": 8.5, "genres": []}],
}


class PersonClient(StubClient):
    def __init__(self):
        super().__init__()
        self.person_calls = []

    def person(self, tmdb_id):
        self.person_calls.append(tmdb_id)
        return dict(PERSON)

    def person_credits(self, tmdb_id):
        return dict(CREDITS)


def test_person_page_renders_header_and_credits(app, tmp_path, monkeypatch):
    monkeypatch.setattr("pitare.ui.media_detail_page.default_config_dir", lambda: tmp_path)
    client = PersonClient()
    page = MediaDetailPage(client=client)
    page.show_media(_movie_result())
    _wait_workers(page)
    page.show_person(819)
    _wait_workers(page)
    assert client.person_calls == [819]
    assert page.title_label.text() == "Edward Norton"
    assert "Acting" in page.meta_label.text()
    assert "1969-08-18" in page.meta_label.text()
    assert page.overview_label.text() == "Acteur americain."
    assert page.person_grid.count() == 2  # 1 film + 1 serie
    assert page.person_grid.isVisibleTo(page) or page._view == "person"
    # clic sur une carte -> fiche du média correspondant (historique conservé)
    page.person_grid.setCurrentRow(0)
    page.person_grid.clicked.emit(page.person_grid.item(0))
    _wait_workers(page)
    assert [n for n, _p in page._stack] == ["media", "streams", "person", "media", "streams"]
    assert page._stack[-2][1].title == "Fight Club"
    assert page.current_title() == "Fight Club"
    page.close()
    page.deleteLater()


def test_back_from_person_returns_to_media(app, tmp_path, monkeypatch):
    monkeypatch.setattr("pitare.ui.media_detail_page.default_config_dir", lambda: tmp_path)
    page = MediaDetailPage(client=PersonClient())
    page.show_media(_movie_result())
    _wait_workers(page)
    page.show_person(819)
    _wait_workers(page)
    assert page._stack[-1][0] == "person"
    page.back()
    # la vue sous "person" est "streams" (fiche film) : back() y revient, pas aux résultats
    assert page._stack[-1][0] == "streams" and page._view == "streams"
    page.close()
    page.deleteLater()


def test_media_person_media_back_restores_person_then_original_movie(app, tmp_path, monkeypatch):
    """Film A -> acteur -> Film C : Précédent revient à l'acteur puis au film A,
    avec le hero (titre/synopsis) du bon média à chaque niveau."""
    monkeypatch.setattr("pitare.ui.media_detail_page.default_config_dir", lambda: tmp_path)
    page = MediaDetailPage(client=PersonClient())
    original = TorrentResult(
        title="Film A", uri="magnet:a", media_type="movie",
        extra={"tmdb_id": 1, "overview": "Synopsis du film A"},
    )
    page.show_media(original)
    _wait_workers(page)
    page.show_person(819)
    _wait_workers(page)
    assert page.title_label.text() == "Edward Norton"
    page.person_grid.setCurrentRow(0)
    page._on_person_card_clicked()
    _wait_workers(page)
    assert [name for name, _payload in page._stack] == [
        "media", "streams", "person", "media", "streams",
    ]
    assert page.current_title() == "Fight Club"
    page.back()
    assert page.view == "person"
    assert page.title_label.text() == "Edward Norton"
    page.back()
    assert page.view == "streams"
    assert page.title_label.text() == "Film A"
    assert page.overview_label.text() == "Synopsis du film A"
    page.close()
    page.deleteLater()


class WatchedClient(PersonClient):
    def __init__(self):
        super().__init__()
        self.watched_calls = []

    def mark_watched(self, kind, tmdb_id, season=None, episode=None):
        self.watched_calls.append(("watched", kind, tmdb_id, season, episode))

    def mark_unwatched(self, kind, tmdb_id, season=None, episode=None):
        self.watched_calls.append(("unwatched", kind, tmdb_id, season, episode))

    def show(self, tmdb_id, lang=None):
        return {"seasons": [{"season_number": 1, "name": "Season 1", "episode_count": 1, "watched": False}]}

    def season(self, tmdb_id, n):
        return {"season_number": n, "episodes": [
            {"tmdb_id": 101, "season_number": n, "episode_number": 1, "name": "Pilot", "watched": False}]}


def _show_result():
    return TorrentResult(title="Game of Thrones", uri="magnet:g", media_type="show",
                         extra={"tmdb_id": 1399})


def test_mark_episode_also_marks_daemon(app, tmp_path, monkeypatch):
    monkeypatch.setattr("pitare.ui.media_detail_page.default_config_dir", lambda: tmp_path)
    from pitare.library import Library
    client = WatchedClient()
    page = MediaDetailPage(client=client)
    page.library = Library(tmp_path / "lib.json")
    page.show_media(_show_result())
    _wait_workers(page)
    page.open_season(1)
    _wait_workers(page)
    _, payload = page._stack[-1]
    ep = payload["episodes"][0]
    page._mark_episode("tmdb:show:1399", 1, 1, True, ep=ep)
    _wait_workers(page)
    assert ("watched", "episode", 1399, 1, 1) in client.watched_calls
    assert ep.get("watched") is True
    page.close()
    page.deleteLater()


def test_watched_button_toggles_daemon_for_movie(app, tmp_path, monkeypatch):
    monkeypatch.setattr("pitare.ui.media_detail_page.default_config_dir", lambda: tmp_path)
    client = WatchedClient()
    page = MediaDetailPage(client=client)
    page.show_media(_movie_result())
    _wait_workers(page)
    page.watched_btn.click()  # -> vu
    _wait_workers(page)
    assert ("watched", "movie", 550, None, None) in client.watched_calls
    media = page._stack[0][1]
    assert media.extra.get("watched") is True
    assert page.watched_btn.isChecked()
    page.watched_btn.click()  # -> non vu
    _wait_workers(page)
    assert ("unwatched", "movie", 550, None, None) in client.watched_calls
    assert media.extra.get("watched") is False
    page.close()
    page.deleteLater()


def test_season_mark_marks_daemon(app, tmp_path, monkeypatch):
    """Marquage d'une saison vu/non vu : appel daemon /api/watched/season + flag local."""
    monkeypatch.setattr("pitare.ui.media_detail_page.default_config_dir", lambda: tmp_path)
    client = WatchedClient()
    page = MediaDetailPage(client=client)
    page.show_media(_show_result())
    _wait_workers(page)
    assert page._view == "seasons"
    season = {"season_number": 1, "watched": False}
    page._daemon_mark("season", 1399, 1, None, True, season)
    _wait_workers(page)
    assert ("watched", "season", 1399, 1, None) in client.watched_calls
    assert season["watched"] is True
    page._daemon_mark("season", 1399, 1, None, False, season)
    _wait_workers(page)
    assert ("unwatched", "season", 1399, 1, None) in client.watched_calls
    assert season["watched"] is False
    page.close()
    page.deleteLater()


class LibClient(WatchedClient):
    def __init__(self):
        super().__init__()
        self.lib_calls = []

    def library_add(self, kind, tmdb_id):
        self.lib_calls.append(("add", kind, tmdb_id))

    def library_remove(self, kind, tmdb_id):
        self.lib_calls.append(("remove", kind, tmdb_id))


def test_library_button_toggles_daemon(app, tmp_path, monkeypatch):
    monkeypatch.setattr("pitare.ui.media_detail_page.default_config_dir", lambda: tmp_path)
    client = LibClient()
    page = MediaDetailPage(client=client)
    page.show_media(_movie_result())  # extra sans in_library
    _wait_workers(page)
    assert not page.lib_daemon_btn.isChecked()
    page.lib_daemon_btn.click()  # -> ajout
    _wait_workers(page)
    assert ("add", "movies", 550) in client.lib_calls
    media = page._stack[0][1]
    assert media.extra.get("in_library") is True
    assert page.lib_daemon_btn.isChecked()
    page.lib_daemon_btn.click()  # -> retrait
    _wait_workers(page)
    assert ("remove", "movies", 550) in client.lib_calls
    assert media.extra.get("in_library") is False
    assert not page.lib_daemon_btn.isChecked()
    page.close()
    page.deleteLater()


def test_library_button_reflects_in_library_from_daemon(app, tmp_path, monkeypatch):
    monkeypatch.setattr("pitare.ui.media_detail_page.default_config_dir", lambda: tmp_path)
    client = LibClient()
    page = MediaDetailPage(client=client)
    r = _movie_result()
    r.extra["in_library"] = True
    page.show_media(r)
    _wait_workers(page)
    assert page.lib_daemon_btn.isChecked()
    page.close()
    page.deleteLater()


def test_quality_chips_are_chipsoft_and_exclusive(app, tmp_path, monkeypatch):
    """ui-polish F1 : boutons qualité/seeders = QPushButton#chipSoft checkables,
    exactement un seul :checked à la fois (« Toutes qualités » par défaut)."""
    monkeypatch.setattr("pitare.ui.media_detail_page.default_config_dir", lambda: tmp_path)
    page = MediaDetailPage(client=StubClient())
    chips = page._quality_chips
    assert set(chips) == {"", "4k", "1080p", "720p"}
    assert all(b.objectName() == "chipSoft" for b in chips.values())
    assert all(b.isCheckable() for b in chips.values())
    assert page.seeds_chip.objectName() == "chipSoft"
    assert page.seeds_chip.isCheckable()
    # « Toutes qualités » coché par défaut
    assert [k for k, b in chips.items() if b.isChecked()] == [""]
    chips["1080p"].click()
    assert [k for k, b in chips.items() if b.isChecked()] == ["1080p"]
    chips["720p"].click()
    assert [k for k, b in chips.items() if b.isChecked()] == ["720p"]
    chips[""].click()
    assert [k for k, b in chips.items() if b.isChecked()] == [""]
    page.close()
    page.deleteLater()


def _unique_colors(img):
    colors = set()
    for y in range(0, img.height(), 2):
        for x in range(0, img.width(), 2):
            c = img.pixelColor(x, y)
            colors.add((c.red(), c.green(), c.blue(), c.alpha()))
    return colors


def test_detail_poster_placeholder_is_gradient_not_flat(app, tmp_path, monkeypatch):
    """F4 : fiche sans poster -> le QLabel poster a un pixmap degrade (couleurs uniques > 2,
    coins distincts), comme les cartes — pas un a-plat."""
    from PySide6.QtGui import QImage

    monkeypatch.setattr("pitare.ui.media_detail_page.default_config_dir", lambda: tmp_path)
    page = MediaDetailPage(client=StubClient())
    page.show_media(_movie_result())  # extra: poster None, backdrop None
    _wait_workers(page)
    pix = page.poster_label.pixmap()
    assert pix is not None and not pix.isNull()
    img = pix.toImage().convertToFormat(QImage.Format.Format_ARGB32)
    assert len(_unique_colors(img)) > 2
    # coins arrondis (rounded_pixmap, comme un vrai poster) : on sonde à l'intérieur du rayon
    r = 10 + 2
    corners = [
        img.pixelColor(r, r),
        img.pixelColor(img.width() - 1 - r, r),
        img.pixelColor(r, img.height() - 1 - r),
        img.pixelColor(img.width() - 1 - r, img.height() - 1 - r),
    ]
    assert len({(c.red(), c.green(), c.blue(), c.alpha()) for c in corners}) >= 2
    page.close()
    page.deleteLater()


def test_action_icon_buttons_compact_square_with_tooltips(app, tmp_path, monkeypatch):
    """F7 : boutons icone du hero (fav/track/watched/lib_daemon) = taille fixe carree
    (<= 44 px) avec toolTip explicite, et la ligne d'actions ne s'etire pas sur toute
    la largeur du hero (chaque bouton garde sa largeur naturelle, colle a gauche)."""
    monkeypatch.setattr("pitare.ui.media_detail_page.default_config_dir", lambda: tmp_path)
    page = MediaDetailPage(client=StubClient())
    page.resize(1280, 900)
    page.show()
    page.show_media(_movie_result())
    _wait_workers(page)
    QTest.qWait(120)  # laisse le layout se recalculer apres le resize
    icon_buttons = [page.fav_btn, page.track_btn, page.watched_btn, page.lib_daemon_btn]
    for b in icon_buttons:
        assert b.toolTip() != ""
        assert b.maximumWidth() <= 44
        # taille fixe carrée : assertion exacte (la comparaison au sizeHint dépend
        # de l'état du style et échoue selon l'ordre des tests en suite complète)
        assert (b.width(), b.height()) == (36, 36)
    # les boutons texte (retour, bande-annonce) ne s'étirent pas au-delà de leur taille naturelle
    for b in (page.back_btn, page.trailer_btn):
        if b.isHidden():
            continue
        assert b.width() <= b.sizeHint().width() + 2
    page.close()
    page.deleteLater()


def test_secondary_checked_state_visible_in_qss_and_size_stable(app, tmp_path, monkeypatch):
    """Boutons #secondary cochables (fav/track/watched/lib_daemon) : l'etat :checked est
    defini dans le QSS (dark seul) et ne change pas la taille fixe du bouton (36 px)."""
    from pitare.ui.theme import stylesheet

    monkeypatch.setattr("pitare.ui.media_detail_page.default_config_dir", lambda: tmp_path)
    page = MediaDetailPage(client=StubClient())
    page.resize(1280, 900)
    page.show()
    page.show_media(_movie_result())
    _wait_workers(page)
    fav = page.fav_btn
    assert fav.isCheckable()
    fav.setChecked(True)
    fav.style().unpolish(fav)
    fav.style().polish(fav)
    QTest.qWait(30)
    assert fav.isChecked()
    assert fav.width() == 36 and fav.height() == 36  # taille fixe inchangee a l'etat coche
    for theme in ("dark",):
        qss = stylesheet(theme)
        assert "QPushButton#secondary:checked" in qss, theme
    page.close()
    page.deleteLater()

def test_streams_table_header_alignment_matches_cells(app, tmp_path, monkeypatch):
    """F7 : chaque header de la table streams est aligne comme ses cellules :
    texte (titre/episode/qualite/provider) a gauche, chiffres (taille/seeds) a droite."""
    from PySide6.QtCore import Qt

    monkeypatch.setattr("pitare.ui.media_detail_page.default_config_dir", lambda: tmp_path)
    page = MediaDetailPage(client=StubClient())
    table = page.streams_table
    for col in (0, 1, 2, 5, 6):  # colonnes texte
        item = table.horizontalHeaderItem(col)
        assert item is not None
        assert item.textAlignment() & Qt.AlignmentFlag.AlignLeft
        assert item.textAlignment() & Qt.AlignmentFlag.AlignVCenter
    for col in (3, 4):  # Taille, Seeds : cellules alignees a droite
        item = table.horizontalHeaderItem(col)
        assert item is not None
        assert item.textAlignment() & Qt.AlignmentFlag.AlignRight
        assert item.textAlignment() & Qt.AlignmentFlag.AlignVCenter
    page.close()
    page.deleteLater()



class SeriesAltTitleClient:
    """Stub : serie TMDB dont la fiche a un original_title + un titre EN (lang=en)."""

    def __init__(self):
        self.multi_calls = []
        self.show_langs = []

    def show(self, tmdb_id, lang=None):
        self.show_langs.append(lang)
        if lang == "en":
            return {"tmdb_id": tmdb_id, "title": "Attack on Titan", "original_title": "進撃の巨人"}
        return {
            "tmdb_id": tmdb_id, "title": "L'Attaque des Titans", "original_title": "進撃の巨人",
            "seasons": [{"season_number": 1, "episode_count": 25}, {"season_number": 2, "episode_count": 12}],
        }

    def season(self, tmdb_id, n):
        return {"season_number": n, "episodes": [
            {"season_number": n, "episode_number": 3, "name": "Ep 3", "watched": False}]}

    def streams_progressive(self, *a, **k):
        return []

    def streams(self, *a, **k):
        return []

    def streams_progressive_multi(self, title, season, episode, alt_titles=None, absolute=None,
                                progress_cb=None, streams_cb=None, cancel_event=None, **kw):
        self.multi_calls.append({"title": title, "season": season, "episode": episode,
                                 "alt_titles": alt_titles, "absolute": absolute})
        return []


def test_series_episode_search_uses_original_and_english_alt_titles(app, tmp_path, monkeypatch):
    """Regression : les items TMDB n'ont pas de titre alternatif, la fiche show si.
    Sans alt_titles, la recherche d'episode ne part qu'en titre localise (FR) -> 0 torrent
    (mesure live : 'L'Attaque des Titans S02E03' -> 0 resultat, 'Attack on Titan S02E03' -> OK).
    La fiche show fournit original_title et le titre EN (lang=en) : les deux doivent
    partir en alt_titles des requetes episode."""
    monkeypatch.setattr("pitare.ui.media_detail_page.default_config_dir", lambda: tmp_path)
    client = SeriesAltTitleClient()
    page = MediaDetailPage(client=client)
    media = TorrentResult(title="L'Attaque des Titans", uri="magnet:a", media_type="show",
                          extra={"tmdb_id": 1429})
    page.show_media(media)
    _wait_workers(page)
    page.open_episode(2, 3)
    _wait_workers(page)
    assert client.multi_calls, "streams_progressive_multi doit etre appele"
    c = client.multi_calls[0]
    assert (c["season"], c["episode"]) == (2, 3)
    alts = c["alt_titles"] or []
    assert "Attack on Titan" in alts, alts       # titre EN (lang=en) de la fiche
    assert "進撃の巨人" in alts, alts  # titre original
    assert "L'Attaque des Titans" not in alts     # le titre principal n'est pas un alt
    assert "en" in client.show_langs              # la fiche EN a bien ete demandee
    page.close()
    page.deleteLater()


def test_show_media_rerenders_header_immediately_during_previous_load(app, tmp_path, monkeypatch):
    """Fiche B ouverte pendant le chargement de la fiche A : header de B rendu tout de
    suite, show_media() non bloquant (régression : header fantôme de A + gel 5 s)."""
    import threading

    monkeypatch.setattr("pitare.ui.media_detail_page.default_config_dir", lambda: tmp_path)
    gate = threading.Event()

    class GatedClient(StubClient):
        def streams_progressive(self, tmdb_id, kind, title="", progress_cb=None, streams_cb=None, providers_cb=None):
            gate.wait(5)
            return []

    page = MediaDetailPage(client=GatedClient())
    page.show_media(TorrentResult(title="Film A", uri="magnet:a", media_type="movie", extra={"tmdb_id": 1}))
    QTest.qWait(50)  # le fetch streams de A est en vol
    assert page._list_state == "loading"
    t0 = time.monotonic()
    page.show_media(TorrentResult(title="Film B", uri="magnet:b", media_type="movie", extra={"tmdb_id": 2}))
    assert time.monotonic() - t0 < 1.0  # pas de wait bloquant
    assert page.title_label.text() == "Film B"  # header de B rendu immédiatement
    assert page.streams_table.rowCount() == 0  # plus de lignes fantômes de A
    gate.set()
    _wait_workers(page)
    page.close()
    page.deleteLater()


def test_back_from_root_cancels_running_worker(app, tmp_path, monkeypatch):
    """Retour à la racine depuis la fiche : le worker streams en vol est annulé
    (avant : il continuait en arrière-plan et son wait(5000) se payait au show_media suivant)."""
    import threading

    monkeypatch.setattr("pitare.ui.media_detail_page.default_config_dir", lambda: tmp_path)
    gate = threading.Event()

    class GatedClient(StubClient):
        def streams_progressive(self, tmdb_id, kind, title="", progress_cb=None, streams_cb=None, providers_cb=None):
            gate.wait(5)
            return []

    page = MediaDetailPage(client=GatedClient())
    page.show_media(_movie_result())
    QTest.qWait(50)
    assert page._worker is not None and page._worker.isRunning()
    got = []
    page.back_requested.connect(lambda: got.append(1))
    page.back()
    assert got == [1]
    assert page._worker is None  # annulé coopérativement
    gate.set()
    _wait_workers(page)
    page.close()
    page.deleteLater()


def test_back_during_episode_fetch_restores_seasons(app, tmp_path, monkeypatch):
    """'Précédent' pendant le chargement des épisodes annule le fetch en vol et
    restaure les saisons (dernier niveau terminé), sans émettre back_requested."""
    monkeypatch.setattr("pitare.ui.media_detail_page.default_config_dir", lambda: tmp_path)
    page = MediaDetailPage(client=StubClient())
    page._stack = [
        ("media", _show_result()),
        ("seasons", {"seasons": [{"season_number": 1, "episode_count": 3}]}),
    ]
    page._intent = ("episodes", lambda: {"season_number": 1, "episodes": []})
    page._set_view("episodes")
    page._set_list_state("loading")
    exited = []
    page.back_requested.connect(lambda: exited.append(True))
    page.back()
    assert exited == []
    assert page.view == "seasons"
    assert page._intent is None
    assert page._list_state == "ready"
    page.close()
    page.deleteLater()


def test_back_to_streams_restores_current_episode(app, tmp_path, monkeypatch):
    """Régression navigation imbriquée : série A S01E01 -> acteur -> média B -> retour.
    L'épisode courant doit être restauré depuis la pile (niveau 'streams'), sinon
    'Réessayer' partait sur la branche film au lieu de rouvrir S01E01."""

    class EpisodeClient(StubClient):
        def streams_progressive_multi(self, title, season, episode, **kw):
            return [TorrentResult(title=f"Stream S{season:02d}E{episode:02d}", uri="magnet:s",
                                 media_type="tv")]

    monkeypatch.setattr("pitare.ui.media_detail_page.default_config_dir", lambda: tmp_path)
    page = MediaDetailPage(client=EpisodeClient())
    page.show_media(_show_result())
    _wait_workers(page)          # saisons empilées
    page.open_episode(1, 1)
    _wait_workers(page)          # niveau 'streams' empilé
    assert page.view == "streams"
    assert page.current_episode == (1, 1)
    assert page._stack[-1][0] == "streams"
    # navigation imbriquée : page personne, puis média B par-dessus (filmographie)
    page._stack.append(("person", {"person": {"name": "Acteur X"}, "credits": {}}))
    page._set_view("person")
    page.show_media(_movie_result(), preserve_history=True)  # remet current_episode à None
    assert page.current_episode is None
    page.back()  # retour de la fiche B -> page personne
    assert page.view == "person"
    page.back()  # retour de la page personne -> vue streams de la série A
    assert page.view == "streams"
    assert page.current_episode == (1, 1), "épisode courant non restauré depuis la pile"
    # 'Réessayer' rouvre bien S01E01 (branche open_episode, pas show_media)
    page._on_streams_retry()
    assert page.current_episode == (1, 1)
    page.close()
    page.deleteLater()


def test_person_card_double_activation_opens_media_once(app, tmp_path, monkeypatch):
    """Double activation rapide d'une carte de filmographie (clicked + itemActivated
    du même double-clic) ne doit empiler qu'un seul média : débounce par carte."""
    from PySide6.QtCore import Qt

    from pitare.ui.card_grid import CardItem

    monkeypatch.setattr("pitare.ui.media_detail_page.default_config_dir", lambda: tmp_path)
    page = MediaDetailPage(client=StubClient())
    r = TorrentResult(title="Film B", uri="magnet:b", media_type="movie", extra={"tmdb_id": 2})
    item = CardItem()
    item.setData(Qt.ItemDataRole.UserRole, r)
    page.person_grid.addItem(item)
    page.person_grid.setCurrentRow(0)
    opened = []
    monkeypatch.setattr(page, "show_media", lambda res, **k: opened.append(res))
    page._on_person_card_clicked()
    page._on_person_card_clicked()  # 2e signal du double-clic, à < 500 ms
    assert len(opened) == 1, f"double ouverture: {len(opened)} médias empilés"
    page.close()
    page.deleteLater()


def test_late_thumbnail_of_previous_media_is_ignored(app, tmp_path, monkeypatch):
    """Une vignette qui arrive APRÈS le changement de fiche (clé d'une autre fiche)
    ne doit pas écraser le poster/backdrop de la fiche courante."""
    monkeypatch.setattr("pitare.ui.media_detail_page.default_config_dir", lambda: tmp_path)
    from PySide6.QtGui import QPixmap

    page = MediaDetailPage(client=StubClient())
    page.show_media(TorrentResult(title="Film A", uri="magnet:a", media_type="movie", extra={"tmdb_id": 1}))
    page.show_media(TorrentResult(title="Film B", uri="magnet:b", media_type="movie", extra={"tmdb_id": 2}))
    pix = QPixmap(10, 10)
    pix.fill()
    posters, backdrops = [], []
    monkeypatch.setattr(page.hero, "set_poster", lambda p: posters.append(p))
    monkeypatch.setattr(page.hero, "set_backdrop", lambda p: backdrops.append(p))
    page._on_thumbnail("poster:1", pix)   # vignette tardive de A
    page._on_thumbnail("banner:1", pix)   # idem
    assert posters == [] and backdrops == []  # ignorées
    page._on_thumbnail("poster:2", pix)   # vignette de la fiche courante
    assert len(posters) == 1
    page.close()
    page.deleteLater()


def test_detail_fetch_of_previous_media_does_not_pollute_new_header(app, tmp_path, monkeypatch):
    """Le fetch de fiche détaillée lancé pour A qui termine après le passage à B
    ne doit pas fusionner ses clés dans le header de B."""
    monkeypatch.setattr("pitare.ui.media_detail_page.default_config_dir", lambda: tmp_path)
    page = MediaDetailPage(client=StubClient())
    a = TorrentResult(title="Film A", uri="magnet:a", media_type="movie", extra={"tmdb_id": 1})
    b = TorrentResult(title="Film B", uri="magnet:b", media_type="movie", extra={"tmdb_id": 0})
    page.show_media(a)
    page.show_media(b)
    page._detail_media = a  # le détail en vol concernait A, pas B
    page._on_media_detail_done({"tagline": "ANCIENNE FICHE", "runtime": 99})
    assert "tagline" not in (page._media_result().extra or {})
    assert page.tagline_label.text() != "ANCIENNE FICHE"
    page.close()
    page.deleteLater()


def test_person_grid_is_wrapping_grid(app, tmp_path, monkeypatch):
    """La filmographie d'une personne est une vraie grille row-major (pas un slider horizontal)."""
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QListWidget

    monkeypatch.setattr("pitare.ui.media_detail_page.default_config_dir", lambda: tmp_path)
    page = MediaDetailPage(client=PersonClient())
    assert page.person_grid.flow() == QListWidget.Flow.LeftToRight
    assert page.person_grid.isWrapping() is True
    assert page.person_grid.horizontalScrollBarPolicy() == Qt.ScrollBarPolicy.ScrollBarAlwaysOff
    page.close()
    page.deleteLater()


def test_cached_poster_and_banner_not_wiped_by_show_media_reset(app, tmp_path, monkeypatch):
    """Régression : une vignette servie par le CACHE DISQUE (émission synchrone pendant
    show_media) ne doit pas être écrasée par le reset placeholder qui suit les requêtes.
    Symptôme : la 1re visite charge l'image (réseau async), la 2e (cache) affiche le placeholder."""
    import hashlib

    from PySide6.QtGui import QPixmap

    monkeypatch.setattr("pitare.ui.media_detail_page.default_config_dir", lambda: tmp_path)
    cache = tmp_path / "thumbs"
    cache.mkdir(parents=True, exist_ok=True)
    seed = tmp_path / "seed.png"
    pix = QPixmap(300, 450)
    pix.fill()
    pix.save(str(seed), "PNG")
    data = seed.read_bytes()
    for key in ("poster:550", "banner:550"):
        (cache / f"{hashlib.sha256(key.encode()).hexdigest()[:16]}.img").write_bytes(data)

    import pitare.ui.media_detail_page as mdp

    sentinel = QPixmap(1, 1)
    sentinel.fill()
    monkeypatch.setattr(mdp, "placeholder_for", lambda *a, **k: sentinel)

    page = MediaDetailPage(client=StubClient())
    poster_calls, banner_calls = [], []
    monkeypatch.setattr(page.hero, "set_poster", lambda p: poster_calls.append(p))
    monkeypatch.setattr(page.hero, "set_backdrop", lambda p: banner_calls.append(p))
    page.show_media(TorrentResult(title="Fight Club", uri="magnet:f", media_type="movie",
                                  extra={"tmdb_id": 550,
                                         "poster": "https://image.tmdb.org/t/p/w500/x.jpg",
                                         "backdrop": "https://image.tmdb.org/t/p/original/y.jpg"}))
    _wait_workers(page)
    # le DERNIER appel doit être la vraie vignette (hit cache), pas le reset placeholder/None
    assert poster_calls and poster_calls[-1] is not sentinel, f"poster écrasé par le reset: {len(poster_calls)} appels"
    assert banner_calls and banner_calls[-1] is not None, "backdrop remis à None après le hit cache"
    page.close()
    page.deleteLater()


def test_thumb_keys_include_title_when_tmdb_id_zero(app, tmp_path, monkeypatch):
    """Sans tmdb_id (anime AniList), la clé de vignette inclut le titre : sinon toutes les
    fiches sans id partageraient la même image via le cache disque (poster:0)."""
    monkeypatch.setattr("pitare.ui.media_detail_page.default_config_dir", lambda: tmp_path)
    page = MediaDetailPage(client=StubClient())
    page.show_media(TorrentResult(title="Anime A", uri="magnet:a", media_type="movie", extra={}))
    key_a = (page._poster_key, page._banner_key)
    page.show_media(TorrentResult(title="Anime B", uri="magnet:b", media_type="movie", extra={}))
    key_b = (page._poster_key, page._banner_key)
    assert key_a != key_b
    assert "Anime A" in key_a[0] and "Anime B" in key_b[0]
    _wait_workers(page)
    page.close()
    page.deleteLater()


def test_back_button_in_top_row_and_action_icons_grouped(app, tmp_path, monkeypatch):
    """Le bouton retour est une icône seule à l'extrême gauche du haut du hero (avant le fil d'Ariane),
    et les boutons d'action (fav/track/BA/vu/biblio) sont groupés à droite avec l'espacement
    fixe de la rangée, pas répartis sur toute la largeur du hero."""
    monkeypatch.setattr("pitare.ui.media_detail_page.default_config_dir", lambda: tmp_path)
    page = MediaDetailPage(client=StubClient())
    page.resize(1280, 900)
    page.show()
    page.show_media(_movie_result())
    _wait_workers(page)
    QTest.qWait(120)  # laisse le layout se recalculer après le resize
    hero = page.hero
    assert hero.top_row.indexOf(page.back_btn) == 0  # icône seule à l'extrême gauche, avant le breadcrumb
    assert hero.actions_row.indexOf(page.back_btn) == -1
    assert page.back_btn.property("iconOnly") is True
    assert page.back_btn.toolTip() != ""  # « Retour aux résultats » en tooltip
    assert page.back_btn.width() == 36 and page.back_btn.height() == 36
    first = hero.actions_row.itemAt(0)
    assert first is not None and first.spacerItem() is not None  # stretch en tête de rangée
    icons = [page.fav_btn, page.track_btn, page.trailer_btn, page.watched_btn, page.lib_daemon_btn]
    idx = [hero.actions_row.indexOf(b) for b in icons]
    assert all(i > 0 for i in idx) and idx == sorted(idx)
    visible = [b for b in icons if not b.isHidden()]
    for a, b in zip(visible, visible[1:]):
        gap = b.x() - (a.x() + a.width())
        assert gap <= hero.actions_row.spacing() + 2, f"gap {gap}px > spacing {hero.actions_row.spacing()}"
    page.close()
    page.deleteLater()


def test_person_grid_dynamic_cards(app, tmp_path, monkeypatch):
    """Fiche personne (2026-12-13) : filmographie en cards dynamiques pleine largeur."""
    monkeypatch.setattr("pitare.ui.media_detail_page.default_config_dir", lambda: tmp_path)
    client = PersonClient()
    page = MediaDetailPage(client=client)
    page.resize(1400, 900)
    page.show()
    page.show_media(_movie_result())
    _wait_workers(page)
    page.show_person(819)
    _wait_workers(page)
    QTest.qWait(60)
    app.processEvents()
    g = page.person_grid
    assert g.card_size() == g.iconSize()
    assert g.card_size().width() > 200
    assert g.count() == 2
    assert g.item(0).sizeHint().width() == g.card_size().width() + 4
    page.close()


def test_open_episode_anime_flag_for_animation_genre(app, tmp_path, monkeypatch):
    """Une série TMDB avec le genre Animation (id 16) passe anime=True :
    les requêtes incluent les variantes en numérotation absolue."""
    monkeypatch.setattr("pitare.ui.media_detail_page.default_config_dir", lambda: tmp_path)

    class RecClient(StubClient):
        def __init__(self):
            super().__init__()
            self.multi_calls = []

        def streams_progressive_multi(self, title, season, episode, alt_titles=None, absolute=None,
                                      progress_cb=None, streams_cb=None, cancel_event=None, anime=False, **kw):
            self.multi_calls.append({"anime": anime, "title": title})
            return []

    c = RecClient()
    page = MediaDetailPage(client=c)
    page.show_media(TorrentResult(title="Ranma 1/2", uri="magnet:a", media_type="show",
                                  extra={"tmdb_id": 1, "genres": [{"id": 16, "name": "Animation"}]}))
    page.open_episode(1, 18)
    _wait_workers(page)
    assert c.multi_calls and c.multi_calls[-1]["anime"] is True
    page.close()
    page.deleteLater()


def test_quality_cell_plain_text_per_row(app, tmp_path, monkeypatch):
    """2026-12-16 : la cellule Qualité affiche le texte de l'item, sans pastille."""
    monkeypatch.setattr("pitare.ui.media_detail_page.default_config_dir", lambda: tmp_path)
    page = MediaDetailPage(client=StubClient())
    page._view = "streams"
    page.streams = [
        TorrentResult(title="a", uri="magnet:?xt=1", quality="2160p 4K", size=4 * 1024**3, seeders=200, source="X"),
        TorrentResult(title="b", uri="magnet:?xt=2", quality="1080p", size=2 * 1024**3, seeders=50, source="X"),
        TorrentResult(title="c", uri="magnet:?xt=3", quality="HDTV", size=1024**3, seeders=5, source="X"),
    ]
    page._render_streams_table()
    assert [page.streams_table.item(r, 2).text() for r in range(3)] == ["2160p 4K", "1080p", "HDTV"]
    assert all(page.streams_table.cellWidget(r, 2) is None for r in range(3))
    page.close()
    page.deleteLater()


def test_seeders_dot_states_tooltip_and_recommended_row(app, tmp_path, monkeypatch):
    """Lot A : pastille seeders 3 états + tooltip ratio + ligne rank 0 marquée recommandée."""
    monkeypatch.setattr("pitare.ui.media_detail_page.default_config_dir", lambda: tmp_path)
    page = MediaDetailPage(client=StubClient())
    page._view = "streams"
    page.streams = [
        TorrentResult(title="a", uri="magnet:?xt=1", quality="1080p", size=2 * 1024**3, seeders=200, source="X"),
        TorrentResult(title="b", uri="magnet:?xt=2", quality="720p", size=1024**3, seeders=30, source="X"),
        TorrentResult(title="c", uri="magnet:?xt=3", quality="720p", size=1024**3, seeders=5, source="X"),
    ]
    page._render_streams_table()
    from PySide6.QtGui import QColor
    from pitare.ui.tokens import tokens as _tokens
    _tk = _tokens("dark")
    i0 = page.streams_table.item(0, 4)
    i1 = page.streams_table.item(1, 4)
    i2 = page.streams_table.item(2, 4)
    assert i0.foreground().color() == QColor(_tk["ok"]) and i0.font().bold()
    assert "100.0" in i0.toolTip()  # 200 seeders / 2 Go
    assert i1.foreground().color() == QColor(_tk["warn"])
    assert i2.foreground().color() == QColor(_tk["faint"])
    from PySide6.QtCore import Qt as _Qt
    assert page.streams_table.item(0, 0).data(_Qt.ItemDataRole.UserRole + 1) == "true"
    assert page.streams_table.item(1, 0).data(_Qt.ItemDataRole.UserRole + 1) != "true"
    page.close()
    page.deleteLater()


def _streams_fixture():
    return [
        TorrentResult(title="Ranma 1/2 S01E34 1080p", uri="magnet:?xt=1", quality="1080p", size=1500 * 1024**2, seeders=120, source="LimeTorrents"),
        TorrentResult(title="Ranma 1/2 S01E34 720p", uri="magnet:?xt=2", quality="720p", size=700 * 1024**2, seeders=30, source="RuTor"),
        TorrentResult(title="Autre E34 1080p", uri="magnet:?xt=3", quality="1080p", size=3 * 1024**3, seeders=5, source="LimeTorrents"),
    ]


def test_show_media_resets_all_stream_filters(app, tmp_path, monkeypatch):
    """Ouvrir une nouvelle fiche remet à zéro tous les filtres de streams
    (avant : un filtre 4K restait actif et vidait la table de la fiche suivante)."""
    from PySide6.QtCore import Qt as _Qt

    monkeypatch.setattr("pitare.ui.media_detail_page.default_config_dir", lambda: tmp_path)
    page = MediaDetailPage(client=StubClient())
    page._view = "streams"
    page.streams = _streams_fixture()
    page._render_streams_table()
    page._set_quality_filter("1080p")
    page.seeds_chip.setChecked(True)
    page.filter_input.setText("ranma")
    page.exclude_input.setText("autre")
    page.size_combo.setCurrentIndex(page.size_combo.findText(">2 Go") or 2)
    model = page.providers_combo.model()
    for index in range(model.rowCount()):
        model.item(index).setCheckState(_Qt.CheckState.Unchecked)
    page.show_media(TorrentResult(
        title="Film B", uri="", media_type="movie", extra={"tmdb_id": 2},
    ))
    _wait_workers(page)
    assert page._quality_filter == ""
    assert page._quality_chips[""].isChecked()
    assert not page.seeds_chip.isChecked()
    assert page.filter_input.text() == ""
    assert page.exclude_input.text() == ""
    assert page.size_combo.currentData() == ""
    assert page._checked_providers() is None
    page.close()
    page.deleteLater()


def test_filter_bar_combines_text_size_providers(app, tmp_path, monkeypatch):
    """Lot B : la barre de filtres combine texte, taille et sources via filter_streams."""
    from PySide6.QtCore import Qt as _Qt
    monkeypatch.setattr("pitare.ui.media_detail_page.default_config_dir", lambda: tmp_path)
    page = MediaDetailPage(client=StubClient())
    page._view = "streams"
    page.streams = _streams_fixture()
    page._render_streams_table()
    assert len(page._filtered_streams()) == 3
    page.filter_input.setText("ranma")
    assert [s.uri for s in page._filtered_streams()] == ["magnet:?xt=1", "magnet:?xt=2"]
    page.filter_input.setText("")
    page.size_combo.setCurrentIndex(page.size_combo.findText(">2 Go"))
    assert [s.uri for s in page._filtered_streams()] == ["magnet:?xt=3"]
    page.size_combo.setCurrentIndex(0)
    # décoche RuTor dans la combo multi-sources
    model = page.providers_combo.model()
    for i in range(model.rowCount()):
        it = model.item(i)
        if it.text() == "RuTor":
            it.setCheckState(_Qt.CheckState.Unchecked)
    assert [s.uri for s in page._filtered_streams()] == ["magnet:?xt=1", "magnet:?xt=3"]
    page.close()
    page.deleteLater()


def test_streams_context_menu_actions(app, tmp_path, monkeypatch):
    """Lot B : menu contextuel enrichi (6 actions avec data)."""
    monkeypatch.setattr("pitare.ui.media_detail_page.default_config_dir", lambda: tmp_path)
    page = MediaDetailPage(client=StubClient())
    stream = TorrentResult(title="X", uri="magnet:?xt=9", quality="1080p", size=1024**3, seeders=42, source="LimeTorrents")
    menu = page._build_streams_context_menu(stream)
    datas = [a.data() for a in menu.actions() if a.data()]
    assert datas == ["play", "queue", "magnet", "title", "page", "exclude"]
    page.close()
    page.deleteLater()


def test_exclude_provider_persists_and_filters(app, tmp_path, monkeypatch):
    """Lot B : exclure une source la persiste et la filtre immédiatement."""
    from pitare.providers import policy
    from pitare.config import load_settings
    monkeypatch.setattr("pitare.config.default_config_dir", lambda: tmp_path)
    assert policy.exclude_provider("RuTor") is True
    assert policy.exclude_provider("RuTor") is False  # idempotent
    assert "RuTor" in load_settings(tmp_path / "settings.json").disabled_providers
    assert policy.provider_home_url("LimeTorrents") == "https://www.limetorrents.lol"
    assert policy.provider_home_url("Inconnue") is None
    monkeypatch.setattr("pitare.ui.media_detail_page.default_config_dir", lambda: tmp_path)
    page = MediaDetailPage(client=StubClient())
    page._view = "streams"
    page.streams = _streams_fixture()
    page._render_streams_table()
    assert len(page._filtered_streams()) == 3
    page._excluded_sources = {"RuTor"}
    assert [s.uri for s in page._filtered_streams()] == ["magnet:?xt=1", "magnet:?xt=3"]
    page.close()
    page.deleteLater()


def test_stream_row_no_actions_column_context_menu_covers_play(app, tmp_path, monkeypatch):
    """2026-12-16 : plus de colonne actions inline ; le clic droit couvre play/queue."""
    from PySide6.QtCore import Qt as _Qt
    monkeypatch.setattr("pitare.ui.media_detail_page.default_config_dir", lambda: tmp_path)
    page = MediaDetailPage(client=StubClient())
    page._view = "streams"
    page.streams = _streams_fixture()
    page._render_streams_table()
    assert page.streams_table.columnCount() == 7  # 6 colonnes métier + rang caché
    stream = page.streams_table.item(0, 0).data(_Qt.ItemDataRole.UserRole)
    menu = page._build_streams_context_menu(stream)
    datas = [a.data() for a in menu.actions() if a.data()]
    assert "play" in datas and "queue" in datas
    page.close()
    page.deleteLater()


def test_quality_cell_plain_text_no_chip(app, tmp_path, monkeypatch):
    """2026-12-16 : la colonne qualité affiche le texte dans l'item, sans pastille
    cellWidget (les superpositions item+chip produisaient des caractères illisibles)."""
    monkeypatch.setattr("pitare.ui.media_detail_page.default_config_dir", lambda: tmp_path)
    page = MediaDetailPage(client=StubClient())
    page._view = "streams"
    page.streams = _streams_fixture()
    page._render_streams_table()
    it = page.streams_table.item(0, 2)
    assert it is not None and it.text() == "1080p"
    assert page.streams_table.cellWidget(0, 2) is None
    page.close()
    page.deleteLater()


_SKELETON_ROLE = None  # set below via import


def test_streams_skeleton_while_loading(app, tmp_path, monkeypatch):
    """Lot B : 5 lignes skeleton pendant le chargement sans résultat."""
    from PySide6.QtCore import Qt as _Qt
    monkeypatch.setattr("pitare.ui.media_detail_page.default_config_dir", lambda: tmp_path)
    page = MediaDetailPage(client=StubClient())
    page._view = "streams"
    page.streams = []
    page._list_state = "loading"
    page._render_streams_table()
    assert page.streams_table.rowCount() == 5
    assert page.streams_table.item(0, 0).data(_Qt.ItemDataRole.UserRole + 2) == "skeleton"
    page.close()
    page.deleteLater()


def test_streams_empty_state_with_retry(app, tmp_path, monkeypatch):
    """Lot B : état vide « N sources indisponibles » + bouton Réessayer."""
    monkeypatch.setattr("pitare.ui.media_detail_page.default_config_dir", lambda: tmp_path)
    page = MediaDetailPage(client=StubClient())
    page._view = "streams"
    page.streams = []
    page._list_state = "ready"
    page._render_streams_table()
    assert page.streams_table.rowCount() == 0
    assert page.streams_empty.isVisibleTo(page) or page.streams_empty.isVisible()
    assert page.streams_retry_btn.isVisibleTo(page) or page.streams_retry_btn.isVisible()
    # retry réémet la recherche sur la fiche courante (dernier média de la pile)
    current = TorrentResult(title="Film A", uri="magnet:a", media_type="movie", extra={"tmdb_id": 1})
    page._stack = [("media", current)]
    called = []
    page.show_media = lambda media, preserve_history=False: called.append((media, preserve_history))
    page.streams_retry_btn.click()
    assert called == [(current, False)]
    page.close()
    page.deleteLater()


def test_streams_retry_uses_current_episode_not_stale_detail_media(app, tmp_path, monkeypatch):
    """Réessayer sur une série relance l'épisode courant (jamais le dernier fetch
    de détail d'un film précédent resté en mémoire)."""
    class RetryClient(StubClient):
        def __init__(self):
            super().__init__()
            self.multi_calls = []

        def show(self, tmdb_id, lang=None):
            return {"seasons": [{"season_number": 1, "episode_count": 3}]}

        def season(self, tmdb_id, number):
            return {"season_number": number, "episodes": [
                {"episode_number": 1, "name": "Pilot", "overview": "", "air_date": ""},
            ]}

        def streams_progressive_multi(self, title, season, episode, **kwargs):
            self.multi_calls.append((title, season, episode))
            return []

    monkeypatch.setattr("pitare.ui.media_detail_page.default_config_dir", lambda: tmp_path)
    client = RetryClient()
    page = MediaDetailPage(client=client)
    page.show_media(_show_result())
    _wait_workers(page)
    page.open_season(1)
    _wait_workers(page)
    page.open_episode(1, 1)
    _wait_workers(page)
    page._detail_media = TorrentResult(
        title="Ancien film", uri="", media_type="movie", extra={"tmdb_id": 999},
    )
    page._on_streams_retry()
    _wait_workers(page)
    assert client.multi_calls == [("Game of Thrones", 1, 1), ("Game of Thrones", 1, 1)]
    assert page.current_title() == "Game of Thrones"
    assert page.current_episode == (1, 1)
    page.close()
    page.deleteLater()


def _many_streams(n=16, providers=("P0", "P1", "P2")):
    return [
        TorrentResult(title=f"Titre {i} S01E01 1080p", uri=f"magnet:?xt={i}", quality="1080p",
                      size=(i + 1) * 100 * 1024**2, seeders=100 - i, source=providers[i % len(providers)])
        for i in range(n)
    ]


def test_streams_never_grouped_by_provider(app, tmp_path, monkeypatch):
    """2026-12-16 : plus de groupage par source, même avec >15 résultats / >2 sources."""
    from PySide6.QtCore import Qt as _Qt
    monkeypatch.setattr("pitare.ui.media_detail_page.default_config_dir", lambda: tmp_path)
    page = MediaDetailPage(client=StubClient())
    page._view = "streams"
    page.streams = _many_streams()
    page._streams_sort_col = 6  # tri par défaut = pertinence
    page._render_streams_table()
    group_role = _Qt.ItemDataRole.UserRole + 3

    def group_rows():
        return [r for r in range(page.streams_table.rowCount())
                if page.streams_table.item(r, 0) is not None
                and page.streams_table.item(r, 0).data(group_role)]

    assert group_rows() == []
    assert page.streams_table.rowCount() == 16  # toutes les lignes sont des streams
    # tri sur une autre colonne -> toujours plat
    page._streams_sort_col = 2
    page._render_streams_table()
    assert group_rows() == []
    assert page.streams_table.rowCount() == 16
    page.close()
    page.deleteLater()


def test_streams_columns_hideable_and_persisted(app, tmp_path, monkeypatch):
    """Lot C : menu clic droit en-tête masque des colonnes, persisté dans streams_columns."""
    from pitare.config import load_settings
    monkeypatch.setattr("pitare.ui.media_detail_page.default_config_dir", lambda: tmp_path)
    monkeypatch.setattr("pitare.config.default_config_dir", lambda: tmp_path)
    page = MediaDetailPage(client=StubClient())
    page._view = "streams"
    page.streams = _streams_fixture()
    page._render_streams_table()
    assert not page.streams_table.isColumnHidden(3)  # Taille visible par défaut
    menu = page._build_streams_header_menu()
    acts = {a.data(): a for a in menu.actions() if a.data() is not None}
    assert set(acts) == {0, 1, 2, 3, 4, 5}  # rang (6) jamais masquable, plus de colonne actions (7)
    acts[3].setChecked(False)  # décoche "Taille"
    page._apply_header_menu(menu)
    assert page.streams_table.isColumnHidden(3)
    cols = load_settings(tmp_path / "settings.json").streams_columns
    assert "size" not in cols and "title" in cols
    page.close()
    page.deleteLater()


def test_streams_columns_restored_on_start(app, tmp_path, monkeypatch):
    """Lot C : les colonnes masquées la veille sont restaurées au démarrage."""
    from pitare.config import Settings, save_settings
    monkeypatch.setattr("pitare.ui.media_detail_page.default_config_dir", lambda: tmp_path)
    monkeypatch.setattr("pitare.config.default_config_dir", lambda: tmp_path)
    st = Settings()
    st.streams_columns = ["title", "episode", "quality", "seeders", "source"]  # size masquée
    save_settings(st, tmp_path / "settings.json")
    page = MediaDetailPage(client=StubClient())
    assert page.streams_table.isColumnHidden(3)
    assert not page.streams_table.isColumnHidden(4)
    page.close()
    page.deleteLater()
