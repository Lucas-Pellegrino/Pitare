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
