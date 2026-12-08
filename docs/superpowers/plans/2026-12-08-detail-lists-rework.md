# Rework fiches détail & listes — Plan d'implémentation

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking. Exécution en natif (pas de sous-agents, décision utilisateur).

**Goal:** Rendre la page détail (`MediaDetailPage`) non bloquante (la fiche s'affiche immédiatement, les saisons/streams chargent en arrière-plan), enrichir la fiche avec les infos disponibles (genres, cast, runtime, nb saisons/épisodes, statut), et remplacer les petites listes texte de saisons/épisodes par des lignes riches à grande zone cliquable — la table providers de la recherche servant de référence de qualité.

**Architecture:** Tout reste dans `pitare/ui/media_detail_page.py` + `pitare/ui/rows.py` (widgets de ligne réutilisables) + `theme.py` (QSS) + `i18n.py`. Le chargement reste en `QThread` (`_FetchWorker`), mais `show_media()` rend le header **avant** le fetch. Règles design appliquées (docs/DESIGN_SKILLS.md) : better-ui (rayons imbriqués, ombre vs bordure, alignement optique), better-interface (états vide/chargement/erreur explicites), pyqt-expert (séparation UI/logique, QSS premium), Qt officiel (Fusion). `tests/test_design_tokens.py` doit rester vert (AGENTS.md #7) ; captures à régénérer (AGENTS.md #8).

**Tech Stack:** PySide6 / QSS / pytest (`tests/test_ui_tabs.py`).

**Faits établis (ne pas re-deviner) :**
- Champs dispo côté daemon `GET /api/shows/{id}` / `movies/{id}` (vendor/elementum/api/json/api.gen.go `ShowDetails`/`MovieDetails`) : `title, original_title, overview, poster, backdrop, rating, year, genres[], cast[] (CastMember), episode_runtime, number_of_seasons, number_of_episodes, status, seasons[]`. Côté recherche, `TorrentResult.extra` contient déjà `year, rating, overview, poster, backdrop`.
- Bug visuel constaté (capture) : la liste des saisons est une `QListWidget` de petites lignes texte, tassée en bas de la fiche — zone de clic réduite.
- Blocage actuel : `show_media()` passe la vue globale en `"loading"`, ce qui masque bannière/poster/titre/synopsis pendant tout le fetch (~30 s pour les streams).

---

## Task 1: Fiche non bloquante — header immédiat, fetch en arrière-plan

**Files:**
- Modify: `pitare/ui/media_detail_page.py`
- Test: `tests/test_ui_tabs.py`

- [ ] **Step 1: `show_media()` rend le header tout de suite.** Au lieu de `self._set_view("loading")` global, appeler `self._set_view("media")` (la vue "media" existe déjà et rend bannière/poster/titre/meta/synopsis depuis le `TorrentResult`), puis lancer le fetch en arrière-plan avec la **zone liste seule** en chargement. Introduire un état de liste `self._list_state: "idle"|"loading"|"error"|"ready"` indépendant de `self._view` ; `_render()` affiche dans `list_area`/`streams_table` un placeholder de chargement (`tr("panel.loading")` centré) quand `list_state == "loading"`.

```python
def show_media(self, result: TorrentResult) -> None:
    self._stop_worker()
    self._stack = [("media", result)]
    self._intent = None
    self._set_view("media")          # header rendu immédiatement depuis result.extra
    self._set_list_state("loading")
    tmdb_id = int(result.extra.get("tmdb_id") or 0)
    ...
    if result.media_type in SHOW_TYPES:
        self._start_fetch("seasons", lambda: self.client.show(tmdb_id))
    else:
        self._start_fetch("streams", lambda: self.client.streams(tmdb_id, "movie"))
```

- [ ] **Step 2: `_on_fetch_done` ne masque plus le header** : poser `list_state = "ready"` et `set_view(view_name)` ; la vue "seasons"/"streams" garde le header (titre/meta du média) et ne remplit que la liste. Aujourd'hui `_render` pour "seasons" écrase `title_label` avec le titre de la série — garder le titre du média dans le header et mettre le nom de la saison dans le breadcrumb (déjà le cas).

- [ ] **Step 3: `_on_fetch_failed`** : `list_state = "error"`, le header reste visible, la zone liste montre l'erreur + bouton Réessayer (existant).

- [ ] **Step 4: Test** : `page.show_media(media)` avec un client dont la route streams met 1 s → immédiatement après l'appel, `page.view == "media"`, `page.title_label.text() == "The Matrix"`, `page._list_state == "loading"` ; après `wait_view(page, "streams")` → `list_state == "ready"`. Lancer `py -3.12 -m pytest tests/test_ui_tabs.py -q`.

- [ ] **Step 5: Commit** `git commit -m "fix(ui): fiche detail non bloquante — header immédiat, liste en chargement"`

## Task 2: Listes de saisons/épisodes en lignes riches (grande zone cliquable)

**Files:**
- Modify: `pitare/ui/media_detail_page.py`, `pitare/ui/rows.py`, `pitare/ui/theme.py`
- Test: `tests/test_ui_tabs.py`

- [ ] **Step 1: `rows.py` — généraliser `RowWidget`.** Vérifier l'API actuelle (`RowWidget(title, subtitle, meta, icon)`) et l'étendre si besoin avec `badge` optionnel. Ajouter un QSS pour les lignes riches : hauteur 64px, hover surface_2, sélection accent_soft + barre gauche accent (mêmes règles que `#sidebar::item` mais horizontales), rayon `md`.

- [ ] **Step 2: saisons/épisodes en `setItemWidget`.** Dans `_render` pour "seasons"/"episodes", remplacer `QListWidgetItem(label)` texte par :

```python
item = QListWidgetItem()
item.setSizeHint(QSize(0, 64))
item.setData(Qt.ItemDataRole.UserRole, season)
row = RowWidget(
    title=f"Saison {season.get('season_number')}",
    subtitle=str(season.get("name") or ""),
    meta=tr("detail.episode_count").format(count=season.get("episode_count", "?")),
    icon=placeholder_pixmap(f"S{season.get('season_number')}", QSize(44, 44)),
)
self.list_area.addItem(item)
self.list_area.setItemWidget(item, row)
```

 idem épisodes (`E01 — name`, meta = air date si dispo). `itemClicked`/`itemDoubleClicked` → `_on_item_clicked` (déjà câblé). La zone cliquable devient toute la ligne de 64px.

- [ ] **Step 3: la liste prend toute la largeur/hauteur disponible** — `self.list_area` a déjà stretch 1 dans `content_layout` ; s'assurer que le `QScrollArea` parent laisse la liste s'étendre (si la liste reste tassée, poser `self.list_area.setMinimumHeight(280)`).

- [ ] **Step 4: Test** : fiche série → `wait_view(page, "seasons")` → chaque item a un widget (`page.list_area.itemWidget(item)` non None) et `item.sizeHint().height() == 64`. `py -3.12 -m pytest tests/test_ui_tabs.py -q`.

- [ ] **Step 5: Commit** `git commit -m "feat(ui): saisons/episodes en lignes riches 64px (grande zone cliquable)"`

## Task 3: Fiche enrichie — chips meta, genres, cast, statut

**Files:**
- Modify: `pitare/ui/media_detail_page.py`, `pitare/ui/theme.py`, `pitare/i18n.py`
- Test: `tests/test_ui_tabs.py`, `tests/test_i18n.py`

- [ ] **Step 1: ligne de chips sous le titre.** Ajouter un `QHBoxLayout` `self.chips_row` entre `meta_label` et `overview_label` ; peuplé dans `_render` vue "media" depuis `result.extra` puis **enrichi** quand le payload `show`/movie details arrive (Task 1 : au `_on_fetch_done` de "seasons", merger `genres`, `cast`, `episode_runtime`, `number_of_seasons`, `status` du payload dans l'affichage du header). Chips = `QLabel` objectName `chip` (style existant) : `★ 8.2`, `2005`, `Science-Fiction`, `47 min/ép.`, `5 saisons`, `Terminée`.

```python
def _chip(self, text: str) -> QLabel:
    c = QLabel(text)
    c.setObjectName("chip")
    return c
```

- [ ] **Step 2: synopsis + casting.** `overview_label` existe ; ajouter `self.cast_label` (objectName `subtitle`) : `tr("detail.cast") + ", ".join(m.get("name") for m in cast[:6])` si `cast` dispo.

- [ ] **Step 3: clés i18n** (FR/EN) : `detail.cast`, `detail.episode_count` (`{count} épisodes`), `detail.seasons_count` (`{n} saisons`), `detail.min_per_ep` (`{n} min/ép.`), `detail.status`.

- [ ] **Step 4: Test** : payload show avec `genres=["Drama"], rating=8.2, number_of_seasons=5, cast=[{"name":"Actor One"}]` → après `wait_view(page,"seasons")` vérifier que les chips contiennent "Drama" et "★ 8.2" et que `cast_label` contient "Actor One". Étendre le test i18n (`test_all_ui_strings_are_translated`) avec les nouvelles clés. `py -3.12 -m pytest tests/test_ui_tabs.py tests/test_i18n.py -q`.

- [ ] **Step 5: Commit** `git commit -m "feat(ui): fiche enrichie — chips (note, annee, genres, saisons, statut), casting"`

## Task 4: Streams — reuse du style table + état de chargement propre

**Files:**
- Modify: `pitare/ui/media_detail_page.py`

- [ ] **Step 1:** la table streams (Task 5 du plan précédent) reste la référence ; juste afficher dans la zone liste le loader tant que `list_state == "loading"` (Task 1) au lieu du label global. Aucun changement de colonnes.

- [ ] **Step 2: Test** : `wait_view(page, "streams")` avec route lente → pendant le chargement `streams_table` vide + placeholder visible ; puis peuplée. `py -3.12 -m pytest tests/test_ui_tabs.py -q`.

- [ ] **Step 3: Commit** `git commit -m "fix(ui): chargement des streams dans la zone liste uniquement"`

## Task 5: Vérification globale

- [ ] `py -3.12 -m pytest -q --deselect tests/test_player_ipc.py` (suite complète ; les 4 test_player_ipc exclus sont préexistants)
- [ ] `py -3.12 -m pytest tests/test_design_tokens.py -q` (vert, AGENTS.md #7)
- [ ] `py -3.12 scripts/capture_screenshots.py` → `docs/screenshots/*.png` régénérées ; vérifier que le dernier run CI screenshots est au SHA courant (AGENTS.md #12)
- [ ] `python main.py` test manuel : recherche "Doctor Who" → fiche → la fiche s'affiche immédiatement, les saisons chargent en dessous → clic saison → épisodes en lignes riches → épisode → streams.
- [ ] Rebuild exe local (PyInstaller, cf. procédure en mémoire) pour test sur machine cible.

## Hors scope (volontairement)
- Grille de cartes pour les saisons (les lignes riches suffisent, la table providers reste la référence).
- Images des épisodes (le daemon renvoie `still` ? non vérifié — on ne l'affiche pas).
- Tri des épisodes (ordre TMDB suffit).
