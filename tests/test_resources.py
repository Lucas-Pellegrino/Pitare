"""Tests du resolutionnaire de ressources embarquees (PyInstaller onefile)."""

from __future__ import annotations

import os
import sys
from pathlib import Path

from pitare.resources import bundled_resource


def test_bundled_resource_none_en_mode_source(monkeypatch):
    monkeypatch.delattr(sys, "frozen", raising=False)
    assert bundled_resource("elementum.exe") is None


def test_bundled_resource_pointe_meipass_en_mode_gele(monkeypatch, tmp_path):
    fake = tmp_path / "elementum.exe"
    fake.write_bytes(b"MZ")
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "_MEIPASS", str(tmp_path), raising=False)
    assert bundled_resource("elementum.exe") == str(fake)
    assert bundled_resource("absent.bin") is None


def test_main_ecrit_un_crash_log(tmp_path, monkeypatch):
    import types

    import pitare.__main__ as entry

    fake_app = types.ModuleType("pitare.app")

    def boom():
        raise RuntimeError("plantage de test")

    fake_app.main = boom
    monkeypatch.setitem(sys.modules, "pitare.app", fake_app)
    monkeypatch.setattr(
        "pitare.config.default_config_dir", lambda: tmp_path, raising=False
    )
    # offscreen le temps du test : le crash handler ne doit jamais ouvrir de
    # QMessageBox modale (sinon la suite bloque sur une fenetre reelle)
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
    try:
        rc = entry.main()
    finally:
        os.environ.pop("QT_QPA_PLATFORM", None)
    assert rc == 1
    log = tmp_path / "pitare-crash.log"
    assert log.exists()
    assert "plantage de test" in log.read_text(encoding="utf-8")
