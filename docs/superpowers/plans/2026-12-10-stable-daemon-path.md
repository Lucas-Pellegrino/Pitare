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

### Task 2: Tests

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
```

- [ ] **Step 2:** `QT_QPA_PLATFORM=offscreen QT_QPA_FONTDIR=/c/Windows/Fonts py -3.12 -m pytest tests/test_app.py -q 2>&1 | tr '\r' '\n' | grep -a "passed\|failed\|FAILED"`.
- [ ] **Step 3:** Suite complète : `QT_QPA_FONTDIR=/c/Windows/Fonts py -3.12 -m pytest -q --deselect tests/test_player_ipc.py 2>&1 | tr '\r' '\n' | tail -2`.
- [ ] **Step 4:** Commit `git commit -m "test: extraction du daemon vers un chemin stable"`

---

## Self-Review

- **Couverture:** popup pare-feu évitée ✔ (chemin stable), mise à jour du binaire gérée ✔ (hash), mode source inchangé ✔, tests ✔.
- **Risque:** si `%APPDATA%` est en lecture seule ou si `elementum.exe` est locké (daemon encore en cours depuis le chemin stable lors d'une mise à jour, antivirus), la copie lève `OSError` → repli sur `bundled` (ancien comportement) via le `try/except OSError` intégré au code de Task 1 Step 2.

## Execution Handoff

Plan saved to `docs/superpowers/plans/2026-12-10-stable-daemon-path.md`. Execution **inline native** — say « vas y ».
