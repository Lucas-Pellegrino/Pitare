# Listes par défaut « sorties récentes » + skeletons — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** La liste par défaut de chaque onglet (Films `now_playing`, Séries `on_the_air`, Animés `tmdb_recent`) est la 1ʳᵉ entrée du combobox, et des skeletons shimmer s'affichent tant que la liste n'est pas chargée.

**Architecture:** Réordonnancement des constantes `LISTS_BY_KIND` (catalogue.py) et `LISTS` (anime_tab.py) — le combobox prend l'index 0 par défaut, aucun autre changement fonctionnel. Skeletons : réutilisation de `skeleton_row` (pitare/ui/skeleton.py, pattern search_tab) — page dédiée dans le QStackedWidget du catalogue, widget dédié dans le layout de l'onglet animés. Fallback « daemon trop ancien » de l'onglet animés : retomber sur la 1ʳᵉ entrée *activée* (plus l'index 0 en dur).

**Tech Stack:** PySide6 (Qt offscreen pour les tests), pytest, repo Pitare (Windows, `py -3.12`).

Spec approuvée : `docs/superpowers/specs/2026-12-17-default-lists-recent-skeleton-design.md`

## Task 1: Tests de l'ordre par défaut (fail first)

**Files:**
- Test: `tests/test_ui_catalogue.py`
- Test: `tests/test_ui_anime_tab.py`

- [ ] **Step 1:** Ajouter dans `tests/test_ui_catalogue.py` (près de `test_list_combo_has_trending_and_trakt`, ~ligne 285) :

```python
def test_default_list_is_recent_releases(app, catalogue):
    """La liste par défaut de chaque onglet est la 1re entrée du combobox :
    sorties récentes (now_playing films / on_the_air séries)."""
    from pitare.ui.catalogue import LISTS_BY_KIND
    assert LISTS_BY_KIND["movies"][0][1] == "now_playing"
    assert LISTS_BY_KIND["shows"][0][1] == "on_the_air"
    assert catalogue.list_filter.currentIndex() == 0
    assert catalogue.list_filter.currentText() == tr("catalog.list.movies.now_playing")
```

(`tr` est importé en haut du fichier ? sinon `from pitare.i18n import tr` — vérifier l'import existant dans le fichier.)

- [ ] **Step 2:** Ajouter dans `tests/test_ui_anime_tab.py` :

```python
def test_default_list_is_tmdb_recent(app, browse_calls, tmp_path):
    """Onglet animés : la liste par défaut est la source TMDB 'sorties récentes'."""
    import pitare.ui.anime_tab as at
    assert at.LISTS[0][0] == "anime.list.tmdb_recent"
    assert at.LISTS[0][1] == "tmdb"
    w = at.AnimeTab(FakeTmdbClient(), cache_dir=tmp_path)
    assert w.list_filter.currentIndex() == 0
    w.stop(); w.loader.stop(); w.deleteLater()
```

- [ ] **Step 3:** Run (chunked, offscreen) :
`QT_QPA_PLATFORM=offscreen py -3.12 -m pytest tests/test_ui_catalogue.py::test_default_list_is_recent_releases tests/test_ui_anime_tab.py::test_default_list_is_tmdb_recent -v`
Expected: FAIL (les listes commencent par "popular").

## Task 2: Réordonnancement des listes

**Files:**
- Modify: `pitare/ui/catalogue.py:36-54` (`LISTS_BY_KIND`)
- Modify: `pitare/ui/anime_tab.py:56-66` (`LISTS`)

- [ ] **Step 1:** Dans `LISTS_BY_KIND["movies"]`, déplacer `("catalog.list.movies.now_playing", "now_playing"),` en 1ʳᵉ position. Dans `["shows"]`, déplacer `("catalog.list.shows.on_the_air", "on_the_air"),` en 1ʳᵉ position. Ordre relatif du reste inchangé.
- [ ] **Step 2:** Dans `anime_tab.py` `LISTS`, déplacer `("anime.list.tmdb_recent", "tmdb", {"kind": "shows", "params": {"air_days": 30, "sort": "last_air_date.desc"}}),` en 1ʳᵉ position.
- [ ] **Step 3:** Run les 2 tests de Task 1 -> PASS. Run aussi `tests/test_ui_catalogue.py` et `tests/test_ui_anime_tab.py` entiers (chunked bg si besoin) pour repérer les tests qui supposaient l'ancien index 0 (ex. `setCurrentIndex(0)  # retour AniList` dans test_ui_anime_tab.py lignes ~796 et ~911, et `assert w.list_filter.currentIndex() == 0` ligne ~835).
- [ ] **Step 4:** Commit : `git commit -m "feat: listes par défaut = sorties récentes (now_playing / on_the_air / tmdb_recent)"`

## Task 3: Tests des skeletons (fail first)

**Files:**
- Test: `tests/test_ui_catalogue.py`
- Test: `tests/test_ui_anime_tab.py`

- [ ] **Step 1:** `tests/test_ui_catalogue.py` :

```python
def test_skeleton_page_shown_while_loading(app, tmp_path, monkeypatch):
    """Pendant le 1er chargement, le stack affiche la page skeletons ; à réception,
    il revient sur la page contenu."""
    monkeypatch.setattr("pitare.ui.catalogue.default_config_dir", lambda: tmp_path)
    client = FakeClient()
    w = CatalogueWidget(client)
    w.ensure_loaded()
    assert w.stack.currentWidget() is w.skel_page  # chargement en cours -> skeletons
    _wait_loaded(w)
    assert w.stack.currentWidget() is w.content_page
    w.stop(); w.close(); w.deleteLater()
```

- [ ] **Step 2:** `tests/test_ui_anime_tab.py` (à côté de `test_default_list_is_tmdb_recent`) :

```python
def test_skeletons_shown_while_loading(app, browse_calls, tmp_path):
    """Onglet animés : skeletons visibles tant que la liste n'est pas arrivée."""
    import pitare.ui.anime_tab as at
    w = at.AnimeTab(FakeTmdbClient(), cache_dir=tmp_path)  # reload() dans __init__
    assert w.skeletons.isVisibleTo(w)  # chargement en cours, grille vide
    _wait_worker(w)
    assert not w.skeletons.isVisibleTo(w)  # résultats reçus -> skeletons cachés
    w.stop(); w.loader.stop(); w.deleteLater()
```

- [ ] **Step 3:** Run les 2 tests -> FAIL (`AttributeError: skel_page` / `skeletons`).

## Task 4: Skeletons dans le catalogue

**Files:**
- Modify: `pitare/ui/catalogue.py`

- [ ] **Step 1:** Ligne ~384, garder une ref sur la page contenu et ajouter la page skeletons :
```python
        self.stack.addWidget(left)
```
devient :
```python
        self.content_page = left
        self.stack.addWidget(self.content_page)
        # page skeletons shimmer pendant le chargement (meme pattern que search_tab)
        from .skeleton import skeleton_row
        self.skel_page = QWidget()
        sklay = QVBoxLayout(self.skel_page)
        sklay.setContentsMargins(0, 0, 0, 0)
        sklay.setSpacing(16)
        sklay.addWidget(skeleton_row(10))
        sklay.addWidget(skeleton_row(10))
        sklay.addStretch(1)
        self.stack.addWidget(self.skel_page)
```
- [ ] **Step 2:** Dans `_load_server_page`, bloc `if first:` (~ligne 612), ajouter `self.stack.setCurrentWidget(self.skel_page)` après `self.count_label.setText(tr("catalog.loading"))`.
- [ ] **Step 3:** Dans `_render_page` (début de méthode), ajouter `self.stack.setCurrentWidget(self.content_page)` — couvre réception page (`_on_server_page`), erreur (`_on_list_failed`) et re-rendus filtres client-side.
- [ ] **Step 4:** Run `test_skeleton_page_shown_while_loading` + module `tests/test_ui_catalogue.py` -> PASS.
- [ ] **Step 5:** Commit : `git commit -m "feat(catalogue): skeletons shimmer pendant le chargement de la liste"`

## Task 5: Skeletons dans l'onglet animés

**Files:**
- Modify: `pitare/ui/anime_tab.py`

- [ ] **Step 1:** Juste après `layout.addWidget(self.grid, 1)` (~ligne 360, AVANT `self.reload()` de la ligne ~388) :
```python
        from .skeleton import skeleton_row
        self.skeletons = QWidget()
        sklay = QVBoxLayout(self.skeletons)
        sklay.setContentsMargins(0, 0, 0, 0)
        sklay.setSpacing(16)
        sklay.addWidget(skeleton_row(10))
        sklay.addWidget(skeleton_row(10))
        sklay.addStretch(1)
        self.skeletons.setVisible(False)
        layout.addWidget(self.skeletons)
```
- [ ] **Step 2:** Dans `reload()` (~ligne 831), après `self.grid.clear()` et `self.count_label.setText(tr("anime.loading"))`, ajouter `self.skeletons.setVisible(True)`.
- [ ] **Step 3:** Dans `_render_page()` (~ligne 908), en début de méthode, ajouter `self.skeletons.setVisible(False)` (couvre `_on_loaded` et `_on_failed`).
- [ ] **Step 4:** Run `test_skeletons_shown_while_loading` + `test_default_list_is_tmdb_recent` + module `tests/test_ui_anime_tab.py` -> voir Task 6 pour les échecs liés à l'index 0.
- [ ] **Step 5:** Commit : `git commit -m "feat(anime): skeletons shimmer pendant le chargement de la liste"`

## Task 6: Fallback « daemon trop ancien » -> 1ʳᵉ entrée activée (anime)

Avec `tmdb_recent` en index 0, le fallback « setCurrentIndex(0) » retomberait sur une entrée TMDB grisée. Remplacer par la 1ʳᵉ entrée activée.

**Files:**
- Modify: `pitare/ui/anime_tab.py` (`_apply_tmdb_availability` ~457, `_on_list_changed` ~762)
- Test: `tests/test_ui_anime_tab.py` (lignes ~796, ~835, ~911)

- [ ] **Step 1:** Ajouter une helper dans `anime_tab.py` :
```python
    def _first_enabled_list_index(self) -> int:
        """Index de la 1re entrée activée de la combo liste (fallback daemon ancien)."""
        model = self.list_filter.model()
        for i in range(self.list_filter.count()):
            item = model.item(i)
            if item is not None and item.flags() & Qt.ItemFlag.ItemIsEnabled:
                return i
        return 0
```
- [ ] **Step 2:** Dans `_apply_tmdb_availability`, remplacer `self.list_filter.setCurrentIndex(0)` par `self.list_filter.setCurrentIndex(self._first_enabled_list_index())` (et docstring : « retombe sur la 1ʳᵉ entrée activée (AniList) »).
- [ ] **Step 3:** Dans `_on_list_changed`, même remplacement pour le retour AniList forcé.
- [ ] **Step 4:** Adapter les tests : `setCurrentIndex(0)  # retour AniList` -> `setCurrentIndex(_list_index("anime.list.popular"))` (lignes ~796, ~911) ; dans `test_tmdb_entries_disabled_when_daemon_too_old`, `assert w.list_filter.currentIndex() == 0` -> `== _list_index("anime.list.popular")` et le commentaire.
- [ ] **Step 5:** Run module `tests/test_ui_anime_tab.py` entier -> PASS.
- [ ] **Step 6:** Commit : `git commit -m "fix(anime): fallback daemon ancien vers la 1re liste activée (tmdb_recent peut être l'index 0)"`

## Task 7: Vérification globale

- [ ] **Step 1:** Lancer les suites UI concernées en background chunkés (règle projet : jamais de run full, logs dans `C:\Users\hz230\.vibe\tmp\*.log`) : `tests/test_ui_catalogue.py`, `tests/test_ui_anime_tab.py`, `tests/test_ui_tabs.py`, `tests/test_design_tokens.py`, `tests/test_i18n.py`, `tests/test_ui_search_sections.py`.
- [ ] **Step 2:** Tous verts -> passer à Task 8. Sinon corriger et re-vérifier.

## Task 8: Captures d'écran (modif de pitare/ui/**)

- [ ] **Step 1:** `QT_QPA_PLATFORM=offscreen QT_QPA_FONTDIR=/c/Windows/Fonts py -3.12 scripts/capture_screenshots.py` (en local, selon AGENTS.md §8).
- [ ] **Step 2:** Commit des captures régénérées : `git commit -m "chore: captures régénérées après listes par défaut sorties récentes + skeletons"`

## Hors périmètre (ne PAS faire)

- Pas de nouvelle clé i18n, pas de changement API/daemon, pas de refacto du CardGrid.
