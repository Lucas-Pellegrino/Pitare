import json

from pitare.config import Settings, load_settings, save_settings


def test_roundtrip(tmp_path):
    path = tmp_path / "settings.json"
    s = Settings(daemon_port=65220, player_path="/usr/bin/mpv", theme="dark")
    save_settings(s, path)
    loaded = load_settings(path)
    assert loaded.daemon_port == 65220
    assert loaded.player_path == "/usr/bin/mpv"
    assert loaded.theme == "dark"


def test_load_settings_normalizes_light_theme(tmp_path):
    """Thème clair supprimé (2026-12-13) : un ancien fichier avec \"light\" charge dark."""
    p = tmp_path / "settings.json"
    p.write_text(json.dumps({"theme": "light"}), encoding="utf-8")
    assert load_settings(p).theme == "dark"
    p.write_text(json.dumps({"theme": 42}), encoding="utf-8")
    assert load_settings(p).theme == "dark"


def test_missing_file_returns_defaults(tmp_path):
    loaded = load_settings(tmp_path / "nope.json")
    assert loaded == Settings()


def test_unknown_keys_ignored(tmp_path):
    path = tmp_path / "settings.json"
    path.write_text(json.dumps({"daemon_port": 1234, "inconnu": True}))
    loaded = load_settings(path)
    assert loaded.daemon_port == 1234


def test_load_settings_migrates_old_default_port(tmp_path):
    import json

    from pitare.config import load_settings

    p = tmp_path / "settings.json"
    p.write_text(json.dumps({"daemon_port": 7070, "theme": "light"}))
    s = load_settings(p)
    assert s.daemon_port == 65220
    assert s.theme == "dark"  # normalisé (thème clair supprimé)


def test_disabled_providers_roundtrip(tmp_path):
    from pitare.config import Settings, load_settings, save_settings

    s = Settings()
    s.disabled_providers = ["internet_archive"]
    save_settings(s, tmp_path / "settings.json")
    assert load_settings(tmp_path / "settings.json").disabled_providers == ["internet_archive"]


def test_window_geometry_roundtrip(tmp_path):
    from pitare.config import Settings, load_settings, save_settings

    s = Settings()
    s.window_geometry = "QUJDREVG"
    save_settings(s, tmp_path / "settings.json")
    assert load_settings(tmp_path / "settings.json").window_geometry == "QUJDREVG"


def test_load_settings_bad_types_fall_back_to_defaults(tmp_path):
    """Types invalides dans settings.json -> défaut, pas de crash au démarrage."""
    import json

    from pitare.config import Settings, load_settings

    p = tmp_path / "settings.json"
    p.write_text(json.dumps({"daemon_port": "abc", "window_geometry": 123, "theme": 42}), encoding="utf-8")
    s = load_settings(p)
    assert s.daemon_port == Settings().daemon_port
    assert s.window_geometry == ""
    assert s.theme == Settings().theme


def test_load_settings_non_dict_keeps_defaults(tmp_path):
    from pitare.config import Settings, load_settings

    p = tmp_path / "settings.json"
    p.write_text('"juste une string"', encoding="utf-8")
    assert load_settings(p) == Settings()


def test_save_settings_is_atomic(tmp_path):
    import json
    import os

    from pitare.config import Settings, save_settings

    p = tmp_path / "settings.json"
    save_settings(Settings(), p)
    assert json.loads(p.read_text(encoding="utf-8"))["daemon_port"] == 65220
    assert not os.path.exists(str(p) + ".tmp") and not (tmp_path / "settings.json.tmp").exists()


def test_app_cache_size_counts_only_cache_subdirs(tmp_path):
    from pitare.config import app_cache_size

    for sub in ("thumbs", "anime", "subtitles"):
        d = tmp_path / sub
        d.mkdir(parents=True)
        (d / "f.bin").write_bytes(b"x" * 1000)
    (tmp_path / "thumbs" / "nested").mkdir()
    (tmp_path / "thumbs" / "nested" / "g.img").write_bytes(b"y" * 500)
    (tmp_path / "daemon").mkdir()
    (tmp_path / "daemon" / "elementum.log").write_bytes(b"z" * 9000)  # PAS un cache
    (tmp_path / "settings.json").write_text("{}", encoding="utf-8")
    assert app_cache_size(tmp_path) == 3500


def test_clear_app_cache_empties_caches_and_preserves_rest(tmp_path):
    from pitare.config import CACHE_SUBDIRS, clear_app_cache

    for sub in CACHE_SUBDIRS:
        d = tmp_path / sub
        d.mkdir(parents=True)
        (d / "f.bin").write_bytes(b"x" * 2048)
    (tmp_path / "thumbs" / "nested").mkdir()
    (tmp_path / "thumbs" / "nested" / "g.img").write_bytes(b"y" * 1024)
    for keep in ("daemon/elementum.log", "bin/elementum.exe", "settings.json", "library.json", "pitare.log"):
        f = tmp_path / keep
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_bytes(b"keep")
    freed = clear_app_cache(tmp_path)
    assert freed == 3 * 2048 + 1024
    for sub in CACHE_SUBDIRS:
        assert not any((tmp_path / sub).rglob("*")), sub  # vide (sous-dossiers compris)
    for keep in ("daemon/elementum.log", "bin/elementum.exe", "settings.json", "library.json", "pitare.log"):
        assert (tmp_path / keep).exists(), keep
    # idempotent : 2e appel libère 0
    assert clear_app_cache(tmp_path) == 0


def test_default_grid_columns_seeders_in_actions_out():
    """Grilles torrents (2026-12-16) : seeders visible par défaut, colonne actions supprimée."""
    s = Settings()
    assert "seeders" in s.streams_columns
    assert "actions" not in s.streams_columns
    assert "seeders" in s.search_columns
    assert "actions" not in s.search_columns


def test_text_scale_default_is_100():
    assert Settings().text_scale == 100


def test_text_scale_roundtrip(tmp_path):
    s = Settings()
    s.text_scale = 150
    save_settings(s, tmp_path / "settings.json")
    assert load_settings(tmp_path / "settings.json").text_scale == 150


def test_text_scale_clamped_to_slider_range(tmp_path):
    """Le slider fait 80-200 % : toute valeur chargée hors plage est clampée."""
    p = tmp_path / "settings.json"
    p.write_text(json.dumps({"text_scale": 500}), encoding="utf-8")
    assert load_settings(p).text_scale == 200
    p.write_text(json.dumps({"text_scale": 10}), encoding="utf-8")
    assert load_settings(p).text_scale == 80


def test_text_scale_bad_type_falls_back_to_default(tmp_path):
    p = tmp_path / "settings.json"
    p.write_text(json.dumps({"text_scale": "abc"}), encoding="utf-8")
    assert load_settings(p).text_scale == 100


def test_recent_searches_default_empty():
    from pitare.config import Settings
    assert Settings().recent_searches == []


def test_recent_searches_roundtrip(tmp_path):
    from pitare.config import Settings, load_settings, save_settings
    path = tmp_path / "settings.json"
    s = Settings(recent_searches=["big buck bunny", "debian"])
    save_settings(s, path)
    assert load_settings(path).recent_searches == ["big buck bunny", "debian"]


def test_record_search_dedup_cap_and_persist(tmp_path):
    from pitare.config import Settings, load_settings, record_search
    path = tmp_path / "settings.json"
    s = Settings()
    for q in ["a", "b", "c", "a", "d"]:
        record_search(s, q, path)
    # dédup : "a" remonté en tête, pas de doublon ; ordre = dernier d'abord
    assert s.recent_searches == ["d", "a", "c", "b"]
    # persistance
    assert load_settings(path).recent_searches == ["d", "a", "c", "b"]
    # plafond à 8
    for i in range(20):
        record_search(s, f"q{i}", path)
    assert len(s.recent_searches) == 8
    assert s.recent_searches[0] == "q19"


def test_record_search_ignores_blank(tmp_path):
    from pitare.config import Settings, record_search
    s = Settings()
    record_search(s, "   ", tmp_path / "s.json")
    record_search(s, "", tmp_path / "s.json")
    assert s.recent_searches == []
