# Indicateur de santé du daemon — Plan d'implémentation

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking. Exécution en natif (pas de sous-agents).

**Goal:** remplacer le simple pill binaire "daemon en ligne/hors ligne" par un indicateur de santé riche : version du daemon, providers actifs/total, torrents actifs, affiché au clic dans un menu.

**Architecture:** `ElementumClient.health()` agrège `/api/system/info` (champ `version`, vérifié en live : `{"version":"0.0.1",...}`), `/api/providers` (champ `enabled`) et `/api/torrents` en un dict ; `MainWindow` affiche un résumé dans la top bar et un QMenu détaillé au clic, rafraîchi par le timer existant.

**Tech Stack:** PySide6, Python 3.12, `ElementumClient` (127.0.0.1 uniquement).

**Contraintes projet (AGENTS.md) :** tests `test_ui_*` offscreen ; suite verte avant push (`py -3.12 -m pytest -q --deselect tests/test_player_ipc.py`) ; captures `docs/screenshots/` après modif UI ; CRLF via outil edit ; i18n FR+EN.

---

### Task 1: `ElementumClient.health()`

**Files:**
- Modify: `pitare/daemon/client.py`
- Test: `tests/test_daemon_client.py`

- [ ] **Step 1: Test** — dans `tests/test_daemon_client.py` :

```python
def test_health_aggregates_system_providers_torrents():
    def handler(method, url, params=None, payload=None):
        if url.endswith("/api/system/info"):
            return make_response({"version": "0.0.1", "auth_required": False})
        if url.endswith("/api/providers"):
            return make_response([{"id": "a", "enabled": True}, {"id": "b", "enabled": False}, {"id": "c", "enabled": True}])
        if url.endswith("/api/torrents"):
            return make_response({"torrents": [{"hash": "x"}, {"hash": "y"}]})
        raise AssertionError(url)

    h = client_with(handler).health()
    assert h == {"online": True, "version": "0.0.1", "providers_enabled": 2,
                 "providers_total": 3, "torrents_active": 2}


def test_health_offline_when_daemon_down():
    def handler(method, url, params=None, payload=None):
        raise requests.ConnectionError("down")

    h = client_with(handler).health()
    assert h["online"] is False
```

- [ ] **Step 2: Run** — `py -3.12 -m pytest tests/test_daemon_client.py -q -k health` → FAIL.

- [ ] **Step 3: Implémentation** — `client.py`, après `system_info()` :

```python
    def health(self) -> dict:
        """Snapshot de sante du daemon : version, providers actifs, torrents actifs.

        Champs verifies en live sur /api/system/info (version), /api/providers
        (enabled), /api/torrents (liste). online=False si le daemon ne repond pas.
        """
        try:
            info = self.system_info()
            providers = self.list_providers()
            torrents = self.torrents()
        except DaemonError:
            return {"online": False, "version": "", "providers_enabled": 0,
                    "providers_total": 0, "torrents_active": 0}
        items = torrents.get("torrents", []) if isinstance(torrents, dict) else torrents
        return {
            "online": True,
            "version": str(info.get("version") or ""),
            "providers_enabled": sum(1 for p in providers if p.get("enabled")),
            "providers_total": len(providers),
            "torrents_active": len(items) if isinstance(items, list) else 0,
        }
```

  (`self.torrents()` existe déjà, ligne ~500, retourne `{"torrents": [...]}`.)

- [ ] **Step 4: Run** — `py -3.12 -m pytest tests/test_daemon_client.py -q` → PASS.

- [ ] **Step 5: Commit + push** — `feat(client): health() — snapshot version/providers/torrents du daemon`.

---

### Task 2: Indicateur cliquable dans la top bar

**Files:**
- Modify: `pitare/ui/main_window.py`
- Test: `tests/test_ui_shortcuts.py` (fixture `window` avec FakeClient)

- [ ] **Step 1: Test** — dans `tests/test_ui_shortcuts.py`, FakeClient gagne :

```python
    def health(self):
        return {"online": True, "version": "0.0.1", "providers_enabled": 84,
                "providers_total": 85, "torrents_active": 2}
```

  et le test :

```python
def test_daemon_health_button_shows_summary(app, window):
    window._refresh_daemon_label()
    assert "0.0.1" in window.daemon_label.text()
    assert "84/85" in window.daemon_label.text()
    texts = window._daemon_health_menu_texts()
    assert any("2" in t for t in texts)  # torrents actifs
```

- [ ] **Step 2: Run** → FAIL.

- [ ] **Step 3: Implémentation** — `main_window.py` :
  - Remplacer le `QLabel` `daemon_label` par un `QPushButton` (même objectName `daemonPill`, style plat) ; `clicked.connect(self._show_daemon_health)`.
  - `_refresh_daemon_label` utilise `self.client.health()` :

```python
    def _refresh_daemon_label(self) -> None:
        h = self.client.health()
        self._health = h
        if h.get("online"):
            self.daemon_label.setText(
                tr("daemon.health.online").format(version=h.get("version") or "?",
                                                  providers=f'{h["providers_enabled"]}/{h["providers_total"]}'))
            self.daemon_label.setStyleSheet("QPushButton#daemonPill { background: #30a46c; }")
        else:
            self.daemon_label.setText(tr("daemon.offline"))
            self.daemon_label.setStyleSheet("QPushButton#daemonPill { background: #e5484d; }")
        self.daemon_label.setToolTip(self.client.base_url)
```

  - `_daemon_health_menu_texts()` (testable sans ouvrir le menu) + `_show_daemon_health()` :

```python
    def _daemon_health_menu_texts(self) -> list[str]:
        h = getattr(self, "_health", {}) or {}
        if not h.get("online"):
            return [tr("daemon.offline")]
        return [
            tr("daemon.health.version").format(version=h.get("version") or "?"),
            tr("daemon.health.providers").format(enabled=h["providers_enabled"], total=h["providers_total"]),
            tr("daemon.health.torrents").format(n=h["torrents_active"]),
            self.client.base_url,
        ]

    def _show_daemon_health(self) -> None:
        menu = QMenu(self)
        for text in self._daemon_health_menu_texts():
            menu.addAction(text).setEnabled(False)
        menu.addSeparator()
        refresh = menu.addAction(tr("daemon.health.refresh"))
        refresh.triggered.connect(self._refresh_daemon_label)
        menu.exec(self.daemon_label.mapToGlobal(self.daemon_label.rect().bottomLeft()))
```

  - i18n FR/EN : `daemon.health.online` = "● daemon v{version} · {providers} providers" / "● daemon v{version} · {providers} providers", `daemon.health.version` = "Version : {version}", `daemon.health.providers` = "Providers actifs : {enabled}/{total}", `daemon.health.torrents` = "Torrents actifs : {n}", `daemon.health.refresh` = "Rafraîchir" / "Refresh".
  - Timer : passer `_daemon_timer` de 5000 ms à 10000 ms.

- [ ] **Step 4: Run** — `py -3.12 -m pytest tests/test_ui_shortcuts.py -q` → PASS.

- [ ] **Step 5: Commit + push.**

---

### Task 3: Vérification globale

- [ ] Suite complète `py -3.12 -m pytest -q --deselect tests/test_player_ipc.py` → verte.
- [ ] `py -3.12 scripts/capture_screenshots.py` → captures régénérées, commit.
- [ ] Rebuild exe PyInstaller + zip.
