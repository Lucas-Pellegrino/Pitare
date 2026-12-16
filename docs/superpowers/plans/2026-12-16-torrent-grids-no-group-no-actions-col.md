# Torrent grids : plus de groupage par provider, colonne seeds par défaut, colonne actions supprimée (clic droit)

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Dans les deux grilles de torrents (fiche détail + onglet recherche) : (1) ne plus grouper/trier par provider, (2) la colonne `seeders` fait partie des colonnes visibles par défaut, (3) supprimer la colonne `actions` inline — les actions (play/queue/magnet/titre/page/exclure) restent accessibles par clic droit, et le double-clic/Entrée lance toujours la lecture.

**Architecture:** Suppression simple et nette (YAGNI) : on retire le code de groupage (`group_streams_by_provider`/`should_group_streams` de `pitare/ui/rows.py` et toute la mécanique de lignes de groupe de `media_detail_page.py`) et la colonne `actions` des deux `QTableWidget` (colonne 7 fiche détail, colonne 5 recherche). Les defaults de `Settings.streams_columns`/`Settings.search_columns` perdent la clé `"actions"` et gardent `"seeders"`. Les menus contextuels existants (`_build_streams_context_menu` / `_build_raw_context_menu`) couvrent déjà play/queue — aucun ajout nécessaire. Les clés de persistance inconnues (`"actions"` dans un settings.json existant) sont ignorées naturellement puisqu'elles ne figurent plus dans `_STREAMS_COL_KEYS`/`_RAW_COL_KEYS`.

**Tech Stack:** PySide6 (QTableWidget), Python 3.12 (`py -3.12`), pytest en chunks offscreen, fichiers repo en CRLF (éditer via l'outil `edit` ou un heredoc `py -3.12` avec `newline=""`).

**Spec source:** demande utilisateur 2026-12-16 : « On ne va pas trier les torrents par providers, ajoute la colonne seed par défaut et supprime la colonne action -> clic droit permet les actions. Applique aussi sur l'onglet recherche. » Note : la colonne `seeders` est déjà dans les defaults actuels ; le plan l'épine par un test de régression et la maintient après suppression de `actions`.

## File Structure

- `pitare/config.py:48,50` — defaults `streams_columns` / `search_columns` (sans `"actions"`).
- `pitare/ui/rows.py:155-170` — supprimer `group_streams_by_provider()` et `should_group_streams()` (code mort sinon).
- `pitare/ui/media_detail_page.py` — retirer groupage (lignes ~57, 1387-1420, 1681, 1765) et colonne actions (colonne 7 : lignes ~60-61, 240, 258-262, 265, 1484-1504, 1630-1655).
- `pitare/ui/search_tab.py` — retirer colonne actions (colonne 5 : lignes ~61-62, 333-335, 359-362, 1088, 1312-1335, 1444-1466).
- `pitare/i18n.py:308,791` — supprimer la clé `"streams.col.actions"` (fr + en, parité testée).
- `tests/test_config.py`, `tests/test_streams_grid.py`, `tests/test_ui_media_detail.py`, `tests/test_ui_search_raw_grid.py` — tests d'abord (rouges), puis code.
- `docs/screenshots/*` — captures à régénérer après modif UI.

---

### Task 1: Defaults config — seeders par défaut, plus d'actions

**Files:**
- Modify: `pitare/config.py:48,50`
- Test: `tests/test_config.py`

- [ ] **Step 1: Write the failing test** (ajouter dans `tests/test_config.py`)

```python
def test_default_grid_columns_seeders_in_actions_out():
    s = Settings()
    assert "seeders" in s.streams_columns
    assert "actions" not in s.streams_columns
    assert "seeders" in s.search_columns
    assert "actions" not in s.search_columns
```

- [ ] **Step 2: Run test to verify it fails**

```bash
QT_QPA_PLATFORM=offscreen py -3.12 -m pytest tests/test_config.py::test_default_grid_columns_seeders_in_actions_out -q
```
Expected: FAIL (assert "actions" not in ...)

- [ ] **Step 3: Write minimal implementation** (`pitare/config.py`)

```python
streams_columns: list = field(default_factory=lambda: ["title", "episode", "quality", "size", "seeders", "source"])
search_columns: list = field(default_factory=lambda: ["title", "quality", "size", "seeders", "source"])
```

- [ ] **Step 4: Run test to verify it passes** (même commande) + chunk complet : `QT_QPA_PLATFORM=offscreen py -3.12 -m pytest tests/test_config.py -q`

- [ ] **Step 5: Commit**

```bash
git add pitare/config.py tests/test_config.py
git commit -m "feat(streams-grid): colonnes par défaut = colonnes métier (seeders inclus), plus de colonne actions"
```

### Task 2: Supprimer le groupage par provider (fonction pure + tests)

**Files:**
- Modify: `pitare/ui/rows.py:155-170`
- Test: `tests/test_streams_grid.py`

- [ ] **Step 1: Delete the failing tests' targets** — supprimer dans `tests/test_streams_grid.py` les deux tests `test_group_streams_by_provider_preserves_order` (lignes ~62-73) et `test_group_streams_should_group_threshold` (lignes ~76-84), et les imports associés en haut du fichier si plus utilisés.

- [ ] **Step 2: Run remaining tests to verify they pass** (ils ne dépendent pas du groupage)

```bash
QT_QPA_PLATFORM=offscreen py -3.12 -m pytest tests/test_streams_grid.py -q
```

- [ ] **Step 3: Remove dead code** (`pitare/ui/rows.py`) — supprimer intégralement :

```python
def group_streams_by_provider(streams) -> list:
    ...  # lignes 155-162

def should_group_streams(streams) -> bool:
    ...  # lignes 165-170
```

- [ ] **Step 4: Verify** — grep ne trouve plus rien, tests passent :

```bash
grep -rn "group_streams_by_provider\|should_group_streams" pitare/ tests/ ; QT_QPA_PLATFORM=offscreen py -3.12 -m pytest tests/test_streams_grid.py -q
```
Expected: aucun match, tests OK.

- [ ] **Step 5: Commit**

```bash
git add pitare/ui/rows.py tests/test_streams_grid.py
git commit -m "refactor(streams-grid): supprime le groupage par provider (fonctions mortes)"
```

### Task 3: Fiche détail — plus de groupage, plus de colonne actions

**Files:**
- Modify: `pitare/ui/media_detail_page.py`
- Test: `tests/test_ui_media_detail.py`

- [ ] **Step 1: Write the failing tests** (remplacer dans `tests/test_ui_media_detail.py`)

Remplacer `test_streams_grouped_by_provider_when_many` (ligne ~946) par :

```python
def test_streams_never_grouped_by_provider(app, tmp_path, monkeypatch):
    """Plus de groupage par source : grille plate même avec >15 résultats / >2 sources."""
    # même fixture que l'ancien test (20 streams, 3 providers) puis :
    group_role = _Qt.ItemDataRole.UserRole + 3
    group_rows = [r for r in range(page.streams_table.rowCount())
                  if page.streams_table.item(r, 0) is not None
                  and page.streams_table.item(r, 0).data(group_role)]
    assert group_rows == []
    assert page.streams_table.rowCount() == 20  # toutes les lignes sont des streams
```

Remplacer `test_stream_row_has_inline_actions_with_hover_opacity` (ligne ~877) par :

```python
def test_stream_row_no_actions_column_context_menu_covers_play(app, tmp_path, monkeypatch):
    """Plus de colonne actions inline ; le clic droit couvre play/queue."""
    # même fixture (1 stream) puis :
    assert page.streams_table.columnCount() == 7  # title, episode, quality, size, seeders, source, rang
    menu = page._build_streams_context_menu(stream)
    datas = [a.data() for a in menu.actions() if a.data()]
    assert "play" in datas and "queue" in datas
```

Mettre à jour `test_streams_columns_hideable_and_persisted` (~972) et `test_streams_columns_restored_on_start` (~994) : retirer `"actions"` des listes de colonnes attendues/ persistées.

- [ ] **Step 2: Run to verify they fail**

```bash
QT_QPA_PLATFORM=offscreen py -3.12 -m pytest tests/test_ui_media_detail.py -q -k "grouped or actions_column or columns_"
```
Expected: FAIL.

- [ ] **Step 3: Implementation** (`pitare/ui/media_detail_page.py`)

1. Ligne 57 : supprimer `_GROUP_ROLE = Qt.ItemDataRole.UserRole + 3`.
2. Lignes 60-61 : `_STREAMS_COL_KEYS = {0: "title", 1: "episode", 2: "quality", 3: "size", 4: "seeders", 5: "source"}` et `_STREAMS_COL_LABELS` idem sans la clé 7.
3. Ligne 234-241 : `QTableWidget(0, 8)` → `QTableWidget(0, 7)` ; labels → `[tr("raw.col.title"), tr("raw.col.episode"), tr("raw.col.quality"), tr("raw.col.size"), tr("raw.col.seeds"), tr("raw.col.source"), ""]` (dernier = rang caché) ; supprimer `setColumnHidden(7, False)`.
4. Lignes 258-262 : supprimer les 2 lignes du resize mode fixe de la colonne 7 (`setSectionResizeMode(7, ...)` + `setColumnWidth(7, 64)`).
5. Ligne 265 : supprimer `self.streams_table.viewport().installEventFilter(self)`.
6. Lignes 1387-1420 : supprimer l'import `group_streams_by_provider, should_group_streams`, la variable `grouping`, et tout le bloc `if grouping: ... else: plan = [...]` → garder uniquement `plan = [("stream", None, None, st) for st in filtered]` ; supprimer le bloc `if entry[0] == "group": ... continue`.
7. Lignes 1484-1504 : supprimer tout le bloc actions (`actions = QWidget()` … `self._set_row_actions_opacity(row, 0.5)`).
8. Lignes 1630-1655 : supprimer `_set_row_actions_opacity` et `eventFilter` (plus rien à rendre visible au hover).
9. Ligne ~1681 (`_on_stream_activated`) : supprimer le bloc `if item is not None and item.data(_GROUP_ROLE): self._toggle_group_row(row); return`.
10. Ligne ~1765 : supprimer le test `if item is not None and item.data(_GROUP_ROLE):` (et `_toggle_group_row` ~1676-1684).
11. `_on_streams_sort_changed` : docstring « hors rang (6) -> grille plate (lot C) » → simplifier (plus de re-render spécial, garder `self._streams_sort_col = col; self._render_streams_table()`).

- [ ] **Step 4: Run tests**

```bash
QT_QPA_PLATFORM=offscreen py -3.12 -m pytest tests/test_ui_media_detail.py -q
```
Expected: PASS. Puis chunk i18n : `QT_QPA_PLATFORM=offscreen py -3.12 -m pytest tests/test_i18n.py -q`

- [ ] **Step 5: Commit**

```bash
git add pitare/ui/media_detail_page.py tests/test_ui_media_detail.py
git commit -m "feat(streams-grid): fiche détail — grille plate (plus de groupage provider), colonne actions supprimée (clic droit + double-clic)"
```

### Task 4: Onglet recherche — supprimer la colonne actions

**Files:**
- Modify: `pitare/ui/search_tab.py`
- Test: `tests/test_ui_search_raw_grid.py`

- [ ] **Step 1: Write the failing test** (remplacer `test_raw_grid_chips_dots_recommended_actions`, ligne ~44, dans `tests/test_ui_search_raw_grid.py`)

```python
def test_raw_grid_no_actions_column_context_menu_covers_play(app, tmp_path, monkeypatch):
    """5 colonnes métier, plus de colonne actions ; clic droit couvre play/queue."""
    # même fixture (3 résultats) puis :
    assert tab.table.columnCount() == 5
    assert tab.table.cellWidget(0, 5) is None or tab.table.columnCount() == 5
    menu = tab._build_raw_context_menu(tab.results[0])
    datas = [a.data() for a in menu.actions() if a.data() is not None]
    assert "play" in datas and "queue" in datas
```

Mettre à jour `test_raw_columns_hideable_and_persisted` (ligne ~94) : le menu en-tête n'a plus que 5 colonnes (pas de clé `5`/`"actions"`).

- [ ] **Step 2: Run to verify it fails**

```bash
QT_QPA_PLATFORM=offscreen py -3.12 -m pytest tests/test_ui_search_raw_grid.py -q
```
Expected: FAIL.

- [ ] **Step 3: Implementation** (`pitare/ui/search_tab.py`)

1. Lignes 61-62 : `_RAW_COL_KEYS = {0: "title", 1: "quality", 2: "size", 3: "seeders", 4: "source"}` et `_RAW_COL_LABELS` idem sans la clé 5.
2. Ligne 333 : `QTableWidget(0, len(RAW_HEADER_KEYS) + 1)` → `QTableWidget(0, len(RAW_HEADER_KEYS))`.
3. Ligne 335 : labels → `[tr(k) for k in RAW_HEADER_KEYS]` (plus de `+ [""]`).
4. Lignes 359-360 : supprimer `setSectionResizeMode(5, Fixed)` + `setColumnWidth(5, 64)`.
5. Ligne 362 : supprimer `self.table.viewport().installEventFilter(self)`.
6. Ligne ~1088 : `if col not in RAW_SORT_KEYS: return  # colonne actions (5) non triable` → ce garde-corps devient inutile (toutes les colonnes sont triables) ; supprimer la ligne (ou garder le guard, YAGNI : supprimer).
7. Lignes 1312-1335 : supprimer tout le bloc actions (`actions = QWidget()` … `_set_row_actions_opacity(row, 0.5)`).
8. Lignes 1444-1466 : supprimer `_set_row_actions_opacity` et `eventFilter`.

- [ ] **Step 4: Run tests**

```bash
QT_QPA_PLATFORM=offscreen py -3.12 -m pytest tests/test_ui_search_raw_grid.py tests/test_ui_search_sections.py -q
```
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add pitare/ui/search_tab.py tests/test_ui_search_raw_grid.py
git commit -m "feat(search): grille torrents — colonne actions supprimée (clic droit + double-clic)"
```

### Task 5: i18n — supprimer la clé devenue morte

**Files:**
- Modify: `pitare/i18n.py:308,791`

- [ ] **Step 1: Supprimer** `"streams.col.actions": "Actions",` dans le bloc `fr` (ligne 308) et dans le bloc `en` (ligne 791 — vérifier la traduction anglaise exacte avec `grep -n "streams.col.actions" pitare/i18n.py`).
- [ ] **Step 2: Run i18n parity tests**

```bash
QT_QPA_PLATFORM=offscreen py -3.12 -m pytest tests/test_i18n.py -q
```
Expected: PASS (parité fr/en maintenue).

- [ ] **Step 3: Commit**

```bash
git add pitare/i18n.py
git commit -m "chore(i18n): supprime la clé streams.col.actions (colonne supprimée)"
```

### Task 6: Full vérification (chunks)

- [ ] **Step 1:** Lancer les chunks concernés (jamais de run full) :

```bash
QT_QPA_PLATFORM=offscreen py -3.12 -m pytest tests/test_ui_media_detail.py tests/test_ui_search_raw_grid.py tests/test_streams_grid.py -q
QT_QPA_PLATFORM=offscreen py -3.12 -m pytest tests/test_config.py tests/test_i18n.py tests/test_design_tokens.py -q
QT_QPA_PLATFORM=offscreen py -3.12 -m pytest tests/test_ui_search_sections.py tests/test_ui_search_home.py tests/test_ui_search_local.py tests/test_ui_search_queries.py -q
```
Expected: 0 failed. Noter le total dans le commit de fin.

- [ ] **Step 2:** `grep -rn "rowActions\|_set_row_actions_opacity\|_GROUP_ROLE\|streams.col.actions\|group_streams" pitare/ tests/ docs/superpowers/plans/2026-12-15*` → aucune occurrence dans `pitare/` et `tests/` (les anciens plans/specs historiques gardent leurs références, c'est OK).

### Task 7: Captures d'écran + commit final

- [ ] **Step 1:** Régénérer les captures :

```bash
QT_QPA_PLATFORM=offscreen QT_QPA_FONTDIR=/c/Windows/Fonts py -3.12 scripts/capture_screenshots.py
```

- [ ] **Step 2:** Vérifier à l'œil (ou au pixel via QImage) que les grilles n'ont plus de colonne actions et que SEEDS est visible par défaut.

- [ ] **Step 3: Commit**

```bash
git add docs/screenshots/
git commit -m "chore: captures régénérées (grilles sans colonne actions, sans groupage)"
```

---

## Self-Review (checklist)

1. **Spec coverage:** (a) plus de tri/groupage par provider → Task 2 + Task 3 (fiche détail ; l'onglet recherche n'a jamais groupé). (b) colonne seed par défaut → Task 1 + test de régression, `seeders` reste dans les deux defaults. (c) colonne actions supprimée, clic droit pour les actions → Task 3 + Task 4 ; les menus contextuels `_build_streams_context_menu`/`_build_raw_context_menu` ont déjà play/queue/magnet/titre/page/exclure, double-clic/Entrée = play conservé. (d) « applique aussi sur l'onglet recherche » → Task 4.
2. **Placeholder scan:** aucun TBD ; chaque étape a son code ou sa commande exacte.
3. **Type consistency:** `_STREAMS_COL_KEYS`/`_RAW_COL_KEYS` perdent la clé actions des deux côtés ; `Settings.streams_columns`/`search_columns` cohérentes avec les `_COL_KEYS` ; `_GROUP_ROLE` supprimé partout (media_detail_page + test).

## Execution Handoff

Plan saved to `docs/superpowers/plans/2026-12-16-torrent-grids-no-group-no-actions-col.md`. Two execution options:

1. **Subagent-Driven (recommended)** - fresh subagent per task, review between tasks.
2. **Inline Execution** - executing-plans in this session, batch execution with checkpoints.
