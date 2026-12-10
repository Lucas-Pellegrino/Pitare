import json

from pitare.config import Settings, load_settings, save_settings


def test_roundtrip(tmp_path):
    path = tmp_path / "settings.json"
    s = Settings(daemon_port=65220, player_path="/usr/bin/mpv", theme="light")
    save_settings(s, path)
    loaded = load_settings(path)
    assert loaded.daemon_port == 65220
    assert loaded.player_path == "/usr/bin/mpv"
    assert loaded.theme == "light"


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
    assert s.theme == "light"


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
