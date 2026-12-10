# No Daemon Update (kill/start + purge uniquement) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Supprimer la mise à jour automatique du daemon (le binaire embarqué patché est la seule source ; une maj distante casserait l'API `/api`). Dans l'onglet Paramètres > Daemon, il ne reste que : **Redémarrer le daemon** (kill + start via DaemonManager) et **Purger le daemon extrait** (déjà en place).

**Architecture:** `Settings.auto_update_daemon` et toute la logique `updater.ensure_elementum` sont supprimés (`updater.py` supprimé ; `_github_headers` déplacé dans `burst.py`). `ensure_daemon_binary()` se réduit à : build gelé → `extract_bundled_daemon()` vers `%APPDATA%/pitare/bin` ; mode source → `daemon_path` inchangé (PATH). Le `DaemonManager` est passé à `MainWindow` puis à `SettingsView` ; le bouton « Redémarrer » lance un QThread (stop + ensure_running, bloque jusqu'à 30 s) et émet `daemon_restarted` pour rafraîchir le pill de santé.

**Tech Stack:** Python 3.12, PySide6 (offscreen en test), i18n FR/EN.

## Contexte (vérifié)

- `pitare/updater.py` : 8 fonctions de maj ; seule `_github_headers()` est réutilisée (`burst.py:20,35`). `UpdaterError` importé par burst mais jamais levé là-bas.
- `pitare/app.py:93-110` : `ensure_daemon_binary()` branche non-frozen appelle `ensure_elementum` si `auto_update_daemon`.
- `pitare/config.py:21` : `auto_update_daemon: bool = True` (rétrocompat : `load_settings` ignore les clés inconnues).
- `pitare/ui/settings_view.py:93` checkbox auto_update, ligne 481 dans `_on_apply`; bouton purge déjà en place (`_on_purge_daemon`).
- `pitare/app.py:70-73` : `build_app` crée `manager = DaemonManager(...)` puis `MainWindow(settings, client, player)` — il faudra passer `manager`.
- `pitare/ui/main_window.py` : `__init__(self, settings, client, player)` ligne 73 ; `self._refresh_daemon_label()` ligne 440 ; pill `daemon_label` ligne 128.
- `tests/test_updater.py` : à supprimer. `tests/test_app.py` : à mettre à jour (test frozen ne doit plus toucher à l'updater).

---

### Task 1: Supprimer l'updater + `auto_update_daemon`

**Files:**
- Delete: `pitare/updater.py`, `tests/test_updater.py`
- Modify: `pitare/burst.py`, `pitare/config.py`, `pitare/app.py`

- [ ] **Step 1:** `burst.py` : remplacer `from .updater import UpdaterError, _github_headers` par une définition locale :

```python
def _github_headers() -> dict:
    import os
    token = os.environ.get("GITHUB_TOKEN", "")
    return {"Accept": "application/vnd.github+json", **({"Authorization": f"Bearer {token}"} if token else {})}
```

(vérifier d'abord le contenu exact de `_github_headers` dans updater.py lignes 62-68 et le recopier tel quel.)

- [ ] **Step 2:** `config.py` : supprimer la ligne `auto_update_daemon: bool = True`.
- [ ] **Step 3:** `app.py` — `ensure_daemon_binary()` devient :

```python
def ensure_daemon_binary(settings: Settings) -> None:
    """En build gelé, extrait le daemon embarqué vers un chemin stable.

    Pas de mise à jour distante : les binaires officiels n'ont pas l'API /api
    patchée. En mode source, on laisse daemon_path tel quel (PATH).
    """
    bundled = _bundled_daemon()
    if bundled and getattr(sys, "frozen", False):
        try:
            settings.daemon_path = extract_bundled_daemon(bundled, default_config_dir() / "bin")
        except OSError as exc:
            log.warning("extraction du daemon echouee, repli sur %r: %s", bundled, exc)
            settings.daemon_path = bundled
```

- [ ] **Step 4:** `git rm pitare/updater.py tests/test_updater.py` ; run `py -3.12 -c "import pitare.app, pitare.burst"` ; commit `git commit -m "refactor: supprime la mise à jour auto du daemon (updater) — binaire embarqué patché uniquement"`

### Task 2: Bouton « Redémarrer le daemon » dans Paramètres > Daemon

**Files:**
- Modify: `pitare/ui/settings_view.py`, `pitare/ui/main_window.py`, `pitare/app.py`, `pitare/i18n.py`

- [ ] **Step 1:** i18n FR/EN :

```python
"settings.daemon_restart": "Redémarrer le daemon",
"settings.daemon_restarting": "Redémarrage du daemon…",
"settings.daemon_restart_ok": "Daemon redémarré (v{version}).",
"settings.daemon_restart_fail": "Échec du redémarrage — voir le journal du daemon.",
# EN: "Restart daemon", "Restarting daemon…", "Daemon restarted (v{version}).", "Restart failed — see the daemon log."
```

- [ ] **Step 2:** `main_window.py` : `def __init__(self, settings, client, player, manager=None)` ; stocker `self.manager = manager` ; passer à SettingsView : `SettingsView(settings, client, manager=manager)` ; connecter `self.settings_view.daemon_restarted.connect(lambda _ok: self._refresh_daemon_label())`. `app.py` `build_app` : `MainWindow(settings, client, player, manager=manager)`.
- [ ] **Step 3:** `settings_view.py` : signature `__init__(self, settings, client, manager=None, parent=None)` ; signal `daemon_restarted = Signal(bool)` ; remplacer le checkbox auto_update par :

```python
restart_row = QHBoxLayout()
self.restart_btn = QPushButton(tr("settings.daemon_restart"))
self.restart_btn.setObjectName("secondary")
self.restart_btn.clicked.connect(self._on_restart_daemon)
self.restart_status = QLabel("")
self.restart_status.setObjectName("subtitle")
restart_row.addWidget(self.restart_btn)
restart_row.addWidget(self.restart_status, 1)
form.addRow(restart_row)
```

et :

```python
def _on_restart_daemon(self) -> None:
    if self.manager is None:
        return
    from PySide6.QtCore import QThread, Signal as _Signal

    class _RestartWorker(QThread):
        done = _Signal(bool)
        def run(self_inner):
            self.manager.stop()
            self_inner.done.emit(self.manager.ensure_running())

    self.restart_btn.setEnabled(False)
    self.restart_status.setText(tr("settings.daemon_restarting"))
    self._restart_worker = _RestartWorker(self)  # garder la ref
    self._restart_worker.done.connect(self._on_restart_done)
    self._restart_worker.start()

def _on_restart_done(self, ok: bool) -> None:
    self.restart_btn.setEnabled(True)
    if ok:
        h = self.client.health()
        self.restart_status.setText(tr("settings.daemon_restart_ok").format(version=h.get("version") or "?"))
    else:
        self.restart_status.setText(tr("settings.daemon_restart_fail"))
    self.daemon_restarted.emit(ok)
```

Supprimer `self.auto_update` (création + `_on_apply` ligne 481).
- [ ] **Step 4:** Tests + `py -3.12 -m pytest tests/test_i18n.py tests/test_app.py tests/test_ui_settings_view.py -q ...` ; commit `git commit -m "feat(ui): bouton redémarrer le daemon dans Paramètres (kill/start via DaemonManager)"`

### Task 3: Tests + suite + captures

- [ ] **Step 1:** `tests/test_ui_settings_view.py` : ajouter

```python
def test_restart_button_uses_manager(app, monkeypatch):
    from pitare.config import Settings
    from pitare.ui.settings_view import SettingsView
    class FakeManager:
        def __init__(self): self.stopped=False; self.started=False
        def stop(self): self.stopped=True
        def ensure_running(self): self.started=True; return True
    class FakeClient:
        def health(self): return {"online": True, "version": "0.2.0-patché"}
        def list_providers(self): return []
        def set_provider_enabled(self, p, e): return {}
    m = FakeManager()
    view = SettingsView(Settings(), FakeClient(), manager=m)
    view._on_restart_daemon()
    view._restart_worker.wait(5000)
    assert m.stopped and m.started
    assert "0.2.0" in view.restart_status.text()
    view.close()
```

- [ ] **Step 2:** `tests/test_app.py` : mettre à jour `test_ensure_daemon_binary_frozen_uses_stable_path` (inchangé, ne doit plus toucher à l'updater) + ajouter test non-frozen :

```python
def test_ensure_daemon_binary_source_keeps_path(monkeypatch):
    import pitare.app as app_mod
    from pitare.config import Settings
    monkeypatch.setattr(app_mod.sys, "frozen", False, raising=False)
    monkeypatch.setattr(app_mod, "_bundled_daemon", lambda: None)
    s = Settings()
    app_mod.ensure_daemon_binary(s)
    assert s.daemon_path == "elementum"  # PATH, pas de téléchargement
```

- [ ] **Step 3:** Suite complète `QT_QPA_FONTDIR=/c/Windows/Fonts py -3.12 -m pytest -q --deselect tests/test_player_ipc.py 2>&1 | tr '\r' '\n' | tail -2` → verts.
- [ ] **Step 4:** Captures `QT_QPA_FONTDIR=/c/Windows/Fonts py -3.12 scripts/capture_screenshots.py` ; commit ; push.

---

## Self-Review

- Couverture : plus de maj ✔, kill/start ✔, purge conservé ✔, rétrocompat settings.json ✔ (clé inconnue ignorée), updater supprimé proprement (burst autonome) ✔, tests ✔.

## Execution Handoff

Plan saved to `docs/superpowers/plans/2026-12-10-no-daemon-update.md`. Execution **inline native** — say « vas y ».
