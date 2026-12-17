"""Bibliotheque locale : historique de lectures + œuvres suivies (schema v3).

Fichier JSON dans le repertoire de config de l'app (~/.config/pitare/library.json).
Schema v3 : `works` indexe par work_key ("tmdb:movie:<id>", "tmdb:tv:<id>",
"anilist:<id>", ou "local:<uri>" pour un torrent brut sans fiche) et stocke
favoris, suivi, episodes vus et derniere lecture. `history` reste par URI de
torrent, chaque entree rattachée à son work via `work_key`.
Breaking change assumé : les anciennes cles v1 (`favorites`, `watched`, par URI)
sont ignorées au chargement.
"""

from __future__ import annotations

import json
import os
import threading
import time
from pathlib import Path


# Aliases de types : le daemon renvoie "show" pour les series TMDB, l'onglet
# anime "show"/"anime", la lecture d'episode "episode" — tout doit s'aplatir
# sur movie/tv, sinon une serie etait enregistree sous "tmdb:movie:<id>"
# (revue globale 2026-12-15, constat #1).
MEDIA_TYPE_ALIASES = {
    "movie": "movie", "film": "movie",
    "tv": "tv", "show": "tv", "serie": "tv", "shows": "tv", "episode": "tv",
    "anime": "anime", "torrent": "torrent",
}


def normalize_media_type(media_type: str) -> str:
    """Type canonique : alias aplatis (show/serie/episode -> tv), sinon le brut."""
    mt = (media_type or "").strip().lower()
    return MEDIA_TYPE_ALIASES.get(mt, mt or "movie")


def parse_work_key(work_key: str) -> tuple[str | None, int, int]:
    """Décompose une work_key en (media_type, tmdb_id, anilist_id).

    "tmdb:movie:<id>" -> ("movie", id, 0) ; "tmdb:tv:<id>" -> ("tv", id, 0) ;
    "anilist:<id>" -> ("anime", 0, id) ; "local:<uri>" ou format inconnu -> (None, 0, 0).
    """
    parts = str(work_key or "").split(":")
    try:
        if len(parts) == 3 and parts[0] == "tmdb" and parts[1] in ("movie", "tv"):
            return parts[1], int(parts[2]), 0
        if len(parts) == 2 and parts[0] == "anilist":
            return "anime", 0, int(parts[1])
    except ValueError:
        pass
    return None, 0, 0


def make_media_key(media_type: str, tmdb_id: int, anilist_id: int = 0) -> str | None:
    """Cle d'oeuvre a partir du type de media et des ids externes."""
    media_type = normalize_media_type(media_type)
    if tmdb_id and media_type in ("movie", "tv"):
        return f"tmdb:{media_type}:{tmdb_id}"
    if anilist_id:
        return f"anilist:{anilist_id}"
    return None


def _episode_tag(season: int, episode: int) -> str:
    return "S%02dE%02d" % (season, episode)


def has_media_identity(value) -> bool:
    """Vrai pour une œuvre identifiée TMDB/AniList (ouvre sa fiche), faux pour un
    torrent strictement local (lecture directe au clic)."""
    if isinstance(value, dict):
        extra = value
    else:
        extra = value.extra if isinstance(getattr(value, "extra", None), dict) else {}
    try:
        tmdb_id = int(extra.get("tmdb_id") or 0)
        anilist_id = int(extra.get("anilist_id") or 0)
    except (TypeError, ValueError):
        tmdb_id = 0
        anilist_id = 0
    work_key = str(extra.get("work_key") or "")
    return bool(tmdb_id or anilist_id or (work_key and not work_key.startswith("local:")))


def work_key_of(result) -> str:
    """Clé d'œuvre d'un résultat de lecture : media_key TMDB/AniList, sinon local:<uri>.

    Politique anime : AniList prioritaire (identité d'origine de l'onglet Anime) ;
    à défaut la fiche TMDB (un anime est une série côté TMDB : tmdb:tv:<id>) ;
    à défaut local:<uri>.
    """
    extra = result.extra if isinstance(result.extra, dict) else {}
    tmdb_id = int(extra.get("tmdb_id") or 0)
    anilist_id = int(extra.get("anilist_id") or 0)
    kind = normalize_media_type(result.media_type)
    if kind == "anime":
        if anilist_id:
            return f"anilist:{anilist_id}"
        if tmdb_id:
            return f"tmdb:tv:{tmdb_id}"
        return f"local:{result.uri}"
    key = make_media_key(kind, tmdb_id, anilist_id)
    if key:
        return key
    return f"local:{result.uri}"


class Library:
    def __init__(self, path: Path) -> None:
        self.path = path
        self._lock = threading.RLock()  # mutations+save peuvent venir du thread UI et d'un worker
        self.data = {"version": 3, "history": {}, "works": {}}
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
        self.data["version"] = 3  # les clés v1 (favorites/watched) ne sont plus dans data : ignorées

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
        # toute lecture est rattachée à une œuvre : media_key TMDB/AniList, sinon local:<uri>
        work_key = (extra or {}).get("work_key") or f"local:{uri}"
        entry["work_key"] = work_key
        self.data["history"][uri] = entry
        w = self.work(work_key)
        w["last_uri"] = uri
        w["last_title"] = title
        w["last_progress"] = max(0.0, min(1.0, progress))
        if extra and extra.get("season") is not None:
            w["last_season"] = int(extra["season"])
        if extra and extra.get("episode") is not None:
            w["last_episode"] = int(extra["episode"])
        w["last_updated"] = entry["updated"]
        w["last_played"] = entry["last_played"]
        for meta in ("title", "poster", "overview", "kind", "tmdb_id", "anilist_id"):
            if extra and extra.get(meta):
                w[meta] = extra[meta]
        self.save()

    # --- oeuvres (schema v2) ---------------------------------------------------

    def work(self, work_key: str) -> dict:
        """Retourne l'entree oeuvre (la cree vide en memoire si absente)."""
        w = self.data["works"].get(work_key)
        if w is None:
            w = {"work_key": work_key, "favorite": False, "tracking": False,
                 "watched_episodes": [], "added": time.time()}
            self.data["works"][work_key] = w
        return w

    def works(self) -> list[dict]:
        items = list(self.data["works"].values())
        return sorted(items, key=lambda w: w.get("last_updated") or w.get("added") or 0, reverse=True)

    def _set_work_flag(self, work_key: str, flag: str, on: bool, **meta) -> None:
        w = self.work(work_key)
        w[flag] = bool(on)
        for k, v in meta.items():
            if v:
                w[k] = v
        self.save()

    def set_favorite(self, work_key: str, on: bool, **meta) -> None:
        self._set_work_flag(work_key, "favorite", on, **meta)

    @staticmethod
    def _alias_keys(work_key: str) -> list[str]:
        """Clés legacy à consulter EN LECTURE : avant 2026-12-15, une série (type
        "show") était enregistrée sous tmdb:movie:<id> — on lit les deux clés.
        L'écriture reste sur la clé canonique (pas de migration destructive)."""
        keys = [work_key]
        if work_key.startswith("tmdb:tv:"):
            keys.append("tmdb:movie:" + work_key[len("tmdb:tv:") :])
        elif work_key.startswith("tmdb:movie:"):
            keys.append("tmdb:tv:" + work_key[len("tmdb:movie:") :])
        return keys

    def is_favorite_key(self, work_key: str) -> bool:
        return any(bool(self.data["works"].get(k, {}).get("favorite")) for k in self._alias_keys(work_key))

    def set_tracking(self, work_key: str, on: bool, **meta) -> None:
        self._set_work_flag(work_key, "tracking", on, **meta)

    def set_tmdb_id(self, work_key: str, tmdb_id: int) -> None:
        """Persiste le tmdb_id résolu d'une œuvre (anime AniList -> TMDB). Appelé depuis un worker."""
        if not tmdb_id:
            return
        with self._lock:
            w = self.work(work_key)
            if int(w.get("tmdb_id") or 0) != tmdb_id:
                w["tmdb_id"] = int(tmdb_id)
                self._save_locked()

    def is_tracking(self, work_key: str) -> bool:
        return any(bool(self.data["works"].get(k, {}).get("tracking")) for k in self._alias_keys(work_key))

    def mark_episode_watched(self, work_key: str, season: int, episode: int) -> None:
        w = self.work(work_key)
        tag = _episode_tag(season, episode)
        if tag not in w["watched_episodes"]:
            w["watched_episodes"].append(tag)
            w["watched_episodes"].sort()
            self.save()

    def mark_episode_unwatched(self, work_key: str, season: int, episode: int) -> None:
        w = self.work(work_key)
        tag = _episode_tag(season, episode)
        if tag in w["watched_episodes"]:
            w["watched_episodes"].remove(tag)
            self.save()

    def is_episode_watched(self, work_key: str, season: int, episode: int) -> bool:
        tag = _episode_tag(season, episode)
        return any(tag in self.data["works"].get(k, {}).get("watched_episodes", [])
                   for k in self._alias_keys(work_key))

    def remove_history_entry(self, uri: str) -> None:
        """Supprime une entrée d'historique (une seule lecture)."""
        if uri in self.data["history"]:
            del self.data["history"][uri]
            self.save()

    def remove_work(self, work_key: str, with_history: bool = True) -> None:
        """Supprime une œuvre de la bibliothèque, et par défaut son historique rattaché."""
        self.data["works"].pop(work_key, None)
        if with_history:
            self.data["history"] = {
                u: e for u, e in self.data["history"].items() if e.get("work_key") != work_key
            }
        self.save()

    def next_unwatched_episode(self, work_key: str, seasons: list[dict]) -> tuple[int, int] | None:
        """Premier episode non vu en parcourant les saisons (specials S00 ignores)."""
        watched = set()
        for k in self._alias_keys(work_key):
            watched.update(self.data["works"].get(k, {}).get("watched_episodes", []))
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

    def resumable_entries(self) -> list[dict]:
        """Lectures en cours (0.02 < progress < 0.98), la plus récente d'abord."""
        out = [e for e in self.history() if 0.02 < float(e.get("progress") or 0) < 0.98]
        out.sort(key=lambda e: e.get("last_played") or e.get("updated") or 0, reverse=True)
        return out

    def work_watched(self, work_key: str, seasons: list[dict] | None = None) -> bool:
        """Œuvre terminée : film = last_progress >= 0.98 ; série = toutes les saisons connues vues."""
        w = next((self.data["works"][k] for k in self._alias_keys(work_key) if k in self.data["works"]), {})
        if seasons:
            watched = set(w.get("watched_episodes", []))
            for s in seasons:
                sn = int(s.get("season_number") or 0)
                if sn <= 0:
                    continue
                for ep in range(1, int(s.get("episode_count") or 0) + 1):
                    if _episode_tag(sn, ep) not in watched:
                        return False
            return True
        return float(w.get("last_progress") or 0) >= 0.98
