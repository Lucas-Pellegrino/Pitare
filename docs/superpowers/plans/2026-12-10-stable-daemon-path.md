# Stable Daemon Path (pare-feu Windows) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Lancer le daemon Elementum depuis un chemin stable (`%APPDATA%/pitare/bin/elementum.exe`) au lieu du dossier temporaire `_MEIxxxxx` de PyInstaller, pour que le pare-feu Windows ne demande l'autorisation qu'une seule fois.

**Architecture:** En build gelé, `ensure_daemon_binary()` copie désormais le binaire embarqué vers `default_config_dir()/"bin"/elementum.exe` (copie seulement si absent ou hash différent, pour que les mises à jour du build écrasent proprement) et pose `settings.daemon_path` sur cette copie. Le lancement reste inchangé (`DaemonManager` utilise `daemon_path`). En mode source (non gelé), rien ne change.

**Tech Stack:** Python 3.12, hashlib pour comparer les binaires.

## Contexte (vérifié)

- `pitare/app.py:33-38` : branche frozen pose `settings.daemon_path = bundled` où `bundled = _bundled_daemon()` → `bundled_resource("elementum.exe")` = `sys._MEIPASS/elementum.exe` (chemin temporaire unique par lancement, `resources.py:16-18`).
- `pitare/resources.py` : `bundled_resource(name)`.
- `pitare/daemon/manager.py` : lance `shutil.which(self.daemon_path) or self.daemon_path` — inchangé.
- Pattern de destination stable déjà utilisé : `default_config_dir()/"bin"` pour l'updater (`app.py:46`) et le mpv portable (`app.py:88`, `ensure_portable_mpv`).
- `tests/test_app.py` n'existe pas — à créer. Aucun test existant ne couvre `ensure_daemon_binary`.

## File structure

- Modify: `pitare/app.py` — nouvelle fonction `extract_bundled_daemon()` + appel dans la branche frozen.
- Create: `tests/test_app.py`.

---

### Task 1: `extract_bundled_daemon()` dans `app.py`

**Files:**
- Modify: `pitare/app.py`

- [ ] **Step 1:** Ajouter :

```python
def extract_bundled_daemon(bundled: str, install_dir: Path) -> str:
    """Copie le daemon embarqué vers un chemin STABLE (hors _MEIPASS).

    PyInstaller onefile extrait dans Temp/_MEIxxxxx (unique par lancement) :
    le pare-feu Windows cree une règle par chemin de binaire et redemande
    l'autorisation à chaque démarrage. Depuis %APPDATA%/pitare/bin, une seule
    autorisation suffit. Recopie si le binaire embarqué a changé (hash).
    """
    import hashlib

    def _sha256(path: Path) -> str:
        h = hashlib.sha256()
        with path.open("rb") as fh:  # hash par chunks : l'exe fait plusieurs dizaines de Mo
            for chunk in iter(lambda: fh.read(1 << 20), b""):
                h.update(chunk)
        return h.hexdigest()

    src = Path(bundled)
    dest_dir = Path(install_dir)
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest = dest_dir / src.name
    src_hash = _sha256(src)
    if dest.exists():
        try:
            if _sha256(dest) == src_hash:
                return str(dest)  # identique : on garde la copie (chemin stable)
        except OSError:
            pass
    tmp = dest.with_suffix(dest.suffix + ".tmp")
    shutil.copyfile(src, tmp)
    tmp.replace(dest)  # remplacement atomique : pas de fenetre avec un exe tronqué
    return str(dest)


def purge_extracted_daemon(install_dir: Path) -> bool:
    """Supprime le daemon extrait du chemin stable (et son .tmp orphelin).

    Au prochain lancement, extract_bundled_daemon() le réinstalle depuis le
    paquet. Utile aussi pour nettoyer avant de désinstaller Pitare.
    Retourne True si un fichier a été supprimé. False si le daemon en cours
    d'exécution lock le binaire (Windows) : rien n'est supprimé.
    """
    dest_dir = Path(install_dir)
    removed = False
    for f in dest_dir.glob("elementum.exe*") if dest_dir.is_dir() else []:
        try:
            f.unlink()
            removed = True
        except OSError:
            pass  # exe locké (daemon en cours) ou droits insuffisants
    return removed
```

- [ ] **Step 2:** Dans `ensure_daemon_binary()`, remplacer la branche frozen (avec repli sur l'ancien comportement si la copie échoue — %APPDATA% non écrivable, exe locké par un daemon encore en cours, antivirus) :

```python
    if bundled and getattr(sys, "frozen", False):
        # Build packagé : le binaire embarque est construit depuis master
        # (seule source avec l'API /api). On l'extrait vers un chemin stable
        # (sinon le pare-feu Windows redemande une autorisation à chaque
        # lancement, le _MEIPASS de PyInstaller changeant à chaque fois).
        try:
            settings.daemon_path = extract_bundled_daemon(bundled, default_config_dir() / "bin")
        except OSError as exc:
            log.warning("extraction du daemon vers un chemin stable echouee, repli sur %r: %s", bundled, exc)
            settings.daemon_path = bundled
        return
```

- [ ] **Step 3:** Commit `git commit -m "fix: daemon lancé depuis un chemin stable (%APPDATA%/pitare/bin) pour éviter le popup pare-feu à chaque lancement"`

### Task 2: Bouton « Purger le daemon extrait » dans l'onglet Paramètres (section Daemon)

**Files:**
- Modify: `pitare/ui/settings_view.py`
- Modify: `pitare/i18n.py`

- [ ] **Step 1:** Clés i18n FR/EN :

```python
# FR
"settings.daemon_purge": "Purger le daemon extrait (réinstallé au prochain lancement)",
"settings.daemon_purge_confirm": "Supprimer %APPDATA%/pitare/bin/elementum.exe ? Il sera réinstallé depuis le paquet au prochain lancement.",
"settings.daemon_purge_ok": "Daemon purgé — réinstallé au prochain lancement.",
"settings.daemon_purge_locked": "Suppression impossible (daemon en cours d'exécution). Arrêtez Pitare puis réessayez.",
"settings.daemon_purge_none": "Aucun daemon extrait à purger.",
# EN
"settings.daemon_purge": "Purge extracted daemon (reinstalled on next start)",
"settings.daemon_purge_confirm": "Delete %APPDATA%/pitare/bin/elementum.exe? It will be reinstalled from the package on next start.",
"settings.daemon_purge_ok": "Daemon purged — reinstalled on next start.",
"settings.daemon_purge_locked": "Cannot delete (daemon still running). Close Pitare and try again.",
"settings.daemon_purge_none": "No extracted daemon to purge.",
```

- [ ] **Step 2:** Dans `SettingsView.__init__`, section Daemon (après `self.auto_update`) :

```python
purge_row = QHBoxLayout()
self.purge_btn = QPushButton(tr("settings.daemon_purge"))
self.purge_btn.setObjectName("secondary")
self.purge_btn.clicked.connect(self._on_purge_daemon)
self.purge_status = QLabel("")
self.purge_status.setObjectName("subtitle")
purge_row.addWidget(self.purge_btn)
purge_row.addWidget(self.purge_status, 1)
form.addRow(purge_row)
```

et la méthode :

```python
def _on_purge_daemon(self) -> None:
    from ..app import purge_extracted_daemon
    from ..config import default_config_dir
    from PySide6.QtWidgets import QMessageBox
    if QMessageBox.question(self, tr("sidebar.settings"), tr("settings.daemon_purge_confirm"),
                            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No) != QMessageBox.StandardButton.Yes:
        return
    removed = purge_extracted_daemon(default_config_dir() / "bin")
    if removed:
        self.purge_status.setText(tr("settings.daemon_purge_ok"))
    else:
        # soit rien à supprimer, soit exe locké : on tente un diagnostic simple
        import os
        target = default_config_dir() / "bin" / "elementum.exe"
        self.purge_status.setText(
            tr("settings.daemon_purge_locked") if target.exists() else tr("settings.daemon_purge_none")
        )
```

- [ ] **Step 3:** `py -3.12 -m pytest tests/test_i18n.py -q 2>&1 | tr '\r' '\n' | grep -a "passed"` puis commit `git commit -m "feat(ui): bouton purger le daemon extrait dans l'onglet Paramètres"`

### Task 3: Tests

**Files:**
- Create: `tests/test_app.py` (fichier CRLF, fixture offscreen comme les autres tests UI)

- [ ] **Step 1:** Tests :

```python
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
    fake_bundled = tmp_path / "_MEI12345" / "elementum.exe"
    fake_bundled.parent.mkdir()
    fake_bundled.write_bytes(b"DAEMON")
    monkeypatch.setattr(app_mod.sys, "frozen", True, raising=False)
    monkeypatch.setattr(app_mod, "_bundled_daemon", lambda: str(fake_bundled))
    monkeypatch.setattr(app_mod, "default_config_dir", lambda: tmp_path / "cfg")
    from pitare.config import Settings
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

def test_purge_ui_button(app, tmp_path, monkeypatch):
    """Le bouton Purger de l'onglet Paramètres supprime le daemon extrait."""
    import pitare.app as app_mod
    from PySide6.QtWidgets import QMessageBox
    from pitare.config import Settings, default_config_dir
    from pitare.ui.settings_view import SettingsView
    import pitare.ui.settings_view as sv

    bin_dir = tmp_path / "cfg" / "bin"
    bin_dir.mkdir(parents=True)
    (bin_dir / "elementum.exe").write_bytes(b"DAEMON")
    monkeypatch.setattr(sv, "default_config_dir", lambda: tmp_path / "cfg")
    monkeypatch.setattr(QMessageBox, "question", staticmethod(lambda *a, **k: QMessageBox.StandardButton.Yes))
    view = SettingsView(Settings(), client=None)
    view._on_purge_daemon()
    assert not (bin_dir / "elementum.exe").exists()
    assert "purg" in view.purge_status.text().lower() or view.purge_status.text()
    view.close()
```

- [ ] **Step 2:** `QT_QPA_PLATFORM=offscreen QT_QPA_FONTDIR=/c/Windows/Fonts py -3.12 -m pytest tests/test_app.py -q 2>&1 | tr '\r' '\n' | grep -a "passed\|failed\|FAILED"`.
- [ ] **Step 2b:** `QT_QPA_PLATFORM=offscreen QT_QPA_FONTDIR=/c/Windows/Fonts py -3.12 -m pytest tests/test_app.py -q 2>&1 | tr '\r' '\n' | grep -a "passed\|failed\|FAILED"` → 6 passed.
- [ ] **Step 3:** Suite complète : `QT_QPA_FONTDIR=/c/Windows/Fonts py -3.12 -m pytest -q --deselect tests/test_player_ipc.py 2>&1 | tr '\r' '\n' | tail -2`.
- [ ] **Step 4:** Commit `git commit -m "test: extraction du daemon vers un chemin stable"`

---

## Self-Review

- **Couverture:** popup pare-feu évitée ✔ (chemin stable), mise à jour du binaire gérée ✔ (hash), mode source inchangé ✔, tests ✔.
- **Risque:** si `%APPDATA%` est en lecture seule ou si `elementum.exe` est locké (daemon encore en cours depuis le chemin stable lors d'une mise à jour, antivirus), la copie lève `OSError` → repli sur `bundled` (ancien comportement) via le `try/except OSError` intégré au code de Task 1 Step 2.

## Execution Handoff

Plan saved to `docs/superpowers/plans/2026-12-10-stable-daemon-path.md`. Execution **inline native** — say « vas y ».
