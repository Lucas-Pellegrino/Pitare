# Design — Listes par défaut « sorties récentes » + skeletons de chargement

Date : 2026-12-17
Statut : approuvé par l'utilisateur (design présenté et validé, « go »)

## Objectif

1. La liste par défaut de chaque onglet (Films, Séries, Animés) devient la liste
   des **sorties récentes** :
   - Films -> TMDB `now_playing` (en salle / sortis très récemment)
   - Séries -> TMDB `on_the_air` (en cours de diffusion)
   - Animés -> TMDB `anime.list.tmdb_recent` (épisodes diffusés dans les 30
     derniers jours, tri `last_air_date.desc`) — entrée préexistante.
2. Un **loader visuel** (skeletons shimmer) est affiché tant que la liste n'est
   pas chargée.

## Décisions utilisateur (2026-12-17)

- Films : `now_playing` (pas `upcoming`).
- Le combobox est **réordonné** : la liste par défaut est la 1ʳᵉ entrée du menu
  (pas seulement la sélection par défaut, ordre intact).
- Loader = **skeletons shimmer dans la zone de grille** (pattern existant de
  l'onglet Recherche), pas seulement le texte « Chargement… ».

## Portée des changements

### 1. `pitare/ui/catalogue.py` — `LISTS_BY_KIND`

Réordonner (l'index 0 = défaut du combobox) :

- `"movies"` : `now_playing` en 1ʳᵉ position, puis `popular`, `trending`,
  `top_rated`, `upcoming`, `trakt:trending`, `trakt:anticipated`, `by_genre`
  (ordre relatif des autres conservé).
- `"shows"` : `on_the_air` en 1ʳᵉ position, puis `popular`, `trending`,
  `top_rated`, `trakt:trending`, `trakt:watched`, `by_genre`.

Aucune clé i18n nouvelle : `catalog.list.movies.now_playing` et
`catalog.list.shows.on_the_air` existent déjà.

### 2. `pitare/ui/anime_tab.py` — `LISTS`

`anime.list.tmdb_recent` (source `tmdb`, preset
`{"kind": "shows", "params": {"air_days": 30, "sort": "last_air_date.desc"}}`)
passe en 1ʳᵉ position ; le reste de la liste garde son ordre relatif.

Note : la source tmdb de l'onglet animés dépend des caps du daemon
(`_tmdb_discover`, `_tmdb_last_air`) ; `_apply_tmdb_availability()` désactive
les entrées tmdb indisponibles. Si `tmdb_recent` est indisponible (vieux
daemon), la sélection par défaut reste l'index 0 désactivé — comportement à
vérifier : si l'entrée 0 est désactivée, Qt sélectionne quand même l'index 0.
Le code existant gère déjà ce cas pour les autres entrées tmdb (elles sont en
mind de liste aujourd'hui) ; à tester avec le daemon patché (tmdb_recent
restera actif).

### 3. Loader skeletons — les deux onglets

Réutilisation de `pitare/ui/skeleton.py` (`skeleton_row`, `ShimmerCard`) déjà
utilisé par `search_tab.py`.

- **Catalogue** (`catalogue.py`) : `self.stack` (QStackedWidget) contient
  aujourd'hui une seule page `left` (grille + pagination). Ajouter une 2ᵉ page
  `skeletons` (2 rangées de `skeleton_row`). Au lancement d'un chargement
  `first=True` (la grille est déjà vidée, m17) -> `stack.setCurrentWidget(page
  skeletons)` ; à réception de la 1ʳᵉ page (`_on_server_page`) ou en erreur
  (`_on_list_failed`) -> retour sur `left`. Le texte « Chargement… » du
  `count_label` est conservé.
- **Animés** (`anime_tab.py`) : pas de stack ; insérer le widget skeletons dans
  le layout principal à côté de la grille, visible seulement quand
  `chargement en cours AND grille vide`, caché à réception/erreur.
- Les skeletons s'affichent au 1ᵉʳ chargement de l'onglet **et** à chaque
  changement de liste (la grille est vidée à chaque `reload`) — « tant que ce
  n'est pas chargé ».

## Hors scope

- Pas de nouvelle clé i18n (fr/en) — toutes les clés existent.
- Pas de changement de l'API client ni du daemon.
- Pas de changement de la pagination ni des filtres.

## Vérification prévue

- Tests existants des onglets catalogue/anime (lancement chunké en background,
  logs dans `C:\Users\hz230\.vibe\tmp\*.log`) + `tests/test_design_tokens.py`.
- Capture d'écran offscreen après modif de `pitare/ui/**` :
  `QT_QPA_PLATFORM=offscreen QT_QPA_FONTDIR=/c/Windows/Fonts py -3.12 scripts/capture_screenshots.py`
  puis commit des captures régénérées.
- Vérification manuelle du code : ordre des listes, visibilité des skeletons
  (visible au chargement, caché à réception/erreur).
