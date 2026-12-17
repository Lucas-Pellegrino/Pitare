"""Cache local read-only de la bibliothèque Elementum (daemon = source de vérité).

Le daemon expose GET /api/library/movies|shows (paginé), POST et DELETE
/api/library/{kind}/{tmdb_id}. Ce cache mirror les ids TMDB connus pour que
l'app puisse afficher « dans ma bibliothèque » même quand le daemon est
éteint (lecture seule dans ce cas : aucun ajout/retrait possible).
"""
import json
import time
from pathlib import Path

KINDS = ("movies", "shows")


class DaemonLibraryCache:
    def __init__(self, path: Path) -> None:
        self.path = Path(path)
        self.data: dict = {"movies": [], "shows": [], "fetched_at": 0}
        self.load()

    def load(self) -> None:
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
            for k in KINDS:
                if isinstance(raw.get(k), list):
                    self.data[k] = sorted({int(x) for x in raw[k]})
            self.data["fetched_at"] = int(raw.get("fetched_at") or 0)
        except Exception:
            pass  # cache absent ou corrompu -> cache vide (fail-open)

    def save(self) -> None:
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.path.write_text(json.dumps(self.data), encoding="utf-8")
        except Exception:
            pass  # cache en lecture seule (réseau, droits) : on ignore

    def is_in(self, kind: str, tmdb_id: int) -> bool:
        return int(tmdb_id) in self.data.get(kind, [])

    def set(self, kind: str, tmdb_id: int, on: bool) -> None:
        """Mise à jour locale après un POST/DELETE daemon réussi."""
        ids = self.data.setdefault(kind, [])
        tid = int(tmdb_id)
        if on and tid not in ids:
            ids.append(tid)
            ids.sort()
        elif not on and tid in ids:
            ids.remove(tid)
        self.save()

    @property
    def fetched_at(self) -> int:
        return self.data["fetched_at"]

    def refresh(self, client) -> int:
        """Recharge toutes les pages movies+shows depuis le daemon.

        Retourne le nombre total d'œuvres connues. Lève l'exception client
        si le daemon est injoignable (l'appelant retombe sur le cache).
        """
        total = 0
        for kind in KINDS:
            ids: list[int] = []
            page = 1
            while True:
                batch = client.library_list(kind, page=page)
                if not batch:
                    break
                for r in batch:
                    tid = int((getattr(r, "extra", None) or {}).get("tmdb_id") or 0)
                    if tid:
                        ids.append(tid)
                page += 1
            self.data[kind] = sorted(set(ids))
            total += len(self.data[kind])
        self.data["fetched_at"] = int(time.time())
        self.save()
        return total
