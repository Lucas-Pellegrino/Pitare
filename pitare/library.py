"""Bibliotheque locale : historique, positions de reprise, favoris, vus.

Fichier JSON dans le repertoire de config de l'app (~/.config/pitare/library.json).
"""

from __future__ import annotations

import json
import time
from pathlib import Path


class Library:
    def __init__(self, path: Path) -> None:
        self.path = path
        self.data = {"history": {}, "favorites": [], "watched": []}
        self.load()

    def load(self) -> None:
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
            for key in self.data:
                if isinstance(raw.get(key), type(self.data[key])):
                    self.data[key] = raw[key]
        except (OSError, json.JSONDecodeError):
            pass

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(self.data, indent=2, ensure_ascii=False), encoding="utf-8")

    def record_play(self, uri: str, title: str, progress: float = 0.0, extra: dict | None = None) -> None:
        entry = self.data["history"].get(uri, {})
        entry.update({
            "title": title,
            "progress": max(0.0, min(1.0, progress)),
            "updated": time.time(),
        })
        if extra:
            entry.update(extra)
        self.data["history"][uri] = entry
        self.save()

    def get_progress(self, uri: str) -> float:
        return float(self.data["history"].get(uri, {}).get("progress", 0.0))

    def history(self) -> list[dict]:
        items = [{"uri": k, **v} for k, v in self.data["history"].items()]
        return sorted(items, key=lambda e: e.get("updated", 0), reverse=True)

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
