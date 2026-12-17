import json

from pitare.library import Library, make_media_key, work_key_of


def test_record_and_progress(tmp_path):
    lib = Library(tmp_path / "library.json")
    lib.record_play("magnet:?xt=1", "Film A", 0.42)
    assert lib.get_progress("magnet:?xt=1") == 0.42
    assert lib.history()[0]["title"] == "Film A"


def test_progress_clamped(tmp_path):
    lib = Library(tmp_path / "library.json")
    lib.record_play("u", "t", 5.0)
    assert lib.get_progress("u") == 1.0


def test_schema_v3_and_v1_keys_ignored(tmp_path):
    """Breaking change assumé : un library.json v1 charge sans crash, les clés v1 sont ignorées."""
    p = tmp_path / "library.json"
    p.write_text(json.dumps({
        "version": 1,
        "favorites": [{"uri": "magnet:x", "title": "F"}],
        "watched": ["magnet:x"],
        "history": {"magnet:x": {"title": "Old", "progress": 0.5, "updated": 1}},
        "works": {},
    }), encoding="utf-8")
    lib = Library(p)
    assert lib.data["version"] == 3
    assert "favorites" not in lib.data and "watched" not in lib.data
    assert lib.history()[0]["uri"] == "magnet:x"  # history conservé


def test_work_key_of():
    from pitare.daemon.client import TorrentResult

    r = TorrentResult(title="M", uri="magnet:?xt=urn:btih:603", media_type="movie", extra={"tmdb_id": 603})
    assert work_key_of(r) == "tmdb:movie:603"
    a = TorrentResult(title="N", uri="magnet:?xt=urn:btih:a", media_type="anime", extra={"anilist_id": 21})
    assert work_key_of(a) == "anilist:21"
    raw = TorrentResult(title="T", uri="magnet:?xt=urn:btih:raw", media_type="torrent", extra={})
    assert work_key_of(raw) == "local:magnet:?xt=urn:btih:raw"


def test_work_key_of_show_serie_episode_sont_du_tv():
    """Les types 'show'/'serie'/'episode' du daemon s'aplatissent sur tv
    (avant : 'show' -> tmdb:movie:<id>, favoris et épisodes dispersés)."""
    from pitare.daemon.client import TorrentResult

    for mt in ("show", "serie", "tv", "episode"):
        r = TorrentResult(title="S", uri="magnet:?xt=urn:btih:x", media_type=mt, extra={"tmdb_id": 42})
        assert work_key_of(r) == "tmdb:tv:42", mt


def test_work_key_of_anime_politique():
    """Anime : AniList prioritaire, sinon fiche TMDB en tmdb:tv (jamais tmdb:movie)."""
    from pitare.daemon.client import TorrentResult

    both = TorrentResult(title="A", uri="", media_type="anime", extra={"anilist_id": 21, "tmdb_id": 204084})
    assert work_key_of(both) == "anilist:21"
    tmdb_only = TorrentResult(title="A", uri="", media_type="show", extra={"tmdb_id": 204084})
    assert work_key_of(tmdb_only) == "tmdb:tv:204084"
    none = TorrentResult(title="A", uri="magnet:?xt=urn:btih:z", media_type="anime", extra={})
    assert work_key_of(none) == "local:magnet:?xt=urn:btih:z"


def test_alias_lecture_cles_legacy(tmp_path):
    """Une œuvre enregistrée avant 2026-12-15 sous tmdb:movie:<id> (type 'show')
    reste lisible sous sa clé canonique tmdb:tv:<id> ; l'écriture reste canonique."""
    lib = Library(tmp_path / "library.json")
    lib.set_favorite("tmdb:movie:42", True)
    lib.mark_episode_watched("tmdb:movie:42", 1, 1)
    assert lib.is_favorite_key("tmdb:tv:42")
    assert lib.is_episode_watched("tmdb:tv:42", 1, 1)
    assert lib.next_unwatched_episode("tmdb:tv:42", [{"season_number": 1, "episode_count": 2}]) == (1, 2)
    lib.set_tracking("tmdb:tv:42", True)
    assert lib.is_tracking("tmdb:tv:42") and "tmdb:tv:42" in lib.data["works"]


def test_persistence(tmp_path):
    path = tmp_path / "library.json"
    lib = Library(path)
    lib.record_play("u", "Film", 0.5)
    lib2 = Library(path)
    assert lib2.get_progress("u") == 0.5


def test_record_play_extra_duration_persisted(tmp_path):
    lib = Library(tmp_path / "library.json")
    lib.record_play("u", "t", 0.5, extra={"duration": 120.0})
    assert lib.history()[0]["duration"] == 120.0
    lib2 = Library(tmp_path / "library.json")
    assert lib2.history()[0]["duration"] == 120.0
    assert lib2.get_progress("u") == 0.5


def test_make_media_key():
    assert make_media_key("movie", 550, 0) == "tmdb:movie:550"
    assert make_media_key("tv", 1399, 0) == "tmdb:tv:1399"
    assert make_media_key("episode", 1399, 0) == "tmdb:tv:1399"
    assert make_media_key("anime", 0, 21) == "anilist:21"
    assert make_media_key("torrent", 0, 0) is None


def test_parse_work_key():
    from pitare.library import parse_work_key

    assert parse_work_key("tmdb:movie:550") == ("movie", 550, 0)
    assert parse_work_key("tmdb:tv:1399") == ("tv", 1399, 0)
    assert parse_work_key("anilist:21") == ("anime", 0, 21)
    assert parse_work_key("local:magnet:?xt=urn:btih:abc") == (None, 0, 0)
    assert parse_work_key("") == (None, 0, 0)
    assert parse_work_key("tmdb:tv:abc") == (None, 0, 0)  # id non numérique -> ignoré


def test_work_favorite_tracking_roundtrip(tmp_path):
    path = tmp_path / "library.json"
    lib = Library(path)
    lib.set_favorite("tmdb:tv:1399", True, title="GoT", kind="tv", tmdb_id=1399)
    lib.set_tracking("tmdb:tv:1399", True)
    assert lib.is_favorite_key("tmdb:tv:1399")
    assert lib.is_tracking("tmdb:tv:1399")
    lib2 = Library(path)
    w = lib2.work("tmdb:tv:1399")
    assert w["favorite"] is True and w["tracking"] is True
    assert w["title"] == "GoT" and w["kind"] == "tv" and w["tmdb_id"] == 1399
    assert w["work_key"] == "tmdb:tv:1399"
    lib2.set_favorite("tmdb:tv:1399", False)
    assert not lib2.is_favorite_key("tmdb:tv:1399")


def test_episode_watched_marks(tmp_path):
    lib = Library(tmp_path / "library.json")
    lib.mark_episode_watched("tmdb:tv:1399", 1, 3)
    lib.mark_episode_watched("tmdb:tv:1399", 1, 3)  # idempotent
    assert lib.is_episode_watched("tmdb:tv:1399", 1, 3)
    assert lib.work("tmdb:tv:1399")["watched_episodes"] == ["S01E03"]
    lib.mark_episode_unwatched("tmdb:tv:1399", 1, 3)
    assert not lib.is_episode_watched("tmdb:tv:1399", 1, 3)
    assert lib.work("tmdb:tv:1399")["watched_episodes"] == []


def test_record_play_updates_work(tmp_path):
    lib = Library(tmp_path / "library.json")
    lib.record_play("magnet:e1", "GoT S01E03", 0.42, extra={
        "work_key": "tmdb:tv:1399", "season": 1, "episode": 3, "duration": 3600.0})
    w = lib.work("tmdb:tv:1399")
    assert w["last_uri"] == "magnet:e1"
    assert w["last_progress"] == 0.42
    assert w["last_season"] == 1 and w["last_episode"] == 3
    assert w["last_title"] == "GoT S01E03"
    assert lib.history()[0]["work_key"] == "tmdb:tv:1399"


def test_record_play_creates_local_work_for_raw_torrent(tmp_path):
    """Un torrent brut (pas de fiche) crée quand même une œuvre local:<uri>."""
    lib = Library(tmp_path / "library.json")
    lib.record_play("magnet:?xt=urn:btih:raw", "Torrent brut", 0.4)
    key = "local:magnet:?xt=urn:btih:raw"
    assert lib.data["history"]["magnet:?xt=urn:btih:raw"]["work_key"] == key
    w = lib.data["works"][key]
    assert w["last_uri"] == "magnet:?xt=urn:btih:raw"
    assert w["last_progress"] == 0.4
    assert w["last_title"] == "Torrent brut"


def test_resumable_entries_bounds_and_order(tmp_path):
    lib = Library(tmp_path / "library.json")
    lib.record_play("uri://a", "Film A", 0.5)
    lib.record_play("uri://b", "Film B", 0.99)   # quasi terminé = pas repris
    lib.record_play("uri://c", "Film C", 0.0)    # jamais avancé = pas repris
    lib.record_play("uri://d", "Film D", 0.02)   # borne exclue
    lib.record_play("uri://e", "Film E", 0.98)   # borne exclue
    lib.record_play("uri://f", "Film F", 0.30)
    uris = {e["uri"] for e in lib.resumable_entries()}
    assert uris == {"uri://a", "uri://f"}
    assert all(0.02 < float(e["progress"]) < 0.98 for e in lib.resumable_entries())
    lib.record_play("uri://f", "Film F", 1.0)    # terminé entre-temps
    assert {e["uri"] for e in lib.resumable_entries()} == {"uri://a"}


def test_work_watched(tmp_path):
    lib = Library(tmp_path / "library.json")
    lib.record_play("magnet:f", "Film", 0.99, extra={"work_key": "local:magnet:f"})
    assert lib.work_watched("local:magnet:f") is True
    lib.record_play("magnet:g", "Film2", 0.5, extra={"work_key": "local:magnet:g"})
    assert lib.work_watched("local:magnet:g") is False
    # série avec saisons connues : toutes les saisons > 0 doivent être vues
    lib.data["works"]["tmdb:tv:1"] = {"work_key": "tmdb:tv:1", "watched_episodes": ["S01E01", "S01E02"],
                                      "last_progress": 0.99}
    assert lib.work_watched("tmdb:tv:1", [{"season_number": 1, "episode_count": 2}]) is True
    assert lib.work_watched("tmdb:tv:1", [{"season_number": 1, "episode_count": 3}]) is False


def test_remove_history_entry(tmp_path):
    lib = Library(tmp_path / "library.json")
    lib.record_play("magnet:a", "Film A", 0.5)
    lib.record_play("magnet:b", "Film B", 0.1)
    lib.remove_history_entry("magnet:a")
    assert [e["uri"] for e in lib.history()] == ["magnet:b"]
    lib.remove_history_entry("magnet:inconnu")  # no-op sans erreur
    assert len(lib.history()) == 1


def test_remove_work_cascades_history(tmp_path):
    lib = Library(tmp_path / "library.json")
    lib.record_play("magnet:e1", "GoT S01E01", 1.0, extra={"work_key": "tmdb:tv:1399", "season": 1, "episode": 1})
    lib.record_play("magnet:x", "Autre film", 0.3, extra={"work_key": "tmdb:movie:9"})
    lib.set_favorite("tmdb:tv:1399", True, title="GoT")
    lib.mark_episode_watched("tmdb:tv:1399", 1, 1)
    lib.remove_work("tmdb:tv:1399")
    assert "tmdb:tv:1399" not in lib.data["works"]
    # les entrées d'historique rattachées à l'œuvre sont supprimées aussi
    assert all(e.get("work_key") != "tmdb:tv:1399" for e in lib.history())
    assert len(lib.history()) == 1  # l'autre œuvre est conservée
    lib2 = Library(tmp_path / "library.json")
    assert not lib2.is_favorite_key("tmdb:tv:1399")


def test_remove_work_keeps_history_if_asked(tmp_path):
    lib = Library(tmp_path / "library.json")
    lib.record_play("magnet:e1", "GoT S01E01", 0.5, extra={"work_key": "tmdb:tv:1399"})
    lib.remove_work("tmdb:tv:1399", with_history=False)
    assert "tmdb:tv:1399" not in lib.data["works"]
    assert len(lib.history()) == 1


def test_next_unwatched_episode(tmp_path):
    lib = Library(tmp_path / "library.json")
    lib.data["works"]["tmdb:tv:1"] = {"watched_episodes": ["S01E01", "S01E02"]}
    seasons = [{"season_number": 0, "episode_count": 3},  # specials ignores
               {"season_number": 1, "episode_count": 4},
               {"season_number": 2, "episode_count": 2}]
    assert lib.next_unwatched_episode("tmdb:tv:1", seasons) == (1, 3)
    lib.mark_episode_watched("tmdb:tv:1", 1, 3)
    lib.mark_episode_watched("tmdb:tv:1", 1, 4)
    lib.mark_episode_watched("tmdb:tv:1", 2, 1)
    lib.mark_episode_watched("tmdb:tv:1", 2, 2)
    assert lib.next_unwatched_episode("tmdb:tv:1", seasons) is None


def test_set_tmdb_id_persisted(tmp_path):
    from pitare.library import Library, make_media_key

    lib = Library(tmp_path / "lib.json")
    key = make_media_key("tv", 0, 21)  # anime AniList sans tmdb
    assert key == "anilist:21"
    lib.set_tmdb_id(key, 20)
    assert lib.work(key)["tmdb_id"] == 20
    lib2 = Library(tmp_path / "lib.json")
    lib2.load()
    assert lib2.work(key)["tmdb_id"] == 20
    lib.set_tmdb_id(key, 0)  # 0 = no-op
    assert lib.work(key)["tmdb_id"] == 20


def test_load_non_dict_json_keeps_defaults(tmp_path):
    """library.json = JSON valide mais pas un objet -> défauts, pas de crash."""
    from pitare.library import Library

    p = tmp_path / "library.json"
    p.write_text("[1, 2, 3]", encoding="utf-8")
    lib = Library(p)
    assert lib.data["history"] == {} and lib.data["works"] == {}


def test_save_is_atomic_and_thread_safe(tmp_path):
    """save() écrit via tmp + os.replace (pas de .tmp restant) et tient sous concurrence."""
    import threading

    from pitare.library import Library

    p = tmp_path / "library.json"
    lib = Library(p)

    def hammer(i):
        for n in range(30):
            lib.record_play(f"magnet:?i={i}-{n}", f"t{i}-{n}", 0.5)

    threads = [threading.Thread(target=hammer, args=(i,)) for i in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert not (tmp_path / "library.json.tmp").exists()
    import json

    raw = json.loads(p.read_text(encoding="utf-8"))  # fichier toujours valide
    assert len(raw["history"]) == 120


def test_record_play_sets_last_played(tmp_path):
    from pitare.library import Library

    lib = Library(tmp_path / "library.json")
    lib.record_play("magnet:?x", "X", 0.3)
    assert lib.data["history"]["magnet:?x"]["last_played"] > 0


def test_has_media_identity_for_results_and_works():
    """Prédicat : une œuvre TMDB/AniList ouvre sa fiche, un torrent brut local joue."""
    from pitare.daemon.client import TorrentResult
    from pitare.library import has_media_identity

    identified = TorrentResult(
        title="Série", uri="magnet:identified", media_type="tv",
        extra={"local": True, "tmdb_id": 42, "work_key": "tmdb:tv:42"},
    )
    raw = TorrentResult(
        title="Brut", uri="magnet:raw", media_type="torrent",
        extra={"local": True, "work_key": "local:magnet:raw"},
    )
    assert has_media_identity(identified)
    assert has_media_identity({"work_key": "anilist:21", "anilist_id": 21})
    assert not has_media_identity(raw)
    assert not has_media_identity({"work_key": "local:magnet:x"})
