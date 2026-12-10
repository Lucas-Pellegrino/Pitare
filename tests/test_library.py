import json

from pitare.library import Library, make_media_key


def test_record_and_progress(tmp_path):
    lib = Library(tmp_path / "library.json")
    lib.record_play("magnet:?xt=1", "Film A", 0.42)
    assert lib.get_progress("magnet:?xt=1") == 0.42
    assert lib.history()[0]["title"] == "Film A"


def test_progress_clamped(tmp_path):
    lib = Library(tmp_path / "library.json")
    lib.record_play("u", "t", 5.0)
    assert lib.get_progress("u") == 1.0


def test_favorites(tmp_path):
    lib = Library(tmp_path / "library.json")
    assert not lib.is_favorite("u1")
    lib.add_favorite("u1", "Film")
    lib.add_favorite("u1", "Film")
    assert lib.is_favorite("u1")
    assert len(lib.favorites()) == 1
    lib.remove_favorite("u1")
    assert not lib.is_favorite("u1")


def test_watched(tmp_path):
    lib = Library(tmp_path / "library.json")
    lib.mark_watched("u")
    assert lib.is_watched("u")
    lib.mark_unwatched("u")
    assert not lib.is_watched("u")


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


def test_load_v1_migrates_to_v2(tmp_path):
    p = tmp_path / "library.json"
    p.write_text(json.dumps({
        "history": {"magnet:x": {"title": "Old", "progress": 0.5, "updated": 1}},
        "favorites": [{"uri": "magnet:x", "title": "Old", "added": 1}],
        "watched": ["magnet:x"],
    }), encoding="utf-8")
    lib = Library(p)
    assert lib.data["version"] == 2
    assert "works" in lib.data
    assert lib.data["history"]["magnet:x"]["title"] == "Old"
    assert lib.is_favorite("magnet:x")  # favori legacy toujours lisible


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
        "media_key": "tmdb:tv:1399", "season": 1, "episode": 3, "duration": 3600.0})
    w = lib.work("tmdb:tv:1399")
    assert w["last_uri"] == "magnet:e1"
    assert w["last_progress"] == 0.42
    assert w["last_season"] == 1 and w["last_episode"] == 3
    assert w["last_title"] == "GoT S01E03"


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
    lib.record_play("magnet:e1", "GoT S01E01", 1.0, extra={"media_key": "tmdb:tv:1399", "season": 1, "episode": 1})
    lib.record_play("magnet:x", "Autre film", 0.3, extra={"media_key": "tmdb:movie:9"})
    lib.set_favorite("tmdb:tv:1399", True, title="GoT")
    lib.mark_episode_watched("tmdb:tv:1399", 1, 1)
    lib.remove_work("tmdb:tv:1399")
    assert "tmdb:tv:1399" not in lib.data["works"]
    # les entrées d'historique liées à l'œuvre sont supprimées aussi
    assert all(e.get("media_key") != "tmdb:tv:1399" for e in lib.history())
    assert len(lib.history()) == 1  # l'autre œuvre est conservée
    lib2 = Library(tmp_path / "library.json")
    assert not lib2.is_favorite_key("tmdb:tv:1399")


def test_remove_work_keeps_history_if_asked(tmp_path):
    lib = Library(tmp_path / "library.json")
    lib.record_play("magnet:e1", "GoT S01E01", 0.5, extra={"media_key": "tmdb:tv:1399"})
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


def test_last_resumable(tmp_path):
    """Lot B : dernière lecture en cours (0.02 < progress < 0.98), la plus récente."""
    from pitare.library import Library

    lib = Library(tmp_path / "lib.json")
    lib.record_play("uri://a", "Film A", 0.5)
    lib.record_play("uri://b", "Film B", 0.99)   # quasi termine = pas repris
    lib.record_play("uri://c", "Film C", 0.0)    # jamais avance = pas repris
    lib.record_play("uri://d", "Film D", 0.30)
    r = lib.last_resumable()
    assert r is not None and r["uri"] == "uri://d"  # le plus récent en cours
    lib.record_play("uri://d", "Film D", 1.0)        # termine entre-temps
    assert lib.last_resumable()["uri"] == "uri://a"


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
