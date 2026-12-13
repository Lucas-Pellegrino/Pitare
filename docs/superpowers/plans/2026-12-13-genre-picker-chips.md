# Sélecteur de genres en chips (GenrePicker) — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Remplacer les deux `QListWidget` à checkboxes de sélection de genres (onglet Anime `genre_list` + combo « Inclure/Exclure », panneau avancé Films/Séries `adv_genre_list` + combo « OU/ET ») par un composant unique `GenrePicker` : segmented control 2 boutons pour le mode + chips `chipSoft` toggle wrap (sélection visible, clic direct).

**Architecture:** Nouveau module `pitare/ui/genre_picker.py` (`GenrePicker`, API : `set_genres`/`checked`/`checked_items`/`set_checked`/`mode`/`set_mode` + signal `changed`), QSS segmented `#segControl` ajouté dans `theme.py` (les chips réutilisent `chipSoft` existant, déjà testé WCAG AA). Intégrations : `anime_tab.py` et `catalogue.py` reroutent leurs lectures d'état vers le picker ; les wrappers `_set_checked_genres(...)` sont conservés (compat tests).

**Tech Stack:** Python 3.12 (`py -3.12`), PySide6 ≥ 6.5, pytest offscreen. Fichiers à line-endings mixtes (LF/CRLF) : **patcher par script Python** (`py -3.12` avec `open(..., newline="")` + recherche du marqueur en LF et CRLF), jamais par heredoc. Tests/captures/rebuild UNIQUEMENT en background : `nohup ... > /c/Users/hz230/.vibe/tmp/<nom>.log 2>&1 & disown` puis lire le log (« N passed » / « TOUT EST VERT »). `theme.py` est un f-string : accolades littérales doublées `{{ }}`.

**Spec de référence :** `docs/superpowers/specs/2026-12-13-genre-picker-chips-design.md` (commit `4f2cbda`, approuvée).

## File map

- Create: `pitare/ui/genre_picker.py`, `tests/test_ui_genre_picker.py`
- Modify: `pitare/ui/theme.py` (QSS `#segControl`), `pitare/ui/anime_tab.py`, `pitare/ui/catalogue.py`, `tests/test_ui_anime_tab.py`, `tests/test_ui_catalogue.py`, `scripts/capture_screenshots.py` (vues 07i/07g/07h), `CHANGELOG.md`

## Task 1: `GenrePicker` + QSS segmented (TDD)

**Files:** Create: `pitare/ui/genre_picker.py`, `tests/test_ui_genre_picker.py`; Modify: `pitare/ui/theme.py`

- [ ] **Step 1: Écrire `tests/test_ui_genre_picker.py` (failing)** — contenu complet :

```python
"""Tests offscreen du GenrePicker (chips toggle + segmented 2 boutons)."""

import os

import pytest
from PySide6.QtWidgets import QApplication, QPushButton

from pitare.ui.genre_picker import GenrePicker


@pytest.fixture(scope="module")
def app():
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
    application = QApplication.instance() or QApplication([])
    os.environ.pop("QT_QPA_PLATFORM", None)
    yield application
    application.quit()


def _picker():
    return GenrePicker("catalog.adv.genres",
                       [("catalog.adv.mode.or", "|"), ("catalog.adv.mode.and", ",")])


def test_set_genres_chips_soft_checkable(app):
    p = _picker()
    p.set_genres([("Action", 28), ("Comédie", 35)])
    chips = p.findChildren(QPushButton, "chipSoft")
    assert len(chips) == 2
    assert all(c.isCheckable() for c in chips)
    assert p.checked() == []


def test_toggle_chip_emits_changed_and_checked(app):
    p = _picker()
    p.set_genres([("Action", 28), ("Comédie", 35)])
    events = []
    p.changed.connect(lambda: events.append(1))
    chips = p.findChildren(QPushButton, "chipSoft")
    chips[0].setChecked(True)
    assert p.checked() == [28]
    assert events == [1]
    chips[0].setChecked(False)
    assert p.checked() == [] and len(events) == 2


def test_set_genres_and_set_checked_are_silent(app):
    p = _picker()
    events = []
    p.changed.connect(lambda: events.append(1))
    p.set_genres([("Action", 28)])
    p.set_checked([28])
    assert p.checked() == [28]
    assert events == []


def test_segmented_exclusive_mode_and_set_mode_silent(app):
    p = _picker()
    seg = p.findChildren(QPushButton, "segBtn")
    assert len(seg) == 2
    assert p.mode() == "|"                      # premier mode par défaut
    events = []
    p.changed.connect(lambda: events.append(1))
    seg[1].setChecked(True)                     # ET
    assert p.mode() == ","
    assert not seg[0].isChecked() and seg[1].isChecked()   # exclusif (QButtonGroup)
    assert events == [1]
    p.set_mode("|")
    assert p.mode() == "|" and seg[0].isChecked()
    assert events == [1]                        # set_mode programmatique : pas de signal


def test_checked_items_labels(app):
    p = _picker()
    p.set_genres([("Action", 28), ("Comédie", 35)])
    p.set_checked([35])
    assert p.checked_items() == [("Comédie", 35)]
```

- [ ] **Step 2: Run -> fail** (module inexistant) :

```bash
cd /c/Users/hz230/dev/Pitare && nohup py -3.12 -m pytest tests/test_ui_genre_picker.py -q > /c/Users/hz230/.vibe/tmp/t_gp_fail.log 2>&1 & disown
sleep 20; tail -2 /c/Users/hz230/.vibe/tmp/t_gp_fail.log
```

- [ ] **Step 3: Créer `pitare/ui/genre_picker.py`** — contenu complet :

```python
"""Sélecteur de genres multi-sélection : segmented 2 boutons (mode ET/OU ou Inclure/Exclure)
+ chips toggle (QPushButton#chipSoft, style existant testé WCAG AA) dans un FlowLayout.

Remplace les QListWidget à checkboxes (anime_tab.genre_list, catalogue.adv_genre_list) :
sélection visible en permanence, clic direct, clavier OK (checkable).
"""
from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QButtonGroup, QHBoxLayout, QPushButton, QVBoxLayout, QWidget

from ..i18n import tr
from .filter_chips import filter_pair
from .flow_layout import FlowLayout


class GenrePicker(QWidget):
    """Genres cochables en chips + mode (segmented).

    - modes : [(clé i18n, valeur), ...] — 2 modes, ex. catalogue
      [("catalog.adv.mode.or", "|"), ("catalog.adv.mode.and", ",")] ou anime
      [("anime.filter.genre.mode.include", "in"), ("anime.filter.genre.mode.exclude", "not")]
    - set_genres([(label, value), ...]) repeuple les chips SANS émettre changed.
    - checked() -> values cochées ; checked_items() -> [(label, value), ...]
    - mode() -> valeur du mode courant ; set_mode(value) programmatique (sans signal).
    - changed émis sur toggle de chip ou de bouton de mode (interaction utilisateur).
    """

    changed = Signal()

    def __init__(self, label_key: str, modes: list[tuple[str, str]], parent=None) -> None:
        super().__init__(parent)
        self._modes = list(modes)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(8)

        seg = QWidget(self)
        seg.setObjectName("segControl")
        sh = QHBoxLayout(seg)
        sh.setContentsMargins(2, 2, 2, 2)
        sh.setSpacing(0)
        self._seg_group = QButtonGroup(self)
        self._seg_group.setExclusive(True)
        self._seg_btns: list[tuple[QPushButton, str]] = []
        for key, val in self._modes:
            b = QPushButton(tr(key), seg)
            b.setObjectName("segBtn")
            b.setCheckable(True)
            b.setProperty("modeValue", val)
            b.toggled.connect(self._on_mode_toggled)
            self._seg_group.addButton(b)
            sh.addWidget(b)
            self._seg_btns.append((b, val))
        if self._seg_btns:
            self._seg_btns[0][0].setChecked(True)
        lay.addWidget(filter_pair(tr(label_key) + " :", seg))

        self._chips_box = QWidget(self)
        self._chips_layout = FlowLayout(self._chips_box)
        self._chips_layout.setContentsMargins(0, 0, 0, 0)
        self._chips_layout.setSpacing(6)
        self._chips: list[tuple[QPushButton, object]] = []
        lay.addWidget(self._chips_box)

    def set_genres(self, items: list[tuple[str, object]]) -> None:
        """Repeuple les chips (label, value) sans émettre changed."""
        for b, _v in self._chips:
            b.setParent(None)
            b.deleteLater()
        self._chips = []
        for label, value in items:
            chip = QPushButton(str(label), self._chips_box)
            chip.setObjectName("chipSoft")
            chip.setCheckable(True)
            chip.setProperty("genreValue", value)
            chip.toggled.connect(self._on_chip_toggled)
            self._chips_layout.addWidget(chip)
            self._chips.append((chip, value))

    def checked(self) -> list:
        return [v for b, v in self._chips if b.isChecked()]

    def checked_items(self) -> list:
        return [(b.text(), v) for b, v in self._chips if b.isChecked()]

    def set_checked(self, values: list) -> None:
        values = list(values)
        for b, v in self._chips:
            b.blockSignals(True)
            b.setChecked(v in values)
            b.blockSignals(False)

    def mode(self) -> str:
        for b, v in self._seg_btns:
            if b.isChecked():
                return v
        return self._modes[0][1] if self._modes else ""

    def set_mode(self, value: str) -> None:
        for b, v in self._seg_btns:
            if v == value:
                b.blockSignals(True)
                b.setChecked(True)
                b.blockSignals(False)
                return

    def _on_chip_toggled(self, _checked: bool) -> None:
        self.changed.emit()

    def _on_mode_toggled(self, checked: bool) -> None:
        if checked:
            self.changed.emit()
```

- [ ] **Step 4: QSS segmented dans `theme.py`** — insérer juste après le bloc `QPushButton#chipSoft:disabled` (ligne ~173), en f-string donc accolades doublées :

```
/* segmented control 2 boutons (GenrePicker) */
QWidget#segControl {{ background: {t['input']}; border: 1px solid {t['border']}; border-radius: 8px; }}
QWidget#segControl QPushButton {{ background: transparent; border: none; padding: 4px 10px; border-radius: 7px; color: {t['muted']}; }}
QWidget#segControl QPushButton:hover {{ color: {t['text']}; }}
QWidget#segControl QPushButton:checked {{ background: {t['accent_soft']}; color: {t['accent_text']}; }}
QWidget#segControl QPushButton:focus {{ border: 2px solid {t['accent_text']}; }}
```

- [ ] **Step 5: Run -> pass** :

```bash
cd /c/Users/hz230/dev/Pitare && nohup py -3.12 -m pytest tests/test_ui_genre_picker.py tests/test_design_tokens.py -q > /c/Users/hz230/.vibe/tmp/t_gp.log 2>&1 & disown
sleep 30; tail -2 /c/Users/hz230/.vibe/tmp/t_gp.log
```

Expected: `N passed` (5 picker + tokens verts).

- [ ] **Step 6: Commit**

```bash
git add pitare/ui/genre_picker.py pitare/ui/theme.py tests/test_ui_genre_picker.py && git commit -m "feat(ui): GenrePicker — genres en chips toggle + segmented mode (remplace QListWidget checkboxes)

Generated by Mistral Vibe.
Co-Authored-By: Mistral Vibe <vibe@mistral.ai>"
```

## Task 2: Intégration anime_tab.py (TDD : maj tests d'abord)

**Files:** Modify: `pitare/ui/anime_tab.py`, `tests/test_ui_anime_tab.py`

- [ ] **Step 1: Mettre à jour les tests (failing)** dans `tests/test_ui_anime_tab.py` :
  - `test_tmdb_source_enables_tmdb_filters_only` : remplacer `w.genre_mode, w.genre_list` par `w.genre_picker` dans la liste des widgets actifs.
  - `test_tmdb_collect_filters_genres_in_not` : remplacer le peuplement manuel de `genre_list` (QListWidgetItem) par `w.genre_picker.set_genres([("Action", 28), ("Comedy", 35)])` + `w.genre_picker.set_checked([28, 35])` ; le mode via `w.genre_picker.set_mode("in")` / `set_mode("not")`.
  - `test_genres_tmdb_ids_in_userrole` : remplacer la lecture `item.data(Qt.ItemDataRole.UserRole)` par `dict(w.genre_picker.checked_items())`-style : `items = {lbl: v for lbl, v in w.genre_picker._chips}` ou via `set_genres` retour — utiliser `p.checked_items()` après peuplement : `[(lbl, v) for ...]` ; pour AniList, `checked_items` vide et `_chips` values = noms. Adapter : `vals = [v for _l, v in w.genre_picker._chips]` ; TMDB → `vals` contient 28 ; AniList → `vals[0]` est un str (nom).
  - `test_multi_genre_include_and_exclude` (ligne ~461) et `_set_checked_genres` (lignes ~468/473) : remplacer `w.genre_list` par `w.genre_picker` (`set_checked`/`set_mode`) et les lectures de `itemChanged` par `genre_picker.checked()`.
- [ ] **Step 2: Run -> fail.**
- [ ] **Step 3: Patcher `anime_tab.py` par script Python** (slicing, LF/CRLF) :
  - import : ajouter `from .genre_picker import GenrePicker` (après `from .filter_chips import ...`).
  - création : remplacer le bloc `self.genre_mode = QComboBox() ... abar.addWidget(self.genre_list)  # bloc propre...` par :

```python
        self.genre_picker = GenrePicker("anime.filter.genre",
                                        [("anime.filter.genre.mode.include", "in"),
                                         ("anime.filter.genre.mode.exclude", "not")])
        self.genre_picker.changed.connect(self.reload)
        abar.addWidget(self.genre_picker)
```

  - `_on_genres` : remplacer le remplissage de `genre_list` par :

```python
        items = []
        for g in genres:
            if tmdb and isinstance(g, dict):
                items.append((str(g.get("name") or g.get("id")), g.get("id")))
            else:
                items.append((str(g), str(g)))
        self.genre_picker.set_genres(items)
```

  - `_collect_filters` : `checked = [self.genre_list.item(i).text() for i ...]` → `checked = [lbl for lbl, _v in self.genre_picker.checked_items()]` ; `self.genre_mode.currentData() == "not"` → `self.genre_picker.mode() == "not"`.
  - `_tmdb_collect_filters` : la boucle ids sur `genre_list` → `ids = self.genre_picker.checked()` ; `self.genre_mode.currentData()` → `self.genre_picker.mode()`.
  - `_set_checked_genres(self, names, exclude=False)` : nouveau corps (wrapper compat) :

```python
    def _set_checked_genres(self, names: list, exclude: bool = False) -> None:
        """Coche les genres du picker (par nom AniList ou id TMDB) puis recharge.
        Les valeurs absentes de la liste courante sont ignorées (plus de création à la volée)."""
        self.genre_picker.set_mode("not" if exclude else "in")
        self.genre_picker.set_checked(list(names))
        self.reload()
```

  - `_reset_genres` → `self.genre_picker.set_checked([])` + `self.reload()`.
  - `_update_chips` (branche AniList ET branche TMDB) : `checked = [self.genre_list.item(i).text() ...]` → `checked = [lbl for lbl, _v in self.genre_picker.checked_items()]` ; `self.genre_mode.currentData() == "not"` → `self.genre_picker.mode() == "not"`.
  - `_tmdb_on_widgets` : remplacer `self.genre_mode, self.genre_list` par `self.genre_picker`.
  - `_update_source_ui` : `self.genre_mode.setToolTip(...)` → `self.genre_picker.setToolTip(...)` ; `self.genre_mode.currentData() == "in"` → `self.genre_picker.mode() == "in"`.
- [ ] **Step 4: Run -> pass** :

```bash
cd /c/Users/hz230/dev/Pitare && nohup py -3.12 -m pytest tests/test_ui_anime_tab.py tests/test_ui_genre_picker.py -q > /c/Users/hz230/.vibe/tmp/t_gp_anime.log 2>&1 & disown
sleep 60; tail -2 /c/Users/hz230/.vibe/tmp/t_gp_anime.log
```

- [ ] **Step 5: Commit** : `feat(ui): onglet Anime — GenrePicker chips remplace genre_list/genre_mode`.

## Task 3: Intégration catalogue.py (TDD)

**Files:** Modify: `pitare/ui/catalogue.py`, `tests/test_ui_catalogue.py`

- [ ] **Step 1: Maj tests (failing)** dans `tests/test_ui_catalogue.py` : remplacer `adv_genre_list`/`adv_genre_mode` par `adv_genre_picker` (lignes ~529/553 `_set_checked_genres`, et les tests qui lisent les items cochés ou `with_genres` dans les params discover).
- [ ] **Step 2: Run -> fail.**
- [ ] **Step 3: Patcher `catalogue.py` par script** :
  - import `from .genre_picker import GenrePicker`.
  - remplacer le bloc `self.adv_genre_list = QListWidget() ... abar.addWidget(self.adv_genre_list)  # bloc propre...` par :

```python
        self.adv_genre_picker = GenrePicker("catalog.adv.genres",
                                            [("catalog.adv.mode.or", "|"), ("catalog.adv.mode.and", ",")])
        self.adv_genre_picker.changed.connect(self._apply_advanced)
        abar.addWidget(self.adv_genre_picker)
```

  - supprimer la connexion `self.adv_genre_mode.currentIndexChanged.connect(self._apply_advanced)` (ligne ~309).
  - `_on_genres` (~448) : garder le remplissage de `genre_filter` ; remplacer le bloc `adv_genre_list` par `self.adv_genre_picker.set_genres([(str(g.get("name") or g["id"]), g["id"]) for g in genres if isinstance(g, dict) and g.get("id") is not None])`.
  - `_advanced_genre_ids()` (~546) → `return list(self.adv_genre_picker.checked())`.
  - `_advanced_params()` : `sep = self.adv_genre_mode.currentData() or "|"` → `sep = self.adv_genre_picker.mode() or "|"`.
  - `_set_checked_genres(ids, mode=None)` (~530) → wrapper :

```python
    def _set_checked_genres(self, ids, mode=None) -> None:
        """Coche les genres du panneau avancé (par id) sans émettre de signaux ;
        mode ',' = ET, '|' = OU."""
        self.adv_genre_picker.set_checked(list(ids))
        if mode is not None:
            self.adv_genre_picker.set_mode(mode)
```

- [ ] **Step 4: Run -> pass** : `pytest tests/test_ui_catalogue.py tests/test_ui_genre_picker.py -q` (background, log `t_gp_cat.log`).
- [ ] **Step 5: Commit** : `feat(ui): catalogue (Films/Séries) — GenrePicker chips dans le panneau avancé`.

## Task 4: Captures + tests finaux + rebuild + CHANGELOG + push

- [ ] **Step 1: Captures** — `scripts/capture_screenshots.py` : s'assurer que les vues `07i-anime-filter-drawer.png` (volet anime ouvert, picker visible) et `07g-films-advanced.png` / `07h-...` (panneau avancé catalogue ouvert, adv_btn coché) montrent le picker ; cocher un genre + changer le mode pour la capture (ex. 07i : cocher « Action » via `genre_picker.set_checked([28])` après peuplement, mode « Exclure »). Lancer en background :

```bash
cd /c/Users/hz230/dev/Pitare && QT_QPA_PLATFORM=offscreen QT_QPA_FONTDIR=/c/Windows/Fonts PYTHONPATH=/c/Users/hz230/dev/Pitare nohup py -3.12 scripts/capture_screenshots.py > /c/Users/hz230/.vibe/tmp/captures_gp.log 2>&1 & disown
```

Lire visuellement `07i-anime-filter-drawer.png` et `07g-films-advanced.png` : chips visibles, chip cochée en accent, segmented lisible.

- [ ] **Step 2: Tests finaux chunkés (background)** : `pytest tests/test_ui_genre_picker.py tests/test_ui_anime_tab.py tests/test_ui_catalogue.py tests/test_design_tokens.py tests/test_i18n.py -q` → log `t_gp_final.log`, attendu `N passed`.
- [ ] **Step 3: Rebuild exe (background)** : `nohup py -3.12 scripts/rebuild_all.py > /c/Users/hz230/.vibe/tmp/rebuild_gp.log 2>&1 & disown` → verdict **TOUT EST VERT**.
- [ ] **Step 4: CHANGELOG** — entrée « Ajouté (suite 2026-12-13) » : sélecteur de genres en chips toggle + segmented ET/OU (GenrePicker) dans l'onglet Anime et le panneau avancé Films/Séries, remplace les listes à checkboxes.
- [ ] **Step 5: Commit + push** (captures, script, CHANGELOG).

## Self-review

1. **Couverture spec** : composant+QSS → Task 1 ; anime → Task 2 ; catalogue → Task 3 ; tests/captures/rebuild → Task 4. Complet.
2. **Placeholders** : aucun ; `genre_picker.py` et les tests sont donnés en entier ; les patchs anime/catalogue sont des blocs old→new précis (exécution par script de slicing à cause des line-endings mixtes).
3. **Cohérence API** : `set_genres`/`checked`/`checked_items`/`set_checked`/`mode`/`set_mode`/`changed` — identiques dans les 3 tasks. Wrappers `_set_checked_genres` conservés des deux côtés (anime: noms+exclude, catalogue: ids+mode). `chipSoft` existe déjà (theme.py:156-173) et est couvert par `test_chipsoft_accent_text_on_accent_soft_aa_both_themes`.
