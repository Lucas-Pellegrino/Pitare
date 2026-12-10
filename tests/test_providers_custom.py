"""Tests unitaires de pitare.providers_custom (définitions Burst JSON perso)."""


import json

import pytest

from pitare.providers_custom import (
    custom_providers_dir,
    install_definition_file,
    list_custom_files,
    remove_custom_file,
    validate_definition_file,
)


def _write(tmp_path, name, data):
    p = tmp_path / name
    p.write_text(json.dumps(data), encoding="utf-8")
    return p


def test_validate_ok(tmp_path):
    f = _write(tmp_path, "mine.json", {"myprov": {"name": "My", "base_url": "https://x.example/QUERY", "enabled": True}})
    ids, err = validate_definition_file(f)
    assert err is None and ids == ["myprov"]


def test_validate_rejects_non_dict(tmp_path):
    f = _write(tmp_path, "bad.json", ["not", "a", "dict"])
    ids, err = validate_definition_file(f)
    assert ids == [] and err is not None


def test_validate_rejects_broken_json(tmp_path):
    p = tmp_path / "broken.json"
    p.write_text("{broken", encoding="utf-8")
    ids, err = validate_definition_file(p)
    assert ids == [] and err is not None


def test_validate_rejects_entry_without_base_url(tmp_path):
    f = _write(tmp_path, "nourl.json", {"myprov": {"name": "My"}})
    ids, err = validate_definition_file(f)
    assert err is not None


def test_validate_rejects_non_dict_entry(tmp_path):
    f = _write(tmp_path, "badentry.json", {"myprov": "hello"})
    ids, err = validate_definition_file(f)
    assert err is not None


def test_install_copies_into_dir(tmp_path):
    src = _write(tmp_path, "src.json", {"p1": {"name": "P1", "base_url": "https://a.example/Q"}})
    dest_dir = tmp_path / "providers"
    dest_dir.mkdir()
    dest = install_definition_file(src, dest_dir)
    assert dest == dest_dir / "src.json"
    assert json.loads(dest.read_text(encoding="utf-8"))["p1"]["name"] == "P1"


def test_install_refuses_reserved_names(tmp_path):
    src = _write(tmp_path, "settings.json", {"p": {"base_url": "https://a/Q"}})
    with pytest.raises(ValueError):
        install_definition_file(src, tmp_path)


def test_install_unique_name_when_exists(tmp_path):
    src = _write(tmp_path, "mine.json", {"p": {"base_url": "https://a/Q"}})
    dest_dir = tmp_path / "providers"
    dest_dir.mkdir()
    first = install_definition_file(src, dest_dir)
    second = install_definition_file(src, dest_dir)
    assert first != second and first.exists() and second.exists()


def test_list_custom_files_skips_reserved(tmp_path):
    (tmp_path / "settings.json").write_text("{}", encoding="utf-8")
    (tmp_path / "cookies.json").write_text("[]", encoding="utf-8")
    (tmp_path / "providers.default.json").write_text("{}", encoding="utf-8")
    (tmp_path / "10-mine.json").write_text("{}", encoding="utf-8")
    (tmp_path / "providers.json").write_text("{}", encoding="utf-8")
    (tmp_path / "notes.txt").write_text("x", encoding="utf-8")
    names = [p.name for p in list_custom_files(tmp_path)]
    assert sorted(names) == ["10-mine.json", "providers.json"]


def test_remove_custom_file(tmp_path):
    f = tmp_path / "10-mine.json"
    f.write_text("{}", encoding="utf-8")
    assert remove_custom_file(tmp_path, "10-mine.json") is True
    assert not f.exists()
    assert remove_custom_file(tmp_path, "10-mine.json") is False
    assert remove_custom_file(tmp_path, "../evil.json") is False  # path traversal


def test_custom_providers_dir_ends_with_daemon_providers(monkeypatch, tmp_path):
    import pitare.providers_custom as pc

    monkeypatch.setattr(pc, "default_config_dir", lambda: tmp_path)
    assert custom_providers_dir() == tmp_path / "daemon" / "providers"
