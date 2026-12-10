"""Bibliotheque locale : historique, positions de reprise, favoris, vus, suivi par oeuvre.

Fichier JSON dans le repertoire de config de l'app (~/.config/pitare/library.json).
Schema v2 : `works` indexe par media_key ("tmdb:movie:<id>", "tmdb:tv:<id>", "anilist:<id>")
stocke favoris, suivi, episodes vus et derniere lecture. `history` reste par URI de torrent
(chaque entree peut porter media_key/saison/episode). Les anciennes cles `favorites`/`watched`
(v1, par URI) restent lisibles pour compatibilite.
"""

from __future__ import annotations

import json
import os
import threading
import time
from pathlib import Path


def make_media_key(media_type: str, tmdb_id: int, anilist_id: int = 0) -> str | None:
    """Cle d'oeuvre a partir du type de media et des ids externes."""
    if media_type == "episode":
        media_type = "tv"
    if tmdb_id and media_type in ("movie", "tv"):
        return f"tmdb:{media_type}:{tmdb_id}"
    if anilist_id:
        return f"anilist:{anilist_id}"
    return None


def _episode_tag(season: int, episode: int) -> str:
    return "S%02dE%02d" % (season, episode)


class Library:
    def __init__(self, path: Path) -> None:
        self.path = path
        self._lock = threading.RLock()  # mutations+save peuvent venir du thread UI et d'un worker
        self.data = {"version": 2, "history": {}, "works": {}, "favorites": [], "watched": []}
        self.load()

    def load(self) -> None:
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return  # fichier absent/corrompu : on garde les défauts
        if not isinstance(raw, dict):
            return  # JSON valide mais pas un objet : défauts plutôt qu'un crash au démarrage
        for key in self.data:
            if isinstance(raw.get(key), type(self.data[key])):
                self.data[key] = raw[key]
        self.data["version"] = 2

    def save(self) -> None:
        with self._lock:
            self._save_locked()

    def _save_locked(self) -> None:
        """Écriture atomique (tmp + os.replace) : jamais de JSON tronqué."""
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(self.data, indent=2, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, self.path)

    def record_play(self, uri: str, title: str, progress: float = 0.0, extra: dict | None = None) -> None:
        # appelé depuis le timer UI (toutes les 2 s) ET depuis un worker : lock mutation+save
        with self._lock:
            self._record_play_locked(uri, title, progress, extra)

    def _record_play_locked(self, uri: str, title: str, progress: float, extra: dict | None) -> None:
        entry = self.data["history"].get(uri, {})
        entry.update({
            "title": title,
            "progress": max(0.0, min(1.0, progress)),
            "updated": time.time(),
            "last_played": time.time(),
        })
        if extra:
            entry.update(extra)
        self.data["history"][uri] = entry
        media_key = (extra or {}).get("media_key")
        if media_key:
            w = self.work(media_key)
            w["last_uri"] = uri
            w["last_title"] = title
            w["last_progress"] = max(0.0, min(1.0, progress))
            if extra.get("season") is not None:
                w["last_season"] = int(extra["season"])
            if extra.get("episode") is not None:
                w["last_episode"] = int(extra["episode"])
            w["last_updated"] = entry["updated"]
            for meta in ("title", "poster", "overview", "kind", "tmdb_id", "anilist_id"):
                if extra.get(meta):
                    w[meta] = extra[meta]
        self.save()

    # --- oeuvres (schema v2) ---------------------------------------------------

    def work(self, media_key: str) -> dict:
        """Retourne l'entree oeuvre (la cree vide en memoire si absente)."""
        w = self.data["works"].get(media_key)
        if w is None:
            w = {"media_key": media_key, "favorite": False, "tracking": False,
                 "watched_episodes": [], "added": time.time()}
            self.data["works"][media_key] = w
        return w

    def works(self) -> list[dict]:
        items = list(self.data["works"].values())
        return sorted(items, key=lambda w: w.get("last_updated") or w.get("added") or 0, reverse=True)

    def _set_work_flag(self, media_key: str, flag: str, on: bool, **meta) -> None:
        w = self.work(media_key)
        w[flag] = bool(on)
        for k, v in meta.items():
            if v:
                w[k] = v
        self.save()

    def set_favorite(self, media_key: str, on: bool, **meta) -> None:
        self._set_work_flag(media_key, "favorite", on, **meta)

    def is_favorite_key(self, media_key: str) -> bool:
        return bool(self.data["works"].get(media_key, {}).get("favorite"))

    def set_tracking(self, media_key: str, on: bool, **meta) -> None:
        self._set_work_flag(media_key, "tracking", on, **meta)

    def set_tmdb_id(self, media_key: str, tmdb_id: int) -> None:
        """Persiste le tmdb_id résolu d'une œuvre (anime AniList -> TMDB). Appelé depuis un worker."""
        if not tmdb_id:
            return
        with self._lock:
            w = self.work(media_key)
            if int(w.get("tmdb_id") or 0) != tmdb_id:
                w["tmdb_id"] = int(tmdb_id)
                self._save_locked()

    def is_tracking(self, media_key: str) -> bool:
        return bool(self.data["works"].get(media_key, {}).get("tracking"))

    def mark_episode_watched(self, media_key: str, season: int, episode: int) -> None:
        w = self.work(media_key)
        tag = _episode_tag(season, episode)
        if tag not in w["watched_episodes"]:
            w["watched_episodes"].append(tag)
            w["watched_episodes"].sort()
            self.save()

    def mark_episode_unwatched(self, media_key: str, season: int, episode: int) -> None:
        w = self.work(media_key)
        tag = _episode_tag(season, episode)
        if tag in w["watched_episodes"]:
            w["watched_episodes"].remove(tag)
            self.save()

    def is_episode_watched(self, media_key: str, season: int, episode: int) -> bool:
        return _episode_tag(season, episode) in self.data["works"].get(media_key, {}).get("watched_episodes", [])

    def remove_history_entry(self, uri: str) -> None:
        """Supprime une entrée d'historique (une seule lecture)."""
        if uri in self.data["history"]:
            del self.data["history"][uri]
            self.save()

    def remove_work(self, media_key: str, with_history: bool = True) -> None:
        """Supprime une œuvre de la bibliothèque, et par défaut son historique lié."""
        self.data["works"].pop(media_key, None)
        if with_history:
            self.data["history"] = {
                u: e for u, e in self.data["history"].items() if e.get("media_key") != media_key
            }
        self.save()

    def next_unwatched_episode(self, media_key: str, seasons: list[dict]) -> tuple[int, int] | None:
        """Premier episode non vu en parcourant les saisons (specials S00 ignores)."""
        watched = set(self.data["works"].get(media_key, {}).get("watched_episodes", []))
        ordered = sorted((s for s in seasons if int(s.get("season_number") or 0) > 0),
                         key=lambda s: int(s.get("season_number") or 0))
        for s in ordered:
            sn = int(s["season_number"])
            for ep in range(1, int(s.get("episode_count") or 0) + 1):
                if _episode_tag(sn, ep) not in watched:
                    return (sn, ep)
        return None

    def get_progress(self, uri: str) -> float:
        return float(self.data["history"].get(uri, {}).get("progress", 0.0))

    def history(self) -> list[dict]:
        items = [{"uri": k, **v} for k, v in self.data["history"].items()]
        return sorted(items, key=lambda e: e.get("updated", 0), reverse=True)

    def last_resumable(self) -> dict | None:
        """Dernière lecture en cours (0.02 < progress < 0.98), la plus récente."""
        for entry in self.history():
            p = float(entry.get("progress") or 0)
            if 0.02 < p < 0.98 and entry.get("uri"):
                return entry
        return None

    def add_favorite(self, uri: str, title: str) -> None:
        if not any(f.get("uri") == uri for f in self.data["favorites"]):
            self.data["favorites"].append({"uri": uri, "title": title, "added": time.time()})
            self.save()

    def remove_favorite(self, uri: str) -> None:
        self.data["favorites"] = [f for f in self.data["favorites"] if f.get("uri") != uri]
        self.save()

    def is_favorite(self, uri: str) -> bool:
        return any(f.get("uri") == uri for f in self.data["favorites"])

    def favorites(self) -> list[dict]:
        return list(self.data["favorites"])

    def mark_watched(self, uri: str) -> None:
        if uri not in self.data["watched"]:
            self.data["watched"].append(uri)
            self.save()

    def mark_unwatched(self, uri: str) -> None:
        self.data["watched"] = [u for u in self.data["watched"] if u != uri]
        self.save()

    def is_watched(self, uri: str) -> bool:
        return uri in self.data["watched"]
