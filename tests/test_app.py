"""Tests de pitare.app : extraction du daemon vers un chemin stable, purge."""


import os

import pytest
from PySide6.QtWidgets import QApplication


@pytest.fixture(scope="module")
def app():
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
    application = QApplication.instance() or QApplication([])
    os.environ.pop("QT_QPA_PLATFORM", None)
    yield application
    application.quit()


def test_extract_bundled_daemon_copies_and_is_stable(tmp_path):
    from pitare.app import extract_bundled_daemon

    src = tmp_path / "src" / "elementum.exe"
    src.parent.mkdir()
    src.write_bytes(b"BINAIRE-V1")
    dest = extract_bundled_daemon(str(src), tmp_path / "bin")
    assert dest == str(tmp_path / "bin" / "elementum.exe")
    assert (tmp_path / "bin" / "elementum.exe").read_bytes() == b"BINAIRE-V1"
    # deuxième appel : même chemin, pas de recopie
    assert extract_bundled_daemon(str(src), tmp_path / "bin") == dest


def test_extract_bundled_daemon_updates_on_change(tmp_path):
    from pitare.app import extract_bundled_daemon

    src = tmp_path / "elementum.exe"
    src.write_bytes(b"V1")
    dest = extract_bundled_daemon(str(src), tmp_path / "bin")
    src.write_bytes(b"BINAIRE-V2-PLUS-LONG")
    assert extract_bundled_daemon(str(src), tmp_path / "bin") == dest
    assert (tmp_path / "bin" / "elementum.exe").read_bytes() == b"BINAIRE-V2-PLUS-LONG"


def test_ensure_daemon_binary_frozen_uses_stable_path(tmp_path, monkeypatch):
    import pitare.app as app_mod
    from pitare.config import Settings

    fake_bundled = tmp_path / "_MEI12345" / "elementum.exe"
    fake_bundled.parent.mkdir()
    fake_bundled.write_bytes(b"DAEMON")
    monkeypatch.setattr(app_mod.sys, "frozen", True, raising=False)
    monkeypatch.setattr(app_mod, "_bundled_daemon", lambda: str(fake_bundled))
    monkeypatch.setattr(app_mod, "default_config_dir", lambda: tmp_path / "cfg")
    s = Settings()
    app_mod.ensure_daemon_binary(s)
    assert s.daemon_path == str(tmp_path / "cfg" / "bin" / "elementum.exe")
    assert "_MEI" not in s.daemon_path


def test_purge_extracted_daemon_removes_and_reinstall_restores(tmp_path):
    from pitare.app import extract_bundled_daemon, purge_extracted_daemon

    src = tmp_path / "elementum.exe"
    src.write_bytes(b"DAEMON")
    dest = extract_bundled_daemon(str(src), tmp_path / "bin")
    assert purge_extracted_daemon(tmp_path / "bin") is True
    assert not (tmp_path / "bin" / "elementum.exe").exists()
    assert purge_extracted_daemon(tmp_path / "bin") is False  # rien à supprimer
    # le prochain lancement réinstalle depuis le paquet
    assert extract_bundled_daemon(str(src), tmp_path / "bin") == dest
    assert (tmp_path / "bin" / "elementum.exe").read_bytes() == b"DAEMON"


def test_purge_extracted_daemon_removes_orphan_tmp(tmp_path):
    from pitare.app import purge_extracted_daemon

    d = tmp_path / "bin"
    d.mkdir()
    (d / "elementum.exe.tmp").write_bytes(b"morceau")
    assert purge_extracted_daemon(d) is True
    assert not (d / "elementum.exe.tmp").exists()


def test_ensure_daemon_binary_source_keeps_path(monkeypatch):
    """Mode source (non gelé) : pas de téléchargement, daemon_path = PATH."""
    import pitare.app as app_mod
    from pitare.config import Settings

    monkeypatch.setattr(app_mod.sys, "frozen", False, raising=False)
    monkeypatch.setattr(app_mod, "_bundled_daemon", lambda: None)
    s = Settings()
    app_mod.ensure_daemon_binary(s)
    assert s.daemon_path == "elementum"


def test_purge_ui_button(app, tmp_path, monkeypatch):
    """Le bouton Purger de l'onglet Paramètres supprime le daemon extrait."""
    from PySide6.QtWidgets import QMessageBox

    import pitare.ui.settings_view as sv
    from pitare.config import Settings
    from pitare.ui.settings_view import SettingsView

    bin_dir = tmp_path / "cfg" / "bin"
    bin_dir.mkdir(parents=True)
    (bin_dir / "elementum.exe").write_bytes(b"DAEMON")
    monkeypatch.setattr(sv, "default_config_dir", lambda: tmp_path / "cfg")
    monkeypatch.setattr(
        QMessageBox, "question", staticmethod(lambda *a, **k: QMessageBox.StandardButton.Yes)
    )
    view = SettingsView(Settings(), client=None)
    view._on_purge_daemon()
    assert not (bin_dir / "elementum.exe").exists()
    assert view.purge_status.text()
    view.close()
