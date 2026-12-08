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
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))
OUT = REPO / "docs" / "screenshots"

from PySide6.QtWidgets import QApplication, QTabWidget  # noqa: E402

from pitare.config import Settings  # noqa: E402
from pitare.daemon.client import ElementumClient  # noqa: E402
from pitare.media import video_files  # noqa: E402
from pitare.player import Player  # noqa: E402
from pitare.ui.episode_dialog import EpisodeDialog  # noqa: E402
from pitare.ui.main_window import MainWindow  # noqa: E402
from pitare.ui.providers_dialog import ProvidersDialog  # noqa: E402
from pitare.ui.settings_dialog import SettingsDialog  # noqa: E402
from pitare.ui.theme import stylesheet  # noqa: E402

RESULTS = {
    "results": [
        {"title": "Big Buck Bunny (2008) - Blender Open Movie", "uri": "magnet:?xt=urn:btih:bbb",
         "quality": "1080p", "size": 1_500_000_000, "seeders": 412, "source": "Internet Archive", "type": "movie"},
        {"title": "Sintel (2010) - Blender Open Movie", "uri": "magnet:?xt=urn:btih:sintel",
         "quality": "720p", "size": 888_000_000, "seeders": 356, "source": "Internet Archive", "type": "movie"},
        {"title": "Tears of Steel (2012) - Blender Open Movie", "uri": "magnet:?xt=urn:btih:tos",
         "quality": "2160p", "size": 4_200_000_000, "seeders": 289, "source": "Internet Archive", "type": "movie"},
        {"title": "Big Buck Bunny (2008) - version courte", "uri": "magnet:?xt=urn:btih:bbb2",
         "quality": "720p", "size": 350_000_000, "seeders": 198, "source": "Public Domain Movies", "type": "movie"},
        {"title": "Debian 13.2.0 amd64 netinst ISO", "uri": "magnet:?xt=urn:btih:deb",
         "quality": "ISO", "size": 900_000_000, "seeders": 1520, "source": "Distributions Linux", "type": "other"},
    ]
}

FILES = {"files": [
    {"name": "S01E01.mkv", "size": 400_000_000},
    {"name": "S01E02.mkv", "size": 420_000_000},
    {"name": "S01E03.mkv", "size": 390_000_000},
    {"name": "notes.txt", "size": 2048},
]}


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
        if self.path.startswith("/status"):
            self._json({"status": "ok", "progress": 42, "total": 100, "torrents": [
                {"id": "t1", "name": "Big Buck Bunny 1080p", "progress": 0.42, "download_rate": 2_400_000, "upload_rate": 120_000, "eta": "3 min", "state": "downloading"},
                {"id": "t2", "name": "Sintel 720p", "progress": 0.05, "download_rate": 800_000, "upload_rate": 0, "eta": "12 min", "state": "downloading"},
            ]})
        elif self.path.startswith("/search"):
            self._json(RESULTS)
        elif self.path.startswith("/files"):
            self._json(FILES)
        else:
            self._json({})

    def do_POST(self):
        self._json({"url": "/stream/abc123"})


def pump(app, n=20):
    for _ in range(n):
        app.processEvents()


def main() -> int:
    server = HTTPServer(("127.0.0.1", 7070), Stub)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    OUT.mkdir(parents=True, exist_ok=True)

    app = QApplication([])
    app.setStyle("Fusion")
    app.setStyleSheet(stylesheet("dark"))

    settings = Settings(daemon_port=7070)
    client = ElementumClient(port=7070)
    window = MainWindow(settings, client, Player("mpv"))
    window.resize(1360, 900)
    window.show()
    pump(app)
    window.grab().save(str(OUT / "01-main-window.png"))

    window.search_input.setText("Big Buck Bunny")
    window._on_search()
    pump(app)
    window.grab().save(str(OUT / "02-search-results.png"))

    window.quality_filter.setCurrentText("1080p")
    pump(app, 10)
    window.grab().save(str(OUT / "03-filtered.png"))

    d = ProvidersDialog(settings)
    d.show()
    pump(app, 10)
    d.grab().save(str(OUT / "04-providers.png"))
    d.close()

    d = SettingsDialog(settings)
    d.show()
    pump(app, 10)
    d.grab().save(str(OUT / "05-settings.png"))
    d.close()

    app.setStyleSheet(stylesheet("light"))
    pump(app, 10)
    window.grab().save(str(OUT / "06-theme-light.png"))
    app.setStyleSheet(stylesheet("dark"))

    window.sidebar.set_current(1)
    pump(app, 120)
    window.grab().save(str(OUT / "07-catalogue.png"))

    d = EpisodeDialog("Ma serie S01", video_files(FILES["files"]))
    d.show()
    pump(app, 10)
    d.grab().save(str(OUT / "08-episode-picker.png"))
    d.close()

    # 09: panneau details (ligne selectionnee)
    window.sidebar.set_current(0)
    pump(app)
    if window.table.rowCount():
        window.table.setCurrentCell(0, 0)
        pump(app, 10)
    window.grab().save(str(OUT / "09-details.png"))

    # 10: mini-lecteur en lecture
    window.mini.show_track("Big Buck Bunny (2008)")
    window.mini.set_progress(0.42)
    window.mini.set_playing(True)
    pump(app, 10)
    window.grab().save(str(OUT / "10-mini-player.png"))
    window.mini.setVisible(False)

    # 11: telechargements
    window.sidebar.set_current(2)
    pump(app, 10)
    window.grab().save(str(OUT / "11-downloads.png"))

    # 12: historique
    window.library.record_play("magnet:?xt=urn:btih:bbb", "Big Buck Bunny (2008) - Blender Open Movie", 0.42)
    window.sidebar.set_current(3)
    pump(app, 10)
    window.grab().save(str(OUT / "12-history.png"))

    # 13: mode TV + accent personnalise
    app.setStyleSheet(stylesheet("dark", "#ff7043", "comfortable", True))
    window.sidebar.set_current(0)
    pump(app, 10)
    window.grab().save(str(OUT / "13-tv-accent.png"))

    # 14: fiche detail au clic sur une carte
    from pitare.ui.catalogue import CardDetailDialog
    first = window.catalogue._filtered()[0]
    d4 = CardDetailDialog(first)
    d4.show()
    pump(app, 10)
    d4.grab().save(str(OUT / "14-card-detail.png"))
    d4.close()

    server.shutdown()
    print(f"{len(list(OUT.glob('*.png')))} captures dans {OUT}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
