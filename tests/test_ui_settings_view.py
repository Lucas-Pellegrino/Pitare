"""Tests offscreen de l'onglet Paramètres (SettingsView) : providers daemon/Burst,
apply, providers légaux, providers custom."""


import json
import os

import pytest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QFrame, QMessageBox, QPushButton, QScrollArea


@pytest.fixture(scope="module")
def app():
    """Une seule QApplication pour tout le module (Qt offscreen)."""
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
    application = QApplication.instance() or QApplication([])
    os.environ.pop("QT_QPA_PLATFORM", None)
    yield application
    application.quit()



def wait_poll(view, attr="_poll_worker", timeout=5.0):
    """Attend la fin d'un PollWorker et delivre son signal done (qWait pompe les events)."""
    import time

    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        w = getattr(view, attr, None)
        if w is not None and w.isRunning():
            w.wait(100)
        QTest.qWait(20)
        if getattr(view, attr, None) is None:
            return True
    return getattr(view, attr, None) is None

class FakeClient:
    def __init__(self):
        self.providers = [
            {"id": "yts", "name": "YTS", "enabled": True},
            {"id": "rarbg", "name": "RARBG", "enabled": False},
        ]
        self.toggled = []

    def list_providers(self, fast=False):
        return self.providers

    def set_provider_enabled(self, pid, enabled):
        self.toggled.append((pid, enabled))
        for p in self.providers:
            if p["id"] == pid:
                p["enabled"] = enabled
        return {"id": pid, "enabled": enabled}


def test_daemon_providers_excludes_legal(app):
    """Les providers du daemon listés sont les tiers (Burst) : les ids légaux sont exclus."""
    from pitare.config import Settings
    from pitare.ui.settings_view import SettingsView, load_legal_providers

    legal_ids = {str(p.get("id") or p["name"]) for p in load_legal_providers()}
    client = FakeClient()
    client.providers.insert(0, {"id": sorted(legal_ids)[0], "name": "Legal", "enabled": True})
    view = SettingsView(Settings(), client)
    view.refresh_daemon_providers()
    assert wait_poll(view, "_providers_worker")
    ids = [view.daemon_list.item(i).data(Qt.ItemDataRole.UserRole) for i in range(view.daemon_list.count())]
    assert sorted(ids) == ["rarbg", "yts"]  # le provider légal est exclu
    view.close()


def test_burst_providers_visible_and_toggleable(app):
    """Les providers ajoutés par Burst apparaissent cochés et peuvent être désactivés."""
    from pitare.config import Settings
    from pitare.ui.settings_view import SettingsView

    client = FakeClient()
    view = SettingsView(Settings(), client)
    view.refresh_daemon_providers()
    assert wait_poll(view, "_providers_worker")
    assert view.daemon_list.count() == 2
    yts = next(
        view.daemon_list.item(i)
        for i in range(view.daemon_list.count())
        if view.daemon_list.item(i).data(Qt.ItemDataRole.UserRole) == "yts"
    )
    assert yts.checkState() == Qt.CheckState.Checked
    yts.setCheckState(Qt.CheckState.Unchecked)
    assert ("yts", False) in client.toggled
    view.close()


def test_daemon_unreachable_shows_empty_state(app):
    from pitare.config import Settings
    from pitare.ui.settings_view import SettingsView

    class OfflineClient:
        def list_providers(self, fast=False):
            raise ConnectionError("daemon down")

    view = SettingsView(Settings(), OfflineClient())
    view.refresh_daemon_providers()
    assert wait_poll(view, "_providers_worker")
    assert view.daemon_list.count() == 0
    assert view.daemon_empty.isVisibleTo(view)
    view.close()


def test_apply_persists_and_emits(app, tmp_path, monkeypatch):
    import pitare.ui.settings_view as sv
    from pitare.config import Settings
    from pitare.ui.settings_view import SettingsView

    monkeypatch.setattr(sv, "default_config_dir", lambda: tmp_path)
    settings = Settings()
    view = SettingsView(settings, FakeClient())
    fired = []
    view.settings_applied.connect(lambda: fired.append(True))
    view.port.setValue(65000)
    view._on_apply()
    assert settings.daemon_port == 65000
    assert fired == [True]
    data = json.loads((tmp_path / "settings.json").read_text(encoding="utf-8"))
    assert data["daemon_port"] == 65000
    view.close()


def test_anime_origins_empty_list_round_trip(app, tmp_path, monkeypatch):
    """Constat #20 : [] est un choix valide (« aucune origine supplémentaire »),
    distinct de None/absent (qui retombe sur le défaut ["FR"])."""
    import pitare.ui.settings_view as sv
    from pitare.config import Settings
    from pitare.ui.settings_view import SettingsView

    monkeypatch.setattr(sv, "default_config_dir", lambda: tmp_path)
    settings = Settings()
    settings.anime_tmdb_origins = []
    view = SettingsView(settings, FakeClient())
    assert not any(cb.isChecked() for cb in view.origin_boxes.values()), "[] -> aucune case coché"
    view._on_apply()
    assert settings.anime_tmdb_origins == []
    data = json.loads((tmp_path / "settings.json").read_text(encoding="utf-8"))
    assert data["anime_tmdb_origins"] == []
    view.close()


def test_legal_uncheck_goes_to_disabled(app):
    from pitare.config import Settings
    from pitare.ui.settings_view import SettingsView

    settings = Settings()
    view = SettingsView(settings, FakeClient())
    item = view.legal_list.item(0)
    item.setCheckState(Qt.CheckState.Unchecked)
    assert str(item.data(Qt.ItemDataRole.UserRole)) in settings.disabled_providers
    view.close()


def test_accent_validation_disables_apply(app):
    from pitare.config import Settings
    from pitare.ui.settings_view import SettingsView

    view = SettingsView(Settings(), FakeClient())
    assert view._valid_accent("#4F46E5")
    assert not view._valid_accent("invalide")
    view.accent.setText("invalide")
    assert not view._apply_btn.isEnabled()
    view.accent.setText("#4F46E5")
    assert view._apply_btn.isEnabled()
    view.close()


def test_accent_colorpicker_writes_hex_and_cancel_keeps(app, monkeypatch):
    """Colorpicker (bouton goutte) : QColorDialog -> hex écrite dans le champ, pastille
    + bouton Appliquer mis à jour via _on_accent_changed ; annulation = aucun changement."""
    from PySide6.QtGui import QColor
    from PySide6.QtWidgets import QColorDialog

    from pitare.config import Settings
    from pitare.ui.settings_view import SettingsView

    view = SettingsView(Settings(), FakeClient())
    assert view.accent_pick_btn.toolTip()  # clé i18n résolue
    monkeypatch.setattr(QColorDialog, "getColor", staticmethod(lambda *a, **k: QColor("#FF8800")))
    view.accent_pick_btn.click()
    assert view.accent.text() == "#FF8800"
    assert view._apply_btn.isEnabled()
    assert "#FF8800" in view.accent_swatch.styleSheet()
    # annulation : QColor invalide -> le champ ne bouge pas
    monkeypatch.setattr(QColorDialog, "getColor", staticmethod(lambda *a, **k: QColor()))
    view.accent_pick_btn.click()
    assert view.accent.text() == "#FF8800"
    view.close()


def test_path_browse_buttons(app):
    from pitare.config import Settings
    from pitare.ui.settings_view import SettingsView

    view = SettingsView(Settings(), FakeClient())
    for attr in ("daemon_browse", "cache_browse", "install_browse", "player_browse"):
        assert isinstance(getattr(view, attr), QPushButton), attr
    view.close()


def test_restart_button_uses_manager(app):
    from pitare.config import Settings
    from pitare.ui.settings_view import SettingsView

    class FakeManager:
        def __init__(self):
            self.stopped = False
            self.started = False

        def stop(self):
            self.stopped = True

        def ensure_running(self):
            self.started = True
            return True

    class FakeClient2(FakeClient):
        def health(self):
            return {"online": True, "version": "0.2.0-patch"}

    m = FakeManager()
    view = SettingsView(Settings(), FakeClient2(), manager=m)
    fired = []
    view.daemon_restarted.connect(lambda ok: fired.append(ok))
    view._on_restart_daemon()
    view._restart_worker.wait(5000)
    app.processEvents()  # délivre le signal émis depuis le QThread
    assert m.stopped and m.started
    assert fired == [True]
    assert "0.2.0-patch" in view.restart_status.text()
    view.close()


def test_settings_has_sticky_action_bar(app):
    """F13 : le bouton Appliquer est ancré dans une barre d'actions dédiée en bas DU
    PANNEAU (QFrame#settingsActionBar enfant du SettingsView), jamais flottant dans
    le coin de la main window ; le contenu scrolle au-dessus de la barre."""
    from pitare.config import Settings
    from pitare.ui.settings_view import SettingsView

    view = SettingsView(Settings(), FakeClient())
    view.resize(900, 700)
    view.show()
    QTest.qWait(50)

    apply_btn = view.findChild(QPushButton, "applyBtn")
    assert apply_btn is not None, "bouton Appliquer introuvable (objectName 'applyBtn')"

    bar = view.findChild(QFrame, "settingsActionBar")
    assert bar is not None, "pas de barre d'actions dédiée dans le panneau settings"

    # le bouton vit DANS la barre, et la barre est ancrée au panneau (pas à la main window)
    assert apply_btn.parentWidget() is bar
    assert bar.parentWidget() is view

    # visuellement en bas du panneau après show + layout (y dans le repère du panneau)
    assert bar.y() > view.height() * 0.5
    btn_y_in_view = apply_btn.mapTo(view, QPoint(0, 0)).y()
    assert btn_y_in_view > view.height() * 0.5

    # le contenu scrolle AU-DESSUS de la barre (la barre est sticky, pas dans le scroll)
    scroll = view.findChild(QScrollArea, "settingsScroll")
    assert scroll is not None
    assert scroll.y() + scroll.height() <= bar.y() + 1
    view.close()


def test_custom_files_listed_and_removable(app, tmp_path, monkeypatch):
    import pitare.providers_custom as pc
    from pitare.config import Settings
    from pitare.ui.settings_view import SettingsView

    monkeypatch.setattr(pc, "default_config_dir", lambda: tmp_path)
    providers_dir = tmp_path / "daemon" / "providers"
    providers_dir.mkdir(parents=True)
    (providers_dir / "10-mine.json").write_text('{"p": {"base_url": "https://a/Q"}}', encoding="utf-8")
    (providers_dir / "settings.json").write_text("{}", encoding="utf-8")
    view = SettingsView(Settings(), FakeClient())
    view.refresh_custom_files()
    assert view.custom_list.count() == 1
    assert view.custom_list.item(0).data(Qt.ItemDataRole.UserRole) == "10-mine.json"
    view.custom_list.item(0).setSelected(True)
    view._on_remove_custom_file()
    assert view.custom_list.count() == 0
    assert not (providers_dir / "10-mine.json").exists()
    assert view.custom_empty.isVisibleTo(view)
    view.close()


def test_clear_cache_button_empties_app_cache(app, tmp_path, monkeypatch):
    """Bouton « Vider le cache » : confirmation puis suppression de thumbs/anime/subtitles
    (sous-dossiers compris) en gardant daemon/bin/settings, avec la taille libérée affichée ;
    cache déjà vide -> message dédié sans confirmation."""
    import pitare.ui.settings_view as sv
    from pitare.config import Settings
    from pitare.i18n import tr
    from pitare.ui.settings_view import SettingsView

    monkeypatch.setattr(sv, "default_config_dir", lambda: tmp_path)
    for sub in ("thumbs", "anime", "subtitles"):
        d = tmp_path / sub
        d.mkdir(parents=True)
        (d / "f.bin").write_bytes(b"x" * 2048)
    (tmp_path / "thumbs" / "nested").mkdir()
    (tmp_path / "thumbs" / "nested" / "g.img").write_bytes(b"y" * 1024)
    (tmp_path / "daemon").mkdir()
    (tmp_path / "daemon" / "elementum.log").write_bytes(b"log")
    (tmp_path / "bin").mkdir()
    (tmp_path / "bin" / "elementum.exe").write_bytes(b"exe")
    (tmp_path / "settings.json").write_text("{}", encoding="utf-8")

    view = SettingsView(Settings(), FakeClient())
    asked = []
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: asked.append(a) or QMessageBox.StandardButton.Yes)
    view._on_clear_cache()
    assert len(asked) == 1  # confirmation demandée (avec la taille dans le message)
    assert "Mo" in asked[0][2] or "Ko" in asked[0][2]
    for sub in ("thumbs", "anime", "subtitles"):
        assert not any((tmp_path / sub).rglob("*")), sub
    assert (tmp_path / "daemon" / "elementum.log").exists()
    assert (tmp_path / "bin" / "elementum.exe").exists()
    assert (tmp_path / "settings.json").exists()
    assert "libérés" in view.cache_status.text()

    def _no_confirm(*a, **k):
        raise AssertionError("pas de confirmation quand le cache est vide")

    monkeypatch.setattr(QMessageBox, "question", _no_confirm)
    view._on_clear_cache()
    assert view.cache_status.text() == tr("settings.cache_clear_none")
    view.close()


def test_settings_search_filters_rows(app, tmp_path, monkeypatch):
    """Champ de recherche des réglages : filtre les lignes du formulaire, une section
    reste visible si elle ou l'une de ses lignes matche."""
    from pitare.config import Settings
    from pitare.ui.settings_view import SettingsView

    monkeypatch.setattr("pitare.ui.settings_view.default_config_dir", lambda: tmp_path)
    view = SettingsView(Settings(), client=None)
    form = view._form
    n = form.rowCount()
    assert n > 5
    # recherche « daemon » : la section daemon et ses lignes restent visibles
    from PySide6.QtWidgets import QFormLayout

    view._apply_settings_filter("daemon")
    rows_visible = [form.isRowVisible(i) for i in range(n)]
    assert any(rows_visible), "au moins une ligne visible"
    # la section daemon (label) doit être visible
    sec_idx = []
    for i in range(n):
        for role in (QFormLayout.ItemRole.LabelRole, QFormLayout.ItemRole.SpanningRole):
            it = form.itemAt(i, role)
            w = it.widget() if it else None
            if w in view._section_labels and "daemon" in (w.text() or "").lower():
                sec_idx.append(i)
                break
    assert sec_idx and all(rows_visible[i] for i in sec_idx)
    # une recherche absurde masque tout
    view._apply_settings_filter("zzzzqqqq")
    assert not any(form.isRowVisible(i) for i in range(n))
    # reset
    view._apply_settings_filter("")
    assert all(form.isRowVisible(i) for i in range(n))
    view.deleteLater()


def test_text_scale_slider_exists_with_range(app):
    """Slider taille du texte : plage 80-200, pas 10, valeur initiale depuis settings."""
    from pitare.config import Settings
    from pitare.ui.settings_view import SettingsView

    settings = Settings()
    settings.text_scale = 180
    view = SettingsView(settings, FakeClient())
    assert view.text_scale.minimum() == 80
    assert view.text_scale.maximum() == 200
    assert view.text_scale.singleStep() == 10
    assert view.text_scale.value() == 180
    assert view.text_scale_value.text() == "180 %"
    view.close()


def test_text_scale_slider_release_applies_and_persists(app, tmp_path, monkeypatch):
    """Au relâchement : settings.text_scale maj, settings_applied émis, settings.json écrit."""
    import pitare.ui.settings_view as sv
    from pitare.config import Settings
    from pitare.ui.settings_view import SettingsView

    monkeypatch.setattr(sv, "default_config_dir", lambda: tmp_path)
    settings = Settings()
    view = SettingsView(settings, FakeClient())
    fired = []
    view.settings_applied.connect(lambda: fired.append(True))
    view.text_scale.setValue(150)
    assert view.text_scale_value.text() == "150 %"  # label live pendant le drag
    view.text_scale.sliderReleased.emit()
    assert settings.text_scale == 150
    assert fired == [True]
    data = json.loads((tmp_path / "settings.json").read_text(encoding="utf-8"))
    assert data["text_scale"] == 150
    view.close()


def test_on_apply_persists_text_scale(app, tmp_path, monkeypatch):
    import pitare.ui.settings_view as sv
    from pitare.config import Settings
    from pitare.ui.settings_view import SettingsView

    monkeypatch.setattr(sv, "default_config_dir", lambda: tmp_path)
    settings = Settings()
    view = SettingsView(settings, FakeClient())
    view.text_scale.setValue(120)
    view._on_apply()
    assert settings.text_scale == 120
    data = json.loads((tmp_path / "settings.json").read_text(encoding="utf-8"))
    assert data["text_scale"] == 120
    view.close()
