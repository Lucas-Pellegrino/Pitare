# Audit UI/UX n°2 — correctifs (déc. 2026)

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Appliquer les 13 recommandations de `docs/AUDIT-UIUX-2.md` : supprimer le double champ de recherche, réparer les toasts qui débordent, traduire les textes bruts (kind/états/épisode picker), ajouter une barre de progression dans les téléchargements, gérer le singulier des chips, compacter les filtres anime, états vides, contraste des placeholders en thème clair.

**Architecture:** Petits changements ciblés par écran, TDD (test d'abord), un commit par tâche. i18n FR/EN systématique (`pitare/i18n.py`, parité testée par `tests/test_i18n.py`). Suite : `py -3.12 -m pytest -q --deselect tests/test_player_ipc.py` (attendu : 252+ passed).

**Tech Stack:** PySide6, Python 3.12 (`py -3.12`), pytest (Qt offscreen dans les fixtures).

---

### Task 1: A2 — toasts : plus de débordement à droite

**Files:** Modify `pitare/ui/toasts.py` ; Test `tests/test_ui_toasts.py`

- [ ] **Step 1: failing test** :

```python
def test_toast_stays_inside_parent(app):
    from pitare.ui.toasts import ToastStack
    from PySide6.QtWidgets import QWidget
    parent = QWidget()
    parent.resize(1280, 720)
    stack = ToastStack(parent, theme="dark")
    stack.push("Reprendre « Big Buck Bunny (2008) - Blender Open Movie » dans la Bibliothèque → En cours", "info", timeout_ms=60000)
    app.processEvents()
    for i in range(stack.layout.count()):
        w = stack.layout.itemAt(i).widget()
        if w is not None:
            assert w.x() + w.width() <= parent.width(), f"toast deborde: x={w.x()} w={w.width()} parent={parent.width()}"
            assert w.width() <= 380
```

- [ ] **Step 2: run, expect FAIL** (le toast dépasse quand le parent est redimensionné après le push, ou texte long).
- [ ] **Step 3:** dans `ToastStack`, déplacer le `resize_to_parent` pour qu'il s'applique à **chaque toast** au push (pas seulement au stack) : dans `push()`, après création du label : `label.setMaximumWidth(380)`, `label.setWordWrap(True)` (déjà) et appeler `self.resize_to_parent()` ; dans `resize_to_parent`, repositionner chaque toast enfant : `w.move(parent.width() - w.width() - 12, 56 + i * (w.height() + 8))` avec `w.setFixedWidth(min(380, parent.width() - 24))`.
- [ ] **Step 4/5:** tests + commit — `fix(ui): les toasts restent dans la fenetre (largeur capée 380, repositionnés au resize)`

### Task 2: A1 — supprimer le double champ de recherche

**Files:** Modify `pitare/ui/search_tab.py`, `pitare/ui/main_window.py` ; Test `tests/test_ui_shortcuts.py`, `tests/test_ui_search_local.py`

- [ ] **Step 1: failing test** — le SearchTab n'a plus de champ interne ; Ctrl+F focus la recherche globale :

```python
def test_ctrl_f_focuses_global_search(app, window):
    QTest.keyClick(window, Qt.Key.Key_F, Qt.ControlModifier)
    assert QApplication.focusWidget() is window.global_search

def test_search_tab_has_no_local_input(qt_app):
    tab = SearchTab(FakeClient())
    assert not hasattr(tab, "search_input") or tab.search_input is None
```

- [ ] **Step 2: FAIL.**
- [ ] **Step 3:** dans `SearchTab.__init__`, supprimer la barre `bar` avec `self.search_input`, `search_btn` (garder `cancel_btn`, `count_label`, `progress_bar` dans une barre allégée) ; `run_search` pose le texte dans `self.search_input` → remplacer par un attribut `self.current_query` ; `focus_search` n'existe plus → dans `MainWindow`, `QShortcut("Ctrl+F")` → `self.global_search.setFocus()` ; `_on_search` lit `self.current_query` au lieu de `self.search_input.text()` ; `run_search(query)` pose `self.current_query = query` puis `_on_search(keep_local=True)`.
- [ ] **Step 4/5:** mettre à jour les tests existants qui utilisent `tab.search_input` (grep dans tests/) ; commit — `fix(ui): un seul champ de recherche (global topbar), le doublon de l'onglet est supprimé`

### Task 3: A3/A5/A6 — fiche détail : traduire kind + statut, retirer l'année en double

**Files:** Modify `pitare/ui/media_detail_page.py`, `pitare/i18n.py` ; Test `tests/test_ui_anime_detail.py` (ou `test_ui_detail_library.py`)

- [ ] **Step 1: failing tests** :

```python
def test_media_kind_translated(...):  # "movie" -> "Film", "show" -> "Série"
    ... assert page.meta_label.text() contains "Film" and not "movie"
def test_status_translated(...):  # "FINISHED"/"Released" -> "Terminé"
def test_year_not_duplicated(...):  # meta "2008 · Film" sans chip année séparé, ou chip seul
```

- [ ] **Step 2: FAIL.**
- [ ] **Step 3:** clés i18n FR/EN : `"kind.movie": "Film"/"Movie"`, `"kind.show": "Série"/"TV show"`, `"kind.episode": "Épisode"/"Episode"`, `"status.FINISHED": "Terminé"/"Finished"`, `"status.RELEASING": "En cours"/"Ongoing"`, `"status.CANCELLED": "Annulé"/"Cancelled"`, `"status.NOT_YET_RELEASED": "À venir"/"Upcoming"` (mapping TMDB + AniList). Dans `media_detail_page.py` ligne ~507 : `meta_parts = [tr("kind." + kind) if kind in ("movie","show","episode") else str(...)]` ; statut chip : traduire via `tr("status." + status)` avec repli sur la valeur brute. Année : si un chip année existe déjà, ne pas remettre l'année dans la meta.
- [ ] **Step 4/5:** tests + commit — `fix(i18n): fiche détail — kind et statut traduits, année non dupliquée`

### Task 4: A4 — singulier/pluriel des chips (« 1 saison »)

**Files:** Modify `pitare/i18n.py`, `pitare/ui/media_detail_page.py` ; Test `tests/test_i18n.py` + test detail

- [ ] **Step 1: failing test** : `tr("detail.seasons_count", n=1)` → "1 saison" ; n=2 → "2 saisons". Implémenter via une fonction `tr_plural(key, n)` dans i18n qui choisit `key` vs `key_plural` selon n (FR : n>1 → pluriel ; EN idem). Clés : `"detail.seasons_count": "{n} saison"`, `"detail.seasons_count_plural": "{n} saisons"` (idem EN).
- [ ] **Step 2/3:** ajouter `tr_plural(key, n, **fmt)` dans `pitare/i18n.py` ; remplacer l'appel dans `media_detail_page.py` ligne ~525.
- [ ] **Step 4/5:** tests + commit — `fix(i18n): pluriel géré (1 saison / 2 saisons)`

### Task 5: A7/A8 — téléchargements : barre de progression + état traduit

**Files:** Modify `pitare/ui/downloads_view.py`, `pitare/i18n.py` ; Test `tests/test_ui_downloads_view.py`

- [ ] **Step 1: failing tests** :

```python
def test_progress_column_has_bar(app, view_with_one_torrent):
    cell = view.table.cellWidget(0, 1)
    assert isinstance(cell, QProgressBar) and cell.value() == 42

def test_state_translated(app, view_with_one_torrent):
    assert view.table.item(0, 5).text() == "Téléchargement"  # "downloading" traduit
```

- [ ] **Step 2: FAIL.**
- [ ] **Step 3:** dans la boucle de rendu, colonne 1 : `bar = QProgressBar(); bar.setRange(0, 100); bar.setValue(int(prog*100)); bar.setTextVisible(True); self.table.setCellWidget(row, 1, bar)` au lieu du texte. Colonne 5 : mapping i18n `"downloads.state.downloading": "Téléchargement"/"Downloading"`, `seeding`, `paused`, `finished`, `checking`, repli sur la valeur brute. Aligner la hauteur de ligne pour la barre (déjà 30px).
- [ ] **Step 4/5:** tests + commit — `feat(downloads): barre de progression visuelle + états traduits`

### Task 6: A9 — episode picker i18n

**Files:** Modify `pitare/ui/episode_dialog.py`, `pitare/i18n.py` ; Test `tests/test_episode_dialog.py`

- [ ] **Step 1: failing test** : `tr("episode.files", n=3)` → "3 fichiers vidéo dans ce torrent" ; `tr("episode.file_kind")` → "fichier vidéo". Remplacer les deux chaînes en dur (lignes 36 et 47).
- [ ] **Step 2/3/4/5:** clés FR/EN + test + commit — `fix(i18n): dialogue de choix de fichier (FR/EN)`

### Task 7: A10 — barre de filtres anime : champ année lisible

**Files:** Modify `pitare/ui/anime_tab.py`, `pitare/i18n.py` ; Test `tests/test_ui_anime_tab.py`

- [ ] **Step 1:** placeholder `"ex. 2024"` → `"2024"` (clé `anime.filter.year.placeholder` FR/EN), `setMaximumWidth(80)` → `setMaximumWidth(90)`.
- [ ] **Step 2/3:** test : `assert w.year_filter.placeholderText() == "2024" and w.year_filter.maximumWidth() >= 90` + commit — `fix(ui): champ année de l'onglet anime lisible`

### Task 8: A11 — providers : état vide de la liste custom

**Files:** Modify `pitare/ui/providers_dialog.py`, `pitare/i18n.py` ; Test `tests/test_ui_dialogs.py`

- [ ] **Step 1: failing test** : `ProvidersDialog(Settings()).findChild(QLabel, "customEmpty") is not None` quand `extra_providers` est vide, et le label a le texte i18n.
- [ ] **Step 2/3:** ajouter `self.custom_empty = QLabel(tr("providers.custom_empty"))` avec objectName, `setObjectName("subtitle")`, affiché si `not settings.extra_providers`, sous la `custom_list` ; le retirer quand un provider est ajouté (`_on_add_custom` → `self.custom_empty.setVisible(False)`). Clé FR « Aucun provider tiers ajouté. » / EN "No custom provider added.".
- [ ] **Step 4/5:** tests + commit — `fix(ui): état vide de la liste des providers custom`

### Task 9: A12 — catalogue : compteur de résultats non rogné

**Files:** Modify `pitare/ui/catalogue.py` ; Test `tests/test_ui_catalogue.py`

- [ ] **Step 1: failing test** : à largeur étroite (resize 900px), le `count_label` reste entièrement visible (`count_label.x() + count_label.width() <= w.width()`).
- [ ] **Step 2/3:** déplacer le `count_label` de la barre du haut vers la **ligne des filtres**, à droite (`bar.addStretch(1)` existe déjà — y déplacer le label), ou réduire : `self.count_label.setMinimumWidth(70)`. Choisir : le déplacer dans la 2e ligne à droite après le `addStretch`.
- [ ] **Step 4/5:** tests + commit — `fix(ui): compteur de résultats du catalogue toujours visible`

### Task 10: A13 — placeholders de cards : contraste du titre en thème clair

**Files:** Modify `pitare/ui/thumbnails.py` ; Test `tests/test_ui_thumbnails.py`

- [ ] **Step 1: failing test** : la partie basse du placeholder (là où le titre est peint) a un contraste ≥ 4.5:1 avec le blanc, même pour les teintes les plus claires (ex: #E8E8E8). Test : générer `placeholder_pixmap("X", base="#EEEEEE")` et mesurer la luminance du bas de l'image (échantillonner les pixels du bas) → contraste avec blanc ≥ 4.5.
- [ ] **Step 2/3:** dans `placeholder_pixmap`, renforcer le dégradé sombre en bas (ex: overlay noir alpha 0.55 → 0.65 sur les 40% bas) pour garantir le contraste du titre blanc quel que soit le fond.
- [ ] **Step 4/5:** tests + commit — `fix(ui): placeholders de cards — contraste du titre garanti (aussi en thème clair)`

---

## Ordre : 1 → 2 → 3 → 4 → 5 → 6 → 7 → 8 → 9 → 10. Suite complète à chaque commit.
Après Task 10 (UI modifiée) : `QT_QPA_FONTDIR=/c/Windows/Fonts py -3.12 scripts/capture_screenshots.py`.

## Self-review

- Couverture : A1→T2, A2→T1, A3/A5/A6→T3, A4→T4, A7/A8→T5, A9→T6, A10→T7, A11→T8, A12→T9, A13→T10. A14 = artefact de capture, rien à faire. ✔
- Pas de placeholder : code ou commande pour chaque étape. ✔
- Cohérence : `tr_plural`, `kind.*`, `status.*`, `downloads.state.*`, `episode.*`, `providers.custom_empty` — mêmes clés dans code et tests. ✔
