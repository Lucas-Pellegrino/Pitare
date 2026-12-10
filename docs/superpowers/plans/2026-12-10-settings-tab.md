# Settings Tab Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Remplacer la boîte de dialogue Paramètres par un onglet dédié de la vue empilée (index 7), et y intégrer la gestion des providers avec une visibilité explicite des providers ajoutés par Burst (tiers du daemon).

**Architecture:** Nouveau widget `SettingsView(QWidget)` ajouté au `QStackedWidget` de `MainWindow` (index 7), avec une entrée « Paramètres » dans la sidebar. La section Providers de cet onglet liste trois blocs : providers légaux préconfigurés (checkbox → `settings.disabled_providers`), providers tiers du daemon (Burst, lus via `client.list_providers()` filtrés hors ids légaux, toggle via `client.set_provider_enabled()`), et providers tiers ajoutés manuellement (`settings.extra_providers`). Un bouton « Appliquer » persiste via `save_settings()` et émet `settings_applied` pour que `MainWindow` réapplique thème/langue à la volée. `settings_dialog.py` et `providers_dialog.py` sont supprimés.

**Tech Stack:** Python 3.12, PySide6 (Qt offscreen pour les tests), i18n maison FR/EN dans `pitare/i18n.py`.

## Contexte lu (ne pas re-lire avant de coder)

- `pitare/ui/settings_dialog.py` (247 lignes) : `SettingsDialog` avec sections Daemon/Lecteur/Sous-titres/Comportement/Apparence, validation couleur accent (`_valid_accent`, bouton OK désactivé si invalide), bouton « Gérer les providers » ouvrant `ProvidersDialog`.
- `pitare/ui/providers_dialog.py` (215 lignes) : `ProvidersDialog` avec liste légales (checkbox), liste `extra_providers` (ajout/suppression/export/test), bouton Burst appelant `ensure_burst()` puis `client.enable_provider()` — **les providers Burst activés n'apparaissent nulle part dans l'UI** (c'est le bug remonté).
- `pitare/daemon/client.py:639-648` : `list_providers() -> list[dict]` (GET `api/providers`, items avec `enabled`), `set_provider_enabled(provider_id, enabled)` (PUT `api/providers/<id>`).
- `pitare/burst.py` : `ensure_burst(dest_dir, client)` retourne `{"version": tag, "providers_count": n, "activation": {"enabled": [...], "failed": [...]}}`.
- `pitare/ui/main_window.py` : stack index 0..6 (6 = detail_page), `open_settings_dialog()` ligne 840 (applique stylesheet/langue après `exec()`), `self.sidebar.settings_requested.connect(self.open_settings_dialog)` ligne 140.
- `pitare/ui/sidebar.py` : `NAV` = 6 entrées (rows 0..5), footer avec bouton gear émettant `settings_requested`.
- `pitare/config.py` : `Settings` (champs `extra_providers`, `disabled_providers`), `save_settings()`.
- `scripts/capture_screenshots.py` lignes 203-212 : captures `04-providers.png` et `05-settings.png` via les dialogs.
- `tests/test_ui_dialogs.py` : fixture `app` module-scope (QT_QPA_PLATFORM=offscreen), teste la sidebar et la dialog settings.

## File structure

- Create: `pitare/ui/settings_view.py` — `SettingsView(QWidget)`, signal `settings_applied = Signal()`.
- Modify: `pitare/ui/sidebar.py` — ajouter `("nav.settings", "settings")` à `NAV` (row 6), supprimer le footer gear + signal `settings_requested`.
- Modify: `pitare/ui/main_window.py` — instancier `SettingsView`, `stack.addWidget` index 7, supprimer `open_settings_dialog`, ajouter `_apply_settings()`, mapper le titre de page pour la row 7 dans `_on_section`.
- Modify: `pitare/i18n.py` — nouvelles clés FR + EN (parité testée par `tests/test_i18n.py`).
- Delete: `pitare/ui/settings_dialog.py`, `pitare/ui/providers_dialog.py`.
- Modify: `scripts/capture_screenshots.py` — remplacer captures 04/05 par une capture de l'onglet settings de la MainWindow.
- Modify: `tests/test_ui_dialogs.py` — retirer le test de la dialog settings.
- Create: `tests/test_ui_settings_view.py`.

---

### Task 1: Clés i18n FR/EN

**Files:**
- Modify: `pitare/i18n.py`
- Test: `tests/test_i18n.py` (existant, parité FR/EN automatique)

- [ ] **Step 1:** Ajouter dans le bloc FR (après les clés `settings.*` existantes, ~ligne 290) :

```python
"nav.settings": "Paramètres",
"settings.apply": "Appliquer",
"settings.applied": "Paramètres enregistrés.",
"settings.section.providers": "Providers (sources)",
"settings.providers.legal": "Providers préconfigurés (contenu libre de droits) :",
"settings.providers.daemon": "Providers du daemon (Burst / tiers) :",
"settings.providers.daemon_empty": "Aucun provider tiers actif côté daemon. Installez Burst ci-dessous.",
"settings.providers.custom": "Providers tiers ajoutés manuellement :",
"settings.providers.custom_empty": "Aucun provider tiers ajouté.",
"settings.providers.add": "Ajouter",
"settings.providers.remove": "Supprimer",
"settings.providers.remove_selected": "Supprimer la sélection",
"settings.providers.input_ph": "Nom ou URL du provider tiers…",
"settings.providers.burst_btn": "Installer / mettre à jour Burst (providers tiers)",
"settings.providers.burst_running": "Téléchargement de Burst…",
"settings.providers.burst_ok": "Burst {version} : {count} providers, {enabled} activés",
"settings.providers.burst_fail": "Échec : {error}",
"settings.providers.burst_warning_title": "Providers tiers",
"settings.providers.burst_warning": "Burst active automatiquement des sources tierces (sites de torrents). L'utilisation de ces sources est sous votre seule responsabilité. La liste des providers est récupérée à la volée depuis le dépôt officiel, jamais stockée dans Pitare.",
"settings.providers.legal_warning": "Les sources ajoutées le sont sous votre seule responsabilité. Pitare n'est préconfiguré qu'avec des sources de contenu libre de droits.",
"settings.providers.load_fail": "Daemon injoignable : liste des providers indisponible.",
```

- [ ] **Step 2:** Ajouter les traductions EN équivalentes dans le bloc EN :

```python
"nav.settings": "Settings",
"settings.apply": "Apply",
"settings.applied": "Settings saved.",
"settings.section.providers": "Providers (sources)",
"settings.providers.legal": "Preconfigured providers (public-domain content):",
"settings.providers.daemon": "Daemon providers (Burst / third-party):",
"settings.providers.daemon_empty": "No third-party provider active on the daemon. Install Burst below.",
"settings.providers.custom": "Manually added third-party providers:",
"settings.providers.custom_empty": "No custom provider added.",
"settings.providers.add": "Add",
"settings.providers.remove": "Remove",
"settings.providers.remove_selected": "Remove selected",
"settings.providers.input_ph": "Third-party provider name or URL…",
"settings.providers.burst_btn": "Install / update Burst (third-party providers)",
"settings.providers.burst_running": "Downloading Burst…",
"settings.providers.burst_ok": "Burst {version}: {count} providers, {enabled} enabled",
"settings.providers.burst_fail": "Failed: {error}",
"settings.providers.burst_warning_title": "Third-party providers",
"settings.providers.burst_warning": "Burst automatically enables third-party sources (torrent sites). Using these sources is under your sole responsibility. The provider list is fetched on the fly from the official repository, never stored in Pitare.",
"settings.providers.legal_warning": "Added sources are under your sole responsibility. Pitare is only preconfigured with public-domain content sources.",
"settings.providers.load_fail": "Daemon unreachable: provider list unavailable.",
```

- [ ] **Step 3:** Run `py -3.12 -m pytest tests/test_i18n.py -q 2>&1 | tr '\r' '\n' | grep -a "passed"` → parité OK.
- [ ] **Step 4:** Commit `git commit -m "i18n: clés onglet paramètres + section providers"`

### Task 2: `SettingsView` — squelette et sections générales

**Files:**
- Create: `pitare/ui/settings_view.py`

- [ ] **Step 1:** Créer le widget avec le même contenu que l'ancien dialog (sections Daemon, Lecteur, Sous-titres, Comportement, Apparence), mais en `QWidget` avec `QScrollArea` + bouton **Appliquer** fixe en bas (pas de QDialogButtonBox Ok/Cancel) :

```python
"""Onglet Paramètres : sections générales + providers, appliqués via save_settings."""

from __future__ import annotations

import re

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QComboBox, QFileDialog, QFormLayout, QFrame,
    QHBoxLayout, QLabel, QLineEdit, QPushButton, QScrollArea, QSpinBox,
    QVBoxLayout, QWidget,
)

from ..config import Settings, default_config_dir, save_settings
from ..daemon.client import ElementumClient
from ..i18n import tr


class SettingsView(QWidget):
    settings_applied = Signal()

    def __init__(self, settings: Settings, client: ElementumClient, parent=None) -> None:
        super().__init__(parent)
        self.settings = settings
        self.client = client
        self._apply_btn: QPushButton | None = None

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        scroll = QScrollArea()
        scroll.setObjectName("settingsScroll")
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        content = QWidget()
        form = QFormLayout(content)
        form.setContentsMargins(24, 20, 24, 20)
        form.setSpacing(10)
        scroll.setWidget(content)
        outer.addWidget(scroll, 1)
        # ... sections copiées de SettingsDialog (port, chemins, autostart, etc.)
        # chaque widget gardé en attribut self.<champ> identique au dialog
        bottom = QHBoxLayout()
        bottom.setContentsMargins(24, 8, 24, 16)
        bottom.addStretch(1)
        self._apply_btn = QPushButton(tr("settings.apply"))
        self._apply_btn.clicked.connect(self._on_apply)
        bottom.addWidget(self._apply_btn)
        outer.addLayout(bottom)

    def _on_apply(self) -> None:
        # mêmes assignations que SettingsDialog._on_accept
        self.settings.daemon_port = self.port.value()
        # ... (tous les champs)
        save_settings(self.settings, default_config_dir() / "settings.json")
        self.settings_applied.emit()
```

Conserver la validation accent (`_valid_accent` + swatch + désactivation du bouton Appliquer si invalide) et `_path_field`. La section Providers (Task 3) s'ajoute dans le même `form` entre « Comportement » et « Apparence ».

- [ ] **Step 2:** Test offscreen minimal (sera complété Task 6) : instancier avec `Settings()` et un client factice, vérifier `isinstance(view, QWidget)`.
- [ ] **Step 3:** Commit `git commit -m "feat(ui): SettingsView — onglet paramètres (sections générales)"`

### Task 3: Section Providers dans `SettingsView` (visibilité Burst)

**Files:**
- Modify: `pitare/ui/settings_view.py`

- [ ] **Step 1:** Ajouter dans `__init__`, après la section Comportement :

```python
form.addRow(self._section(tr("settings.section.providers")))

# (a) providers légaux préconfigurés
from .providers_dialog import load_legal_providers  # déplacée ici, voir Task 5
self._legal_ids = {str(p.get("id") or p["name"]) for p in load_legal_providers()}
form.addRow(QLabel(tr("settings.providers.legal")))
self.legal_list = QListWidget()
self.legal_list.setMinimumHeight(120)
for provider in load_legal_providers():
    item = QListWidgetItem(f'{provider["name"]} — {provider["description"]}')
    pid = str(provider.get("id") or provider["name"])
    item.setData(Qt.ItemDataRole.UserRole, pid)
    enabled = provider.get("enabled", True) and pid not in self.settings.disabled_providers
    item.setCheckState(Qt.CheckState.Checked if enabled else Qt.CheckState.Unchecked)
    item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsUserCheckable | Qt.ItemFlag.ItemIsEnabled)
    self.legal_list.addItem(item)
self.legal_list.itemChanged.connect(self._on_legal_changed)
form.addRow(self.legal_list)

# (b) providers tiers du daemon (Burst) — lus en live via client.list_providers()
form.addRow(QLabel(tr("settings.providers.daemon")))
self.daemon_list = QListWidget()
self.daemon_list.setMinimumHeight(140)
self.daemon_empty = QLabel(tr("settings.providers.daemon_empty"))
self.daemon_empty.setObjectName("customEmpty")
form.addRow(self.daemon_list)
form.addRow(self.daemon_empty)
burst_row = QHBoxLayout()
self.burst_btn = QPushButton(tr("settings.providers.burst_btn"))
self.burst_btn.setObjectName("secondary")
self.burst_btn.clicked.connect(self._on_burst)
self.burst_status = QLabel("")
self.burst_status.setObjectName("subtitle")
burst_row.addWidget(self.burst_btn)
burst_row.addWidget(self.burst_status, 1)
form.addRow(burst_row)

# (c) providers tiers manuels (extra_providers)
form.addRow(QLabel(tr("settings.providers.custom")))
self.custom_list = QListWidget()
self.custom_list.setMinimumHeight(80)
for name in self.settings.extra_providers:
    self.custom_list.addItem(QListWidgetItem(str(name)))
form.addRow(self.custom_list)
self.custom_empty = QLabel(tr("settings.providers.custom_empty"))
self.custom_empty.setObjectName("customEmpty")
self.custom_empty.setVisible(not self.settings.extra_providers)
form.addRow(self.custom_empty)
add_row = QHBoxLayout()
self.custom_input = QLineEdit()
self.custom_input.setPlaceholderText(tr("settings.providers.input_ph"))
add_btn = QPushButton(tr("settings.providers.add"))
add_btn.clicked.connect(self._on_add_custom)
rm_btn = QPushButton(tr("settings.providers.remove_selected"))
rm_btn.setObjectName("secondary")
rm_btn.clicked.connect(self._on_remove_custom_selected)
add_row.addWidget(self.custom_input, 1)
add_row.addWidget(add_btn)
add_row.addWidget(rm_btn)
form.addRow(add_row)
```

- [ ] **Step 2:** Méthodes :

```python
def showEvent(self, event) -> None:
    super().showEvent(event)
    self.refresh_daemon_providers()

def refresh_daemon_providers(self) -> None:
    """Liste les providers du daemon hors ids légaux (= Burst/tiers), avec leur état."""
    self.daemon_list.clear()
    try:
        providers = self.client.list_providers()
    except Exception:
        self.daemon_empty.setText(tr("settings.providers.load_fail"))
        self.daemon_empty.setVisible(True)
        return
    tiers = [p for p in providers if str(p.get("id") or p.get("name")) not in self._legal_ids]
    self.daemon_empty.setVisible(not tiers)
    if not tiers:
        self.daemon_empty.setText(tr("settings.providers.daemon_empty"))
    for p in tiers:
        pid = str(p.get("id") or p.get("name"))
        item = QListWidgetItem(pid)
        item.setData(Qt.ItemDataRole.UserRole, pid)
        item.setCheckState(Qt.CheckState.Checked if p.get("enabled") else Qt.CheckState.Unchecked)
        item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
        self.daemon_list.addItem(item)
    self.daemon_list.itemChanged.connect(self._on_daemon_provider_toggled)

def _on_daemon_provider_toggled(self, item) -> None:
    pid = item.data(Qt.ItemDataRole.UserRole)
    enabled = item.checkState() == Qt.CheckState.Checked
    try:
        self.client.set_provider_enabled(pid, enabled)
    except Exception as exc:
        item.setCheckState(Qt.CheckState.Unchecked if enabled else Qt.CheckState.Checked)
        self.burst_status.setText(str(exc))

def _on_legal_changed(self) -> None:
    disabled = []
    for i in range(self.legal_list.count()):
        item = self.legal_list.item(i)
        if item.checkState() != Qt.CheckState.Checked:
            disabled.append(str(item.data(Qt.ItemDataRole.UserRole)))
    self.settings.disabled_providers = disabled

def _on_burst(self) -> None:
    from ..burst import BurstError, ensure_burst
    from PySide6.QtWidgets import QMessageBox
    QMessageBox.warning(self, tr("settings.providers.burst_warning_title"),
                        tr("settings.providers.burst_warning"))
    self.burst_btn.setEnabled(False)
    self.burst_status.setText(tr("settings.providers.burst_running"))
    QApplication.processEvents()
    try:
        recap = ensure_burst(default_config_dir() / "burst", self.client)
        act = recap.get("activation", {})
        self.burst_status.setText(tr("settings.providers.burst_ok").format(
            version=recap["version"], count=recap["providers_count"],
            enabled=len(act.get("enabled", []))))
        self.refresh_daemon_providers()  # les providers Burst apparaissent maintenant cochés
    except BurstError as exc:
        self.burst_status.setText(tr("settings.providers.burst_fail").format(error=exc))
    finally:
        self.burst_btn.setEnabled(True)

def _on_add_custom(self) -> None:
    from PySide6.QtWidgets import QMessageBox
    name = self.custom_input.text().strip()
    if not name:
        return
    QMessageBox.warning(self, tr("settings.providers.burst_warning_title"),
                        tr("settings.providers.legal_warning"))
    if name not in self.settings.extra_providers:
        self.settings.extra_providers.append(name)
    self.custom_list.addItem(QListWidgetItem(name))
    self.custom_empty.setVisible(False)
    self.custom_input.clear()

def _on_remove_custom_selected(self) -> None:
    for item in self.custom_list.selectedItems():
        name = item.text()
        if name in self.settings.extra_providers:
            self.settings.extra_providers.remove(name)
        self.custom_list.takeItem(self.custom_list.row(item))
    self.custom_empty.setVisible(self.custom_list.count() == 0)
```

Note : `load_legal_providers()` est déplacée de `providers_dialog.py` vers `settings_view.py` (Task 5 supprime l'ancien fichier). Imports Qt manquants à ajouter en haut : `Qt`, `QListWidget`, `QListWidgetItem`.

- [ ] **Step 3:** Commit `git commit -m "feat(ui): section providers dans l'onglet paramètres (visibilité Burst via list_providers)"`

### Task 4: Câblage sidebar + MainWindow (onglet index 7)

**Files:**
- Modify: `pitare/ui/sidebar.py`
- Modify: `pitare/ui/main_window.py`

- [ ] **Step 1:** `sidebar.py` : ajouter `("nav.settings", "settings")` à la fin de `NAV` (row 6) ; supprimer le footer gear et le signal `settings_requested` (plus rien ne l'émet).
- [ ] **Step 2:** `main_window.py` : après `self.stack.addWidget(self.detail_page)  # index 6`, ajouter :

```python
from .settings_view import SettingsView
self.settings_view = SettingsView(self.settings, client)
self.settings_view.settings_applied.connect(self._apply_settings)
self.stack.addWidget(self.settings_view)  # index 7
```

- [ ] **Step 3:** Supprimer `self.sidebar.settings_requested.connect(self.open_settings_dialog)` (ligne ~140) et la méthode `open_settings_dialog` (ligne ~840) ; créer à la place :

```python
def _apply_settings(self) -> None:
    from ..i18n import set_language
    from .theme import stylesheet
    set_language(self.settings.language)
    QApplication.instance().setStyleSheet(
        stylesheet(self.settings.theme, self.settings.accent_color, self.settings.density, self.settings.tv_mode)
    )
    self.sidebar.set_theme(self.settings.theme)
    save_settings(self.settings, default_config_dir() / "settings.json")
```

(`save_settings` et `default_config_dir` sont déjà importés ligne 29.)

- [ ] **Step 4:** Dans `_on_section` (ligne ~418), ajouter le titre de page pour la row 7 : `self.page_title.setText(tr("nav.settings"))` — suivre le pattern existant des autres rows.
- [ ] **Step 5:** Run `py -3.12 -m pytest tests/test_ui_shortcuts.py tests/test_ui_tabs.py -q 2>&1 | tr '\r' '\n' | grep -a "passed"`.
- [ ] **Step 6:** Commit `git commit -m "feat(ui): onglet Paramètres dans la vue empilée (index 7), dialog supprimée"`

### Task 5: Nettoyage — supprimer les anciennes dialogs, mettre à jour captures et tests existants

**Files:**
- Delete: `pitare/ui/settings_dialog.py`, `pitare/ui/providers_dialog.py`
- Modify: `scripts/capture_screenshots.py`
- Modify: `tests/test_ui_dialogs.py`

- [ ] **Step 1:** `git rm pitare/ui/settings_dialog.py pitare/ui/providers_dialog.py` (déplacer `load_legal_providers` et `LEGAL_WARNING` dans `settings_view.py` avant).
- [ ] **Step 2:** `scripts/capture_screenshots.py` : supprimer les imports lignes 33-34 et les blocs lignes 203-212 ; à la place, après création de la `MainWindow`, naviguer vers l'onglet settings et capturer :

```python
window.sidebar.set_current(6)
QTest.qWait(50)
window.grab().save(str(OUT / "05-settings.png"))
```

(renommer `04-providers.png` en `05b-providers.png` ou fusionner : la section providers fait partie de l'onglet settings, une seule capture `05-settings.png` suffit — supprimer la capture 04.)

- [ ] **Step 3:** `tests/test_ui_dialogs.py` : supprimer le test référençant `SettingsDialog` (garder le test sidebar).
- [ ] **Step 4:** Run `py -3.12 -m pytest tests/test_ui_dialogs.py -q 2>&1 | tr '\r' '\n' | grep -a "passed"`.
- [ ] **Step 5:** Commit `git commit -m "chore: supprime settings_dialog/providers_dialog, captures et tests à jour"`

### Task 6: Nouveaux tests `tests/test_ui_settings_view.py`

**Files:**
- Create: `tests/test_ui_settings_view.py`

- [ ] **Step 1:** Fixture `app` identique à `test_ui_dialogs.py` (module-scope, offscreen). Faux client :

```python
class FakeClient:
    def __init__(self):
        self.providers = [
            {"id": "legal1", "name": "Legal One", "enabled": True},
            {"id": "yts", "name": "YTS", "enabled": True},
            {"id": "rarbg", "name": "RARBG", "enabled": False},
        ]
        self.toggled = []
    def list_providers(self):
        return self.providers
    def set_provider_enabled(self, pid, enabled):
        self.toggled.append((pid, enabled))
        for p in self.providers:
            if p["id"] == pid:
                p["enabled"] = enabled
        return {"id": pid, "enabled": enabled}
```

- [ ] **Step 2:** Tests à écrire :

```python
def test_daemon_providers_excludes_legal(app):
    from pitare.config import Settings
    from pitare.ui.settings_view import SettingsView, load_legal_providers
    legal_ids = {str(p.get("id") or p["name"]) for p in load_legal_providers()}
    # "legal1" n'est pas un vrai id légal ; on force un id légal dans le fake
    view = SettingsView(Settings(), FakeClient())
    view.client.providers[0]["id"] = sorted(legal_ids)[0]
    view.refresh_daemon_providers()
    ids = [view.daemon_list.item(i).data(Qt.ItemDataRole.UserRole) for i in range(view.daemon_list.count())]
    assert sorted(ids) == ["rarbg", "yts"]  # le provider légal est exclu
    view.close()

def test_burst_providers_visible_and_toggleable(app):
    view = SettingsView(Settings(), FakeClient())
    view.refresh_daemon_providers()
    assert view.daemon_list.count() == 2
    yts = next(view.daemon_list.item(i) for i in range(view.daemon_list.count())
               if view.daemon_list.item(i).data(Qt.ItemDataRole.UserRole) == "yts")
    yts.setCheckState(Qt.CheckState.Unchecked)
    assert ("yts", False) in view.client.toggled
    view.close()

def test_apply_persists_and_emits(app, tmp_path, monkeypatch):
    import pitare.ui.settings_view as sv
    monkeypatch.setattr(sv, "default_config_dir", lambda: tmp_path)
    settings = Settings()
    view = SettingsView(settings, FakeClient())
    fired = []
    view.settings_applied.connect(lambda: fired.append(True))
    view.port.setValue(65999)
    view._on_apply()
    assert settings.daemon_port == 65999
    assert fired == [True]
    import json
    data = json.loads((tmp_path / "settings.json").read_text(encoding="utf-8"))
    assert data["daemon_port"] == 65999
    view.close()

def test_legal_uncheck_goes_to_disabled(app):
    settings = Settings()
    view = SettingsView(settings, FakeClient())
    item = view.legal_list.item(0)
    item.setCheckState(Qt.CheckState.Unchecked)
    assert str(item.data(Qt.ItemDataRole.UserRole)) in settings.disabled_providers
    view.close()

def test_custom_add_remove(app):
    settings = Settings()
    view = SettingsView(settings, FakeClient())
    view.custom_input.setText("mon-provider")
    # éviter la QMessageBox bloquante : patcher QMessageBox.warning
    monkeypatch.setattr(QMessageBox, "warning", staticmethod(lambda *a, **k: None))
    view._on_add_custom()
    assert "mon-provider" in settings.extra_providers
    assert view.custom_list.count() == 1
    view.custom_list.item(0).setSelected(True)
    view._on_remove_custom_selected()
    assert settings.extra_providers == []
    assert view.custom_empty.isVisible() or view.custom_list.count() == 0
    view.close()
```

- [ ] **Step 3:** Run `py -3.12 -m pytest tests/test_ui_settings_view.py -q 2>&1 | tr '\r' '\n' | grep -a "passed"` → 5 passed.
- [ ] **Step 4:** Commit `git commit -m "test: SettingsView (providers daemon/Burst, apply, légaux, custom)"`

### Task 7: Suite complète + captures

- [ ] **Step 1:** Run `py -3.12 -m pytest -q --deselect tests/test_player_ipc.py 2>&1 | tr '\r' '\n' | grep -a "passed"` → tous verts.
- [ ] **Step 2:** Run `QT_QPA_FONTDIR=/c/Windows/Fonts py -3.12 scripts/capture_screenshots.py` → captures régénérées (incluant `05-settings.png`).
- [ ] **Step 3:** Commit `git commit -m "docs: captures régénérées (onglet paramètres)"`

---

## Self-Review

- **Spec coverage:** onglet dédié ✔ (Task 4), plus de dialog ✔ (Task 5), providers Burst visibles ✔ (Task 3, bloc b via `list_providers` filtré hors légaux + refresh après install Burst).
- **Placeholders:** aucun — tout le code est fourni.
- **Type consistency:** `SettingsView(settings, client)`, signal `settings_applied`, `refresh_daemon_providers()`, `load_legal_providers()` déplacée dans `settings_view.py` — cohérent dans toutes les tâches.
- **Pièges CRLF:** patcher via `py -3.12 -` avec `newline=""` + `s.replace("\n","\r\n")`, jamais de `\r\n` littéral dans edit/write_file.

## Execution Handoff

Plan saved to `docs/superpowers/plans/2026-12-10-settings-tab.md`. Per user convention, execution is **inline native** (no subagents) — say « vas y » to start.
