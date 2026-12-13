"""Genere les captures d'ecran de toutes les vues de Pitare (Qt offscreen).

L'API du daemon est stubbee localement (resultats de sources libres de droits),
l'UI Qt est 100% reelle. Usage :
    QT_QPA_PLATFORM=offscreen python3 scripts/capture_screenshots.py
Sortie : docs/screenshots/*.png
"""

from __future__ import annotations

import json
import os
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))
OUT = REPO / "docs" / "screenshots"

from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtWidgets import QApplication, QTabWidget  # noqa: E402

from pitare.config import Settings  # noqa: E402
from pitare.daemon.client import ElementumClient  # noqa: E402
from pitare.media import video_files  # noqa: E402
from pitare.player import Player  # noqa: E402
from pitare.ui.episode_dialog import EpisodeDialog  # noqa: E402
from pitare.ui.main_window import MainWindow  # noqa: E402
from pitare.ui.theme import stylesheet  # noqa: E402

MEDIA = {"items": [
    {"type": "movie", "tmdb_id": 1, "title": "Big Buck Bunny (2008) - Blender Open Movie", "year": 2008, "genre_ids": [28, 12]},
    {"type": "movie", "tmdb_id": 2, "title": "Sintel (2010) - Blender Open Movie", "year": 2010, "genre_ids": [10759]},
    {"type": "movie", "tmdb_id": 3, "title": "Tears of Steel (2012) - Blender Open Movie", "year": 2012, "genre_ids": [28]},
    {"type": "movie", "tmdb_id": 4, "title": "Big Buck Bunny (2008) - version courte", "year": 2008, "genre_ids": [35]},
    {"type": "movie", "tmdb_id": 5, "title": "Debian 13.2.0 amd64 netinst ISO", "year": 2025, "genre_ids": [16]},
]}

STREAMS = [
    {"uri": "magnet:?xt=urn:btih:bbb", "name": "Big Buck Bunny 2008 1080p BluRay",
     "provider": "Internet Archive", "size_bytes": 1_500_000_000, "seeds": 412,
     "resolution": "1080p", "info_hash": "bbb"},
    {"uri": "magnet:?xt=urn:btih:sintel", "name": "Sintel 2010 720p",
     "provider": "Internet Archive", "size_bytes": 888_000_000, "seeds": 356,
     "resolution": "720p", "info_hash": "sintel"},
    {"uri": "magnet:?xt=urn:btih:tos", "name": "Tears of Steel 2012 2160p",
     "provider": "Internet Archive", "size_bytes": 4_200_000_000, "seeders": 289,
     "resolution": "4K", "info_hash": "tos"},
    {"uri": "magnet:?xt=urn:btih:bbb2", "name": "Big Buck Bunny 2008 version courte 720p",
     "provider": "Public Domain Movies", "size_bytes": 350_000_000, "seeds": 198,
     "resolution": "720p", "info_hash": "bbb2"},
    {"uri": "magnet:?xt=urn:btih:deb", "name": "Debian 13.2.0 amd64 netinst ISO",
     "provider": "Distributions Linux", "size_bytes": 900_000_000, "seeders": 1520,
     "resolution": None, "info_hash": "deb"},
]

TORRENTS = [
    {"info_hash": "bbb", "name": "Big Buck Bunny 1080p", "progress": 0.42,
     "download_rate": 2_400_000, "upload_rate": 120_000, "seeds": 412, "state": "downloading"},
    {"info_hash": "sintel", "name": "Sintel 720p", "progress": 0.05,
     "download_rate": 800_000, "upload_rate": 0, "seeds": 356, "state": "downloading"},
]

FILES = [
    {"index": 0, "name": "S01E01.mkv", "size_bytes": 400_000_000},
    {"index": 1, "name": "S01E02.mkv", "size_bytes": 420_000_000},
    {"index": 2, "name": "S01E03.mkv", "size_bytes": 390_000_000},
    {"index": 3, "name": "notes.txt", "size_bytes": 2048},
]


class Stub(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _json(self, obj):
        body = json.dumps(obj).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        path = self.path.split("?")[0]
        if path == "/api/system/info" or path == "/status":
            self._json({"version": "stub", "settings_source": "file"})
        elif path == "/api/search":
            # search_page (meta MediaItemPage) : total_pages=2 -> bouton « Voir plus » visible
            self._json(dict(MEDIA, page=1, limit=20, total_pages=2,
                            total_results=len(MEDIA["items"]) + 15))
        elif path == "/api/search/torrents":
            self._json(STREAMS)
        elif "/lists/" in path:
            # liste paginée (list_page / trakt_page) : meta MediaItemPage
            self._json(dict(MEDIA, page=1, limit=100, total_pages=1,
                            total_results=len(MEDIA["items"])))
        elif path == "/api/discover/params":
            # patch 0004 : capacités discover (with_keywords + air_date.* côté shows)
            self._json({"movies": ["with_genres", "with_original_language", "with_origin_country",
                                   "with_keywords", "without_keywords", "vote_average.gte", "vote_count.gte",
                                   "date.gte", "date.lte", "sort_by", "page", "limit", "lang", "with_cast"],
                        "shows": ["with_genres", "with_original_language", "with_origin_country",
                                  "with_keywords", "without_keywords", "vote_average.gte", "vote_count.gte",
                                  "date.gte", "date.lte", "air_date.gte", "air_date.lte",
                                  "sort_by", "page", "limit", "lang"]})
        elif path.endswith("/discover"):
            # patch 0003/0004 : /api/{movies|shows}/discover — 404 pour shows SANS with_keywords
            # (montre le fallback by_genre, capture 07h) ; 200 avec items sinon (movies, ou
            # shows avec with_keywords = liste TMDB anime, capture 07j)
            if "/shows/" in path and "with_keywords" not in self.path:
                body = json.dumps({"error": "not found"}).encode()
                self.send_response(404)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            else:
                self._json(dict(MEDIA, page=1, limit=24, total_pages=3,
                                total_results=70))
        elif path.endswith("/genres"):
            if "/shows/" in path:
                self._json([{"id": 16, "name": "Animation"}, {"id": 10759, "name": "Action & Aventure"},
                            {"id": 18, "name": "Drame"}, {"id": 35, "name": "Comédie"},
                            {"id": 10765, "name": "Info"}])
            else:
                self._json([{"id": 28, "name": "Action"}, {"id": 12, "name": "Aventure"}, {"id": 18, "name": "Drame"},
                            {"id": 35, "name": "Comédie"}, {"id": 16, "name": "Animation"}])
        elif "/seasons/" in path:
            self._json({"season_number": 1, "name": "Season 1", "episodes": [
                {"tmdb_id": 101, "season_number": 1, "episode_number": 1, "name": "Pilot"},
                {"tmdb_id": 102, "season_number": 1, "episode_number": 2, "name": "Second"},
            ]})
        elif path.startswith("/api/shows/"):
            self._json({"type": "show", "tmdb_id": 1, "title": "Serie demo",
                        "seasons": [{"season_number": 1, "name": "Season 1", "episode_count": 2}],
                        "number_of_seasons": 1})
        elif path.startswith("/api/movies/") and "/streams" not in path:
            self._json({"type": "movie", "tmdb_id": 1, "title": "Big Buck Bunny (2008)", "year": 2008,
                        "runtime": 10, "tagline": "A giant rabbit takes revenge.",
                        "cast": [{"tmdb_id": 819, "name": "Edward Norton", "character": "Narrator", "profile": None},
                                 {"tmdb_id": 287, "name": "Brad Pitt", "character": "Tyler Durden", "profile": None}],
                        "videos": [{"name": "Official Trailer", "site": "YouTube", "key": "vKQi3bBA1y8", "type": "Trailer", "language": "en"}],
                        "genres": ["Drame"], "rating": 8.4, "overview": "Un film de demo."})
        elif "/streams" in path:
            self._json(STREAMS)
        elif path == "/api/torrents":
            self._json(TORRENTS)
        elif path.startswith("/api/playback/"):
            self._json({"id": "abc123", "state": "ready", "buffer_progress": 42.0,
                        "stream_url": "http://127.0.0.1:7070/api/stream/abc123/0?sig=stub"})
        else:
            self._json({})

    def do_POST(self):
        if self.path.startswith("/api/playback"):
            self.send_response(201)
            body = json.dumps({"id": "abc123", "state": "ready", "buffer_progress": 42.0,
                               "stream_url": "http://127.0.0.1:7070/api/stream/abc123/0?sig=stub"}).encode()
        else:
            body = b"{}"
            self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


def pump(app, n=20):
    for _ in range(n):
        app.processEvents()


def _retheme_cards(tab):
    """Re-emet les vignettes pour recomposer les cartes avec le thème courant (F12)."""
    from PySide6.QtCore import Qt

    maps = [m for m in (getattr(tab, "_home_thumb_items", None), getattr(tab, "_thumb_items", None),
                         getattr(tab, "_local_thumb_items", None), getattr(tab, "_anime_thumb_items", None)) if m]
    for m in maps:
        for key, item in list(m.items()):
            data = item.data(Qt.ItemDataRole.UserRole)
            title = getattr(data, "title", None) or (data.get("last_title") or data.get("title") if isinstance(data, dict) else None) or key
            tab.loader.request(key, None, title)


def wait_worker(worker, timeout=5000, extra=None):
    for w in [worker, extra]:
        if w is not None and w.isRunning():
            w.wait(timeout)
    QApplication.instance().processEvents()


def wait_search(tab, timeout=8000):
    """Attend la fin des workers de la recherche unifiée (tmdb + anime + torrents)."""
    deadline = time.monotonic() + timeout / 1000
    while tab._workers and time.monotonic() < deadline:
        for w in list(tab._workers.values()):
            if w.isRunning():
                w.wait(200)
        QApplication.instance().processEvents()
    QApplication.instance().processEvents()


def main() -> int:
    server = HTTPServer(("127.0.0.1", 7070), Stub)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    OUT.mkdir(parents=True, exist_ok=True)

    app = QApplication([])
    app.setStyle("Fusion")
    app.setStyleSheet(stylesheet("dark"))

    settings = Settings(daemon_port=7070)
    # 00: splash avec le logo vectoriel embarque (accent par defaut des settings)
    from pitare.ui.splash import _splash_pixmap
    _splash_pixmap(settings.accent_color).save(str(OUT / "00-splash.png"))

    client = ElementumClient(port=7070)
    # AniList stubbe : pas d'appel reseau pendant les captures
    import pitare.ui.anime_tab as anime_tab_mod
    from pitare.anime import AnimeEntry

    _fake_anime = [
        AnimeEntry(anilist_id=i, title=f"Anime demo {i}", year=2024, episodes=12,
                   score=8.0 + i / 10, genres=["Action"], cover="")
        for i in range(1, 13)
    ]
    anime_tab_mod.browse_anime = lambda *a, **k: list(_fake_anime)
    anime_tab_mod.browse_anime_page = lambda *a, **k: (list(_fake_anime), False, len(_fake_anime))
    anime_tab_mod.genre_collection = lambda *a, **k: ["Action", "Adventure", "Comedy", "Drama", "Fantasy"]
    # recherche unifiée : AniList stubbé aussi dans l'onglet recherche
    import pitare.ui.search_tab as search_tab_mod

    search_tab_mod.search_anime = lambda *a, **k: list(_fake_anime[:6])
    window = MainWindow(settings, client, Player("mpv"))
    window.resize(1360, 900)
    window.show()
    pump(app)
    window.grab().save(str(OUT / "01-main-window.png"))

    # 22: sidebar en rail replié (R12) + badges (R13)
    window.sidebar.set_collapsed(True)
    window.sidebar.set_badge(4, "2")
    window.sidebar.set_badge(5, "1")
    pump(app, 40)
    window.grab().save(str(OUT / "22-sidebar-rail.png"))
    window.sidebar.set_badge(4, None)
    window.sidebar.set_badge(5, None)
    window.sidebar.set_collapsed(False)
    pump(app)

    # 20: command palette ouverte avec résultats live
    from pitare.ui.command_palette import CommandPalette
    pal = CommandPalette(window)
    pal.edit.setText("big buck")
    pal.show()
    pump(app)
    pal._run_search()
    deadline = time.monotonic() + 8
    while pal._workers and time.monotonic() < deadline:
        for w in list(pal._workers.values()):
            if w.isRunning():
                w.wait(100)
        pump(app, 10)
    pump(app, 60)
    # la palette est une fenêtre top-level : on capture tout l'écran, pas seulement la fenêtre
    app.primaryScreen().grabWindow(0).save(str(OUT / "20-command-palette.png"))
    pal.close()

    window._on_global_search("Big Buck Bunny")
    wait_search(window.search_tab)
    pump(app)
    window.grab().save(str(OUT / "02-search-results.png"))


    # 21: skeletons shimmer pendant le chargement (simulé, avant toute recherche)
    window.search_tab._set_loading(True, "Recherche…")
    pump(app, 30)
    window.grab().save(str(OUT / "21-search-loading.png"))
    window.search_tab._set_loading(False)

    # 03: fiche ouverte plein ecran (film -> streams)
    if window.search_tab.grid.count():
        window.search_tab.grid.setCurrentRow(0)
        window.search_tab._on_open_media()
        wait_worker(window.detail_page._worker, 8000, getattr(window.detail_page, '_detail_worker', None))
        pump(app, 60)
    window.grab().save(str(OUT / "03-search-detail.png"))
    window._on_detail_back()
    pump(app)

    # 04/05 : onglet Paramètres (index 7 du stack, row 6 de la sidebar)
    window.sidebar.set_current(6)
    pump(app, 30)
    # scroll en bas du panneau : montre la section Comportement (bouton « Vider le cache »)
    from PySide6.QtWidgets import QScrollArea

    settings_scroll = window.settings_view.findChild(QScrollArea, "settingsScroll")
    if settings_scroll is not None:
        settings_scroll.ensureWidgetVisible(window.settings_view.cache_clear_btn)
        pump(app, 30)
    window.grab().save(str(OUT / "04-settings.png"))
    window.sidebar.set_current(0)
    pump(app)

    # (capture « 06-theme-light » supprimée : thème clair retiré le 2026-12-13, dark seul)

    window.sidebar.set_current(1)
    wait_worker(window.films._worker, extra=window.films._genre_worker)
    pump(app, 120)
    window.grab().save(str(OUT / "07-films.png"))

    # 07f: films, volet latéral des filtres ouvert
    window.films.filters_btn.setChecked(True)
    pump(app, 120)
    window.grab().save(str(OUT / "07f-films-filter-drawer.png"))

    # 07e: onglet Séries (shows TMDB)
    window.sidebar.set_current(2)
    wait_worker(window.series._worker, extra=window.series._genre_worker)
    pump(app, 120)
    window.grab().save(str(OUT / "07e-series.png"))

    # 07g: films, panneau « Découverte avancée » ouvert -> /api/movies/discover (stub 200)
    window.sidebar.set_current(1)
    wait_worker(window.films._worker, extra=window.films._genre_worker)
    pump(app, 30)
    window.films.filters_btn.setChecked(True)  # volet ouvert : le panneau avancé est dedans
    window.films.adv_btn.setChecked(True)
    window.films._set_checked_genres([28, 12], mode="|")
    window.films.adv_sort.setCurrentIndex(window.films.adv_sort.findData("vote_average.desc"))
    window.films.adv_rating.setValue(7)
    window.films._apply_advanced()
    wait_worker(window.films._worker, 8000)
    pump(app, 120)
    window.grab().save(str(OUT / "07g-films-advanced.png"))
    window.films._set_checked_genres([])
    window.films.adv_sort.setCurrentIndex(0)
    window.films.adv_rating.setValue(0)
    window.films.adv_btn.setChecked(False)
    window.films._apply_advanced()
    wait_worker(window.films._worker, 8000)
    pump(app, 60)

    # 07h: séries, panneau avancé -> /api/shows/discover en 404 (stub) -> fallback by_genre
    window.sidebar.set_current(2)
    wait_worker(window.series._worker, extra=window.series._genre_worker)
    pump(app, 30)
    window.series.filters_btn.setChecked(True)
    window.series.adv_btn.setChecked(True)
    window.series._set_checked_genres([10759], mode="|")
    window.series._apply_advanced()
    wait_worker(window.series._worker, 8000)
    pump(app, 120)
    window.grab().save(str(OUT / "07h-series-advanced-fallback.png"))
    window.series._set_checked_genres([])
    window.series.adv_btn.setChecked(False)
    window.series._apply_advanced()
    wait_worker(window.series._worker, 8000)
    pump(app, 60)
    window.films.filters_btn.setChecked(False)
    window.series.filters_btn.setChecked(False)
    window.sidebar.set_current(1)
    pump(app)

    # 07b: films, fiche serie -> saisons plein ecran
    from pitare.daemon.client import TorrentResult
    show = TorrentResult(title="Serie demo", uri="", media_type="show", extra={"tmdb_id": 1})
    window._show_detail(show)
    wait_worker(window.detail_page._worker, 8000, getattr(window.detail_page, '_detail_worker', None))
    pump(app, 60)
    window.grab().save(str(OUT / "07b-catalogue-seasons.png"))
    # 07d: meme fiche, saison ouverte -> liste des episodes
    if window.detail_page.list_area.count():
        window.detail_page._on_item_clicked(window.detail_page.list_area.item(0))
        wait_worker(window.detail_page._worker, 8000, getattr(window.detail_page, '_detail_worker', None))
        pump(app, 60)
        window.grab().save(str(OUT / "07d-detail-episodes.png"))

    # 07f: episode ouvert -> streams (le junk d'autres episodes est filtre) + breadcrumb SxxEyy
    _streams_backup = list(STREAMS)
    globals()["STREAMS"] = [
        {"uri": "magnet:?xt=urn:btih:" + "a" * 40, "name": "Serie demo S01E01 1080p WEB-DL", "provider": "StubA", "size_bytes": 1_000_000_000, "seeds": 120, "resolution": "1080p", "info_hash": "a" * 40},
        {"uri": "magnet:?xt=urn:btih:" + "b" * 40, "name": "Serie demo - The Final Season - 27 VOSTFR [WEB 1080p]", "provider": "StubB", "size_bytes": 1_300_000_000, "seeds": 67, "resolution": "1080p", "info_hash": "b" * 40},
        {"uri": "magnet:?xt=urn:btih:" + "c" * 40, "name": "Serie demo - The Final Season - 27 VOSTFR [WEB 1080p]", "provider": "StubC", "size_bytes": 900_000_000, "seeds": 50, "resolution": "1080p", "info_hash": "c" * 40},
        {"uri": "magnet:?xt=urn:btih:" + "d" * 40, "name": "Serie demo Saison 1 complete 1080p", "provider": "StubD", "size_bytes": 8_000_000_000, "seeds": 30, "resolution": "1080p", "info_hash": "d" * 40},
    ]
    if window.detail_page.list_area.count():
        window.detail_page._on_item_clicked(window.detail_page.list_area.item(0))  # episode 1
        wait_worker(window.detail_page._worker, 8000, getattr(window.detail_page, '_detail_worker', None))
        pump(app, 60)
        window.grab().save(str(OUT / "07f-detail-episode-streams.png"))
    globals()["STREAMS"] = _streams_backup
    window._on_detail_back()
    pump(app)

    # 07c: onglet anime (AniList stubbe)
    window.sidebar.set_current(3)
    wait_worker(window.anime_tab._worker, 8000)
    pump(app, 120)
    window.grab().save(str(OUT / "07c-anime.png"))

    # 07i: onglet anime, volet latéral des filtres ouvert (overlay)
    window.anime_tab.filters_btn.setChecked(True)
    window.anime_tab.advanced_btn.setChecked(True)  # panneau avancé : GenrePicker chips visible
    window.anime_tab._set_checked_genres(["Action"])  # chip cochée en accent pour la capture
    wait_worker(window.anime_tab._worker, 8000)
    pump(app, 120)
    window.grab().save(str(OUT / "07i-anime-filter-drawer.png"))
    window.anime_tab._set_checked_genres([])
    window.anime_tab.advanced_btn.setChecked(False)
    window.anime_tab.filters_btn.setChecked(False)
    pump(app, 60)

    # 07j: onglet anime, liste TMDB « Sorties récentes » (patch 0004 : /api/discover/params
    # + /api/shows/discover 200 quand with_keywords est présent ; filtres AniList grisés)
    tmdb_idx = [k for k, *_ in anime_tab_mod.LISTS].index("anime.list.tmdb_recent")
    window.anime_tab.list_filter.setCurrentIndex(tmdb_idx)
    wait_worker(window.anime_tab._worker, 8000)
    pump(app, 120)
    # filtres TMDB actifs pour la capture : volet ouvert, année 2024 + note >= 8 + Action exclu
    tab = window.anime_tab
    tab.filters_btn.setChecked(True)
    tab.year_filter.setCurrentIndex(tab.year_filter.findText("2024"))
    tab.rating_filter.setCurrentIndex(tab.rating_filter.findData(8.0))
    wait_worker(tab._worker, 8000)
    tab.genre_picker.set_mode("not")
    tab.genre_picker.set_checked([10759])  # Action & Aventure (id TMDB, stub genres shows)
    wait_worker(tab._worker, 8000)
    pump(app, 150)
    window.grab().save(str(OUT / "07j-anime-tmdb.png"))
    tab.filters_btn.setChecked(False)
    tab.year_filter.setCurrentIndex(0)
    tab.rating_filter.setCurrentIndex(0)
    tab.genre_picker.set_mode("in")
    tab.genre_picker.set_checked([])
    wait_worker(tab._worker, 8000)
    pump(app, 60)
    window.anime_tab.list_filter.setCurrentIndex(0)
    wait_worker(window.anime_tab._worker, 8000)
    pump(app, 60)

    d = EpisodeDialog("Ma serie S01", video_files(FILES))
    d.show()
    pump(app, 10)
    d.grab().save(str(OUT / "08-episode-picker.png"))
    d.close()

    # 09: onglet recherche avec panneau de detail
    window.sidebar.set_current(0)
    pump(app, 30)
    window.grab().save(str(OUT / "09-search-panel.png"))

    # 10: mini-lecteur en lecture
    window.mini.show_track("Big Buck Bunny (2008)")
    window.mini.set_progress(0.42)
    window.mini.set_time(83, 1234)
    window.mini.set_playing(True)
    pump(app, 10)
    window.grab().save(str(OUT / "10-mini-player.png"))
    window.mini.setVisible(False)

    # 11: telechargements (wait_worker sur le poll pour des lignes presentes, capture deterministe)
    window.sidebar.set_current(4)
    wait_worker(getattr(window.downloads, "_poll_worker", None), 8000)
    pump(app, 10)
    window.grab().save(str(OUT / "11-downloads.png"))

    # 12: bibliothèque (en cours / favoris / suivi)
    window.library.record_play("magnet:?xt=urn:btih:bbb", "Big Buck Bunny (2008) - Blender Open Movie", 0.42,
                               extra={"media_key": "tmdb:movie:1", "tmdb_id": 1})
    window.library.set_favorite("tmdb:movie:550", True, title="Fight Club", kind="movie", tmdb_id=550)
    window.library.set_tracking("tmdb:tv:1399", True, title="Game of Thrones", kind="tv", tmdb_id=1399)
    window.library.mark_episode_watched("tmdb:tv:1399", 1, 1)
    window.sidebar.set_current(5)
    pump(app, 10)
    window.grab().save(str(OUT / "12-library.png"))

    # 13: mode TV + accent personnalise
    app.setStyleSheet(stylesheet("dark", "#ff7043", "comfortable", True))
    window.sidebar.set_current(0)
    pump(app, 10)
    window.grab().save(str(OUT / "13-tv-accent.png"))
    app.setStyleSheet(stylesheet("dark"))  # retour au thème par défaut pour la suite
    pump(app, 10)

    # 14: panneau du catalogue (saisons d'une serie)
    window.sidebar.set_current(1)
    pump(app, 30)
    window.grab().save(str(OUT / "14-catalogue-panel.png"))

    # 15: recherche unifiée "dune" — sections médias/anime + table brute de torrents
    window.sidebar.set_current(0)
    pump(app, 10)
    window._on_global_search("dune")
    wait_search(window.search_tab, 8000)
    pump(app, 80)
    window.grab().save(str(OUT / "15-search-raw.png"))
    pump(app, 10)

    # 16: overlay de chargement (spinner + stats live)
    window._show_busy("Chargement : Big Buck Bunny (2008)\nBuffer 42% · 2,3 Mo/s · 12 peers · 54 seeds")
    pump(app, 20)
    window.grab().save(str(OUT / "16-busy-overlay.png"))
    window._hide_busy()
    pump(app)

    # 17: pile de toasts (qWait reel : laisse le fondu 180 ms se terminer,
    # sinon les toasts restent à opacity 0 et la capture ne les montre pas)
    window.notify("Lecture lancée : Big Buck Bunny (2008)", "success")
    window.notify("Ajouté à la file : Sintel (2010)", "info")
    window.notify("Échec du téléchargement d'un sous-titre", "error")
    pump(app, 30)
    from PySide6.QtTest import QTest

    QTest.qWait(400)
    window.grab().save(str(OUT / "17-toasts.png"))
    window.toasts.hide()
    pump(app)

    # 18: onglet anime, panneau avancé ouvert
    window.sidebar.set_current(3)
    wait_worker(window.anime_tab._worker, 8000)
    window.anime_tab.filters_btn.setChecked(True)  # volet ouvert : le panneau avancé est dedans
    window.anime_tab.advanced_btn.setChecked(True)
    pump(app, 60)
    window.grab().save(str(OUT / "18-anime-advanced.png"))
    window.anime_tab.advanced_btn.setChecked(False)
    window.anime_tab.filters_btn.setChecked(False)

    # 19: hover sur la première carte de la grille
    window.sidebar.set_current(0)
    window._on_global_search("Big Buck Bunny")
    wait_search(window.search_tab, 8000)
    pump(app, 80)
    from PySide6.QtTest import QTest
    if window.search_tab.grid.count():
        rect = window.search_tab.grid.visualItemRect(window.search_tab.grid.item(0))
        QTest.mouseMove(window.search_tab.grid.viewport(), rect.center())
        pump(app, 10)
    window.grab().save(str(OUT / "19-card-hover.png"))

    server.shutdown()
    print(f"{len(list(OUT.glob('*.png')))} captures dans {OUT}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
