# Custom Provider Definitions (format Burst JSON) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Remplacer le bloc « providers tiers ajoutés manuellement » (nom/URL, jamais consommé par le daemon) de l'onglet Paramètres par un vrai mécanisme : déposer des fichiers de définitions au format standard Burst JSON dans `%APPDATA%/pitare/daemon/providers/`, lister/supprimer ces fichiers depuis l'UI.

**Architecture:** Nouveau module `pitare/providers_custom.py` avec des fonctions pures testables (validation JSON, listing, copie, suppression) ciblant `default_config_dir()/"daemon"/"providers"` — le `ProvidersDir()` du daemon (`vendor/elementum/providers/builtin.go:49-55`, work_dir = `default_config_dir()/"daemon"` d'après `app.py:71`). `SettingsView` remplace son bloc custom par une liste des fichiers `.json` perso + boutons « Ajouter un fichier .json… » / « Supprimer » / « Ouvrir le dossier » / lien vers `providers.default.json` (référence embarquée). Le champ `Settings.extra_providers` est supprimé (rétrocompat assurée : `load_settings` filtre les clés inconnues). Le daemon applique les définitions au prochain démarrage (`burst.Load()` est appelé au lancement).

**Tech Stack:** Python 3.12, PySide6 (tests offscreen), i18n FR/EN maison.

## Contexte (déjà vérifié, ne pas re-lire)

- Format standard confirmé dans `vendor/elementum/providers/burst/definitions.go:120-152` : tout `*.json` du dossier providers est mergé par clé (id) ; `providers.json` remplace l'ensemble ; `providers.default.json` = référence ; `settings.json` et `cookies.json` sont réservés.
- `extra_providers` n'est lu nulle part (seule définition : `config.py:37`) — le bloc actuel est cosmétique.
- `pitare/ui/settings_view.py` : bloc (c) « custom » à remplacer (méthodes `_on_add_custom`, `_on_remove_custom_selected`, widgets `custom_list`, `custom_input`, `custom_empty`).
- `tests/test_ui_settings_view.py:150-162` : `test_custom_add_remove` à remplacer.
- Fichiers CRLF : ne jamais écrire de `\r\n` littéral ; si besoin, patcher via `py -3.12 -` avec `newline=""`.

## File structure

- Create: `pitare/providers_custom.py` — logique pure (pas de Qt).
- Modify: `pitare/ui/settings_view.py` — nouveau bloc UI « définitions personnalisées ».
- Modify: `pitare/config.py` — retirer `extra_providers`.
- Modify: `pitare/i18n.py` — nouvelles clés FR/EN.
- Create: `tests/test_providers_custom.py` — tests unitaires de la logique pure.
- Modify: `tests/test_ui_settings_view.py` — remplacer le test custom.

---

### Task 1: Module `pitare/providers_custom.py` + tests (TDD)

**Files:**
- Create: `pitare/providers_custom.py`
- Create: `tests/test_providers_custom.py`

- [ ] **Step 1:** Écrire les tests qui échouent (`tests/test_providers_custom.py`, fixture tmp_path) :

```python
import json
import pytest
from pitare.providers_custom import (
    RESERVED_FILES, custom_providers_dir, install_definition_file,
    list_custom_files, remove_custom_file, validate_definition_file,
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
```

- [ ] **Step 2:** Run `py -3.12 -m pytest tests/test_providers_custom.py -q 2>&1 | tr '\r' '\n' | grep -a "error\|passed"` → tout échoue (module inexistant).
- [ ] **Step 3:** Implémenter `pitare/providers_custom.py` :

```python
"""Définitions de providers personnalisées au format standard Burst JSON.

Le daemon Elementum lit tous les *.json du dossier <work_dir>/providers
(merge par clé, voir vendor/elementum/providers/burst/definitions.go) :
un fichier perso y ajoute/écrase des définitions de providers, appliqué au
prochain démarrage du daemon.
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path

from .config import default_config_dir

# fichiers gérés par le daemon lui-même : jamais proposés comme "perso"
RESERVED_FILES = {"settings.json", "cookies.json", "providers.default.json"}
REFERENCE_FILE = "providers.default.json"  # ensemble embarqué, copiable comme modèle
REPLACEMENT_FILE = "providers.json"  # remplace tout l'ensemble embarqué


def custom_providers_dir() -> Path:
    """Dossier ProvidersDir() du daemon lancé par Pitare (work_dir = config/daemon)."""
    return default_config_dir() / "daemon" / "providers"


def validate_definition_file(path: Path) -> tuple[list[str], str | None]:
    """Valide un fichier de définitions Burst. Retourne (ids, erreur)."""
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        return [], f"JSON invalide : {exc}"
    if not isinstance(data, dict) or not data:
        return [], "le fichier doit être un objet JSON {\"id_provider\": {...}} non vide"
    ids = []
    for pid, definition in data.items():
        if not isinstance(definition, dict):
            return [], f"définition de « {pid} » invalide (objet attendu)"
        if not str(definition.get("base_url") or "").strip():
            return [], f"définition de « {pid} » sans base_url"
        ids.append(str(pid))
    return ids, None


def install_definition_file(src: Path, dest_dir: Path) -> Path:
    """Copie un fichier de définitions dans le dossier providers du daemon.
    Nom unique si le fichier existe déjà. Lève ValueError si nom réservé/invalide."""
    src = Path(src)
    if src.name in RESERVED_FILES:
        raise ValueError(f"« {src.name} » est un nom réservé au daemon")
    ids, err = validate_definition_file(src)
    if err is not None:
        raise ValueError(err)
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest = dest_dir / src.name
    if dest.exists():
        stem, i = src.stem, 2
        while (dest_dir / f"{stem}-{i}.json").exists():
            i += 1
        dest = dest_dir / f"{stem}-{i}.json"
    shutil.copyfile(src, dest)
    return dest


def list_custom_files(dest_dir: Path | None = None) -> list[Path]:
    """Fichiers .json perso du dossier providers (réservés exclus), triés par nom."""
    dest_dir = Path(dest_dir) if dest_dir else custom_providers_dir()
    if not dest_dir.is_dir():
        return []
    return sorted(
        (p for p in dest_dir.glob("*.json") if p.name not in RESERVED_FILES),
        key=lambda p: p.name,
    )


def remove_custom_file(dest_dir: Path, name: str) -> bool:
    """Supprime un fichier perso. Refuse toute sortie du dossier (path traversal)."""
    dest_dir = Path(dest_dir)
    if Path(name).name != name or name in RESERVED_FILES:
        return False
    target = dest_dir / name
    if not target.is_file():
        return False
    target.unlink()
    return True
```

- [ ] **Step 4:** Run `py -3.12 -m pytest tests/test_providers_custom.py -q 2>&1 | tr '\r' '\n' | grep -a "passed\|failed"` → 11 passed.
- [ ] **Step 5:** Commit `git commit -m "feat: providers_custom — validation/installation de définitions Burst JSON dans daemon/providers"`

### Task 2: Clés i18n FR/EN

**Files:**
- Modify: `pitare/i18n.py`

- [ ] **Step 1:** Remplacer les clés `settings.providers.custom*` / `input_ph` / `add` / `remove_selected` par :

```python
# FR
"settings.providers.custom": "Définitions personnalisées (format Burst JSON) :",
"settings.providers.custom_empty": "Aucun fichier de définitions perso. Le daemon applique automatiquement tout fichier .json déposé dans son dossier providers au prochain démarrage.",
"settings.providers.custom_add": "Ajouter un fichier .json…",
"settings.providers.custom_remove": "Supprimer",
"settings.providers.custom_open_dir": "Ouvrir le dossier",
"settings.providers.custom_reference": "Voir le format (providers.default.json)",
"settings.providers.custom_note": "Appliqué au prochain démarrage du daemon.",
"settings.providers.custom_installed": "{name} installé ({ids}) — appliqué au prochain démarrage du daemon.",
"settings.providers.custom_install_fail": "Fichier refusé : {error}",
"settings.providers.custom_replace_tag": "remplace tout",
# EN equivalents:
"settings.providers.custom": "Custom definitions (Burst JSON format):",
"settings.providers.custom_empty": "No custom definition file. The daemon automatically applies any .json file dropped in its providers folder on next start.",
"settings.providers.custom_add": "Add a .json file…",
"settings.providers.custom_remove": "Remove",
"settings.providers.custom_open_dir": "Open folder",
"settings.providers.custom_reference": "See format (providers.default.json)",
"settings.providers.custom_note": "Applied on next daemon start.",
"settings.providers.custom_installed": "{name} installed ({ids}) — applied on next daemon start.",
"settings.providers.custom_install_fail": "File rejected: {error}",
"settings.providers.custom_replace_tag": "replaces all",
```

- [ ] **Step 2:** Run `py -3.12 -m pytest tests/test_i18n.py -q 2>&1 | tr '\r' '\n' | grep -a "passed"`.
- [ ] **Step 3:** Commit `git commit -m "i18n: bloc définitions personnalisées (format Burst JSON)"`

### Task 3: Nouveau bloc UI dans `SettingsView`

**Files:**
- Modify: `pitare/ui/settings_view.py`

- [ ] **Step 1:** Remplacer le bloc (c) custom par :

```python
# (c) définitions personnalisées (format Burst JSON) déposées dans daemon/providers
form.addRow(QLabel(tr("settings.providers.custom")))
self.custom_list = QListWidget()
self.custom_list.setMinimumHeight(80)
form.addRow(self.custom_list)
self.custom_empty = QLabel(tr("settings.providers.custom_empty"))
self.custom_empty.setObjectName("customEmpty")
self.custom_empty.setWordWrap(True)
form.addRow(self.custom_empty)
crow = QHBoxLayout()
add_btn = QPushButton(tr("settings.providers.custom_add"))
add_btn.clicked.connect(self._on_add_custom_file)
rm_btn = QPushButton(tr("settings.providers.custom_remove"))
rm_btn.setObjectName("secondary")
rm_btn.clicked.connect(self._on_remove_custom_file)
op_btn = QPushButton(tr("settings.providers.custom_open_dir"))
op_btn.setObjectName("secondary")
op_btn.clicked.connect(self._on_open_custom_dir)
ref_btn = QPushButton(tr("settings.providers.custom_reference"))
ref_btn.setObjectName("secondary")
ref_btn.clicked.connect(self._on_open_reference)
crow.addWidget(add_btn)
crow.addWidget(rm_btn)
crow.addWidget(op_btn)
crow.addWidget(ref_btn)
crow.addStretch(1)
form.addRow(crow)
self.custom_note = QLabel(tr("settings.providers.custom_note"))
self.custom_note.setObjectName("subtitle")
form.addRow(self.custom_note)
self.refresh_custom_files()
```

- [ ] **Step 2:** Remplacer `_on_add_custom` / `_on_remove_custom_selected` par :

```python
def refresh_custom_files(self) -> None:
    from ..providers_custom import REPLACEMENT_FILE, list_custom_files
    self.custom_list.clear()
    files = list_custom_files()
    for f in files:
        label = f.name + (f" ({tr('settings.providers.custom_replace_tag')})" if f.name == REPLACEMENT_FILE else "")
        item = QListWidgetItem(label)
        item.setData(Qt.ItemDataRole.UserRole, f.name)
        self.custom_list.addItem(item)
    self.custom_empty.setVisible(not files)

def _on_add_custom_file(self) -> None:
    from PySide6.QtWidgets import QFileDialog
    from ..providers_custom import custom_providers_dir, install_definition_file, validate_definition_file
    path, _ = QFileDialog.getOpenFileName(self, tr("settings.providers.custom_add"), "", "JSON (*.json)")
    if not path:
        return
    QMessageBox.warning(self, tr("settings.providers.burst_warning_title"), tr("settings.providers.legal_warning"))
    ids, err = validate_definition_file(Path(path))
    if err is not None:
        QMessageBox.warning(self, tr("settings.providers.custom_add"), tr("settings.providers.custom_install_fail").format(error=err))
        return
    try:
        dest = install_definition_file(Path(path), custom_providers_dir())
    except ValueError as exc:
        QMessageBox.warning(self, tr("settings.providers.custom_add"), tr("settings.providers.custom_install_fail").format(error=exc))
        return
    self.burst_status.setText(tr("settings.providers.custom_installed").format(name=dest.name, ids=", ".join(ids)))
    self.refresh_custom_files()

def _on_remove_custom_file(self) -> None:
    from ..providers_custom import custom_providers_dir, remove_custom_file
    for item in self.custom_list.selectedItems():
        name = item.data(Qt.ItemDataRole.UserRole)
        if remove_custom_file(custom_providers_dir(), str(name)):
            self.custom_list.takeItem(self.custom_list.row(item))
    self.custom_empty.setVisible(self.custom_list.count() == 0)

def _on_open_custom_dir(self) -> None:
    import os, subprocess
    d = custom_providers_dir()
    d.mkdir(parents=True, exist_ok=True)
    if os.name == "nt":
        os.startfile(str(d))  # type: ignore[attr-defined]
    else:
        subprocess.Popen(["xdg-open", str(d)])

def _on_open_reference(self) -> None:
    import os, subprocess
    ref = custom_providers_dir() / REFERENCE_FILE
    if not ref.is_file():
        return
    if os.name == "nt":
        os.startfile(str(ref))  # type: ignore[attr-defined]
    else:
        subprocess.Popen(["xdg-open", str(ref)])
```

(`Path` et `REFERENCE_FILE` à importer en haut du fichier. Supprimer `self.custom_input` et toute référence à `settings.extra_providers`.)

- [ ] **Step 3:** Mettre à jour `showEvent` pour rafraîchir aussi les fichiers perso :

```python
def showEvent(self, event) -> None:
    super().showEvent(event)
    self.refresh_daemon_providers()
    self.refresh_custom_files()
```

- [ ] **Step 4:** Commit `git commit -m "feat(ui): définitions providers perso = fichiers Burst JSON dans daemon/providers"`

### Task 4: Supprimer `extra_providers` de la config

**Files:**
- Modify: `pitare/config.py`
- Modify: `tests/test_ui_settings_view.py`

- [ ] **Step 1:** Retirer la ligne `extra_providers: list = field(default_factory=list)` de `Settings` (garder `field` import si encore utilisé par `disabled_providers` — oui).
- [ ] **Step 2:** Dans `tests/test_ui_settings_view.py`, remplacer `test_custom_add_remove` par :

```python
def test_custom_files_listed_and_removable(app, tmp_path, monkeypatch):
    import pitare.ui.settings_view as sv
    from pitare.config import Settings
    from pitare.ui.settings_view import SettingsView
    import pitare.providers_custom as pc
    monkeypatch.setattr(pc, "default_config_dir", lambda: tmp_path)
    monkeypatch.setattr(sv, "custom_providers_dir", lambda: tmp_path / "daemon" / "providers", raising=False)
    # le module UI importe custom_providers_dir via ..providers_custom : patcher là aussi
    (tmp_path / "daemon" / "providers").mkdir(parents=True)
    (tmp_path / "daemon" / "providers" / "10-mine.json").write_text('{"p": {"base_url": "https://a/Q"}}', encoding="utf-8")
    (tmp_path / "daemon" / "providers" / "settings.json").write_text("{}", encoding="utf-8")
    view = SettingsView(Settings(), FakeClient())
    view.refresh_custom_files()
    assert view.custom_list.count() == 1
    assert view.custom_list.item(0).data(Qt.ItemDataRole.UserRole) == "10-mine.json"
    view.custom_list.item(0).setSelected(True)
    view._on_remove_custom_file()
    assert view.custom_list.count() == 0
    assert not (tmp_path / "daemon" / "providers" / "10-mine.json").exists()
    view.close()
```

(Si le monkeypatch de `sv.custom_providers_dir` ne prend pas parce que la méthode importe la fonction au call time depuis `..providers_custom`, patcher `pc.custom_providers_dir` directement — les deux patches sont fournis, un seul suffit.)

- [ ] **Step 3:** Run `py -3.12 -m pytest tests/test_ui_settings_view.py tests/test_config.py tests/test_providers_custom.py -q 2>&1 | tr '\r' '\n' | grep -a "passed\|failed\|FAILED"`.
- [ ] **Step 4:** Commit `git commit -m "refactor: supprime Settings.extra_providers (remplacé par fichiers JSON dans daemon/providers)"`

### Task 5: Suite complète + captures

- [ ] **Step 1:** Run `QT_QPA_FONTDIR=/c/Windows/Fonts py -3.12 -m pytest -q --deselect tests/test_player_ipc.py 2>&1 | tr '\r' '\n' | tail -2` → tous verts.
- [ ] **Step 2:** Run `QT_QPA_FONTDIR=/c/Windows/Fonts py -3.12 scripts/capture_screenshots.py` → 24 captures, `04-settings.png` à jour.
- [ ] **Step 3:** Commit `git commit -m "docs: captures régénérées (bloc définitions personnalisées)"`

---

## Self-Review

- **Spec coverage:** ajout via fichier JSON validé ✔, listing ✔, suppression ✔, dossier/référence ✔, note prochain démarrage ✔, extra_providers supprimé ✔, i18n ✔, tests ✔.
- **Placeholders:** aucun.
- **Consistency:** `custom_providers_dir()`, `validate_definition_file()`, `install_definition_file()`, `list_custom_files()`, `remove_custom_file()`, `RESERVED_FILES`, `REFERENCE_FILE`, `REPLACEMENT_FILE` — mêmes noms dans toutes les tâches.
- **Rétrocompat:** `load_settings` filtre les clés inconnues → les anciens `settings.json` avec `extra_providers` se chargent sans erreur.

## Execution Handoff

Plan saved to `docs/superpowers/plans/2026-12-10-custom-provider-definitions.md`. Per user convention, execution is **inline native** — say « vas y » to start.
