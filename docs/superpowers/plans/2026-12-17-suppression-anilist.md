# Suppression d'AniList — plan d'implémentation

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Supprimer AniList de toute l'app (catalogue, recherche, bibliothèque, i18n, tests, captures) pour ne garder que TMDB via le daemon patché — sans aucun plantage sur les vieilles données (`work_key` en `anilist:<id>` encore présentes en local, gérées côté utilisateur).

**Architecture:** `pitare/anime.py` disparaît ; seul `anime_tmdb_params()` (constructeur de params `/api/{kind}/discover`) est sauvé et déplacé dans `pitare/daemon/client.py`. L'onglet Anime devient 100 % TMDB (listes discover + filtres discover) ; la section anime AniList de la recherche globale est supprimée (la recherche TMDB du daemon couvre déjà les anime). Côté bibliothèque, on cesse d'*écrire* `anilist:` mais on garde de *lire* les vieilles clés (parse tolérant) pour ne pas planter.

**Tech Stack:** Python 3.12 / PySide6, daemon Elementum patché (0004/0005/0006), pytest (runs chunkés en background), `scripts/capture_screenshots.py` (Qt offscreen).

**Contraintes actées (2026-12-17):**
- L'utilisateur gère la migration des bibliothèques existantes → le code doit seulement tolérer les `anilist:<id>` existants (lecture seule, jamais d'écriture).
- Perte acceptée : filtres AniList-only (format/statut/source/tag/durée/épisodes/adulte), tris TRENDING/Épisodes, recherche texte dans l'onglet Anime, listes Popular/Tendance/Saison/Top AniList.
- `settings.anime_tmdb_origins` (pool TMDB, patch 0006) est indépendant d'AniList → **conservé**.

---

## Task 0 — Déplacer `anime_tmdb_params` hors de `anime.py`

**Files:**
- Modify: `pitare/daemon/client.py`
- Modify: `tests/test_daemon_client.py`
- Delete (plus tard, Task 8): `pitare/anime.py`

- [ ] Copier dans `pitare/daemon/client.py` (près des méthodes `discover*`) : les constantes `ANIME_TMDB_GENRE = "16"`, `ANIME_TMDB_KEYWORD = "210024"` et la fonction `anime_tmdb_params(air_days=0, sort="popularity.desc", origins=None)` telles quelles (docstring incluse).
- [ ] Déplacer les 3 tests `test_anime_tmdb_params_*` de `tests/test_anime.py` vers `tests/test_daemon_client.py` en important depuis `pitare.daemon.client`.
- [ ] Vérifier : `py -3.12 -m pytest tests/test_daemon_client.py -k tmdb_params -q` (background chunké si long) → PASS.
- [ ] Commit : `refactor: anime_tmdb_params déménagé dans daemon.client`

## Task 1 — `pitare/ui/anime_tab.py` : onglet 100 % TMDB

**Files:**
- Modify: `pitare/ui/anime_tab.py`
- Modify: `tests/test_ui_anime_tab.py`

- [ ] Imports : supprimer `from ..anime import (...)` ; importer `anime_tmdb_params` depuis `..daemon.client`.
- [ ] `LISTS` : ne garder que les 4 entrées `"tmdb"` (`tmdb_recent` en index 0 = défaut, `tmdb_popular`, `tmdb_top`, `tmdb_movies`). Supprimer le commentaire "AniList et TMDB ne sont jamais mélangés".
- [ ] Supprimer : `SORTS` (garder `SORTS_TMDB` renommé `SORTS`), `FORMATS`, `STATUSES`, `SOURCES`, `_SEASON_BY_MONTH`, `_current_season()`, `_collect_filters()`, `_request_args()`, `_fetch_anilist_page()`, `browse_anime*`, `genre_collection`, `TmdbResolver` (`self.resolver`, cache `anime/tmdb_cache.json`), `_anilist_page`, branche AniList de `_render_page` (garder uniquement la branche `TorrentResult` TMDB).
- [ ] Conserver : `COUNTRIES`, `LANGUAGES`, `RATING_MIN`, `SORTS_TMDB`, le drawer de filtres (mais seulement : année, note, tri, genres, pays, langue), `_tmdb_collect_filters()`, `_tmdb_effective_request()`, `_tmdb_request()`, `_tmdb_page()`, pagination TMDB, `ensure_discover_caps()`.
- [ ] `search_edit` : supprimer le widget et `_on_search` (plus de recherche texte AniList dans l'onglet).
- [ ] Filtres supprimés du drawer : `format_filter`, `status_filter`, `source_filter`, `tag_filter` (+ `_filter_timer`, `_reset_tag`), `duration_filter`, `episodes_filter`, `adult_check`, `advanced_btn`/`advanced_panel` si plus rien dedans (country + language restent → garder le panneau avancé avec seulement pays/langue, ou les remonter dans la colonne principale — au choix, mais un seul endroit).
- [ ] `_update_source_ui` / `_tmdb_on_widgets` / `_tmdb_off_widgets` : simplifier (plus de double source) — tous les filtres TMDB actifs, langue active.
- [ ] `_apply_tmdb_availability` : plus de fallback vers une liste AniList. Si `not self._tmdb_discover` après caps → griser les entrées TMDB (elles le sont toutes) et afficher l'état erreur `anime.tmdb.unavailable` + bouton retry. Supprimer `_list_fallback_active`, `_first_enabled_list_index`, `_repopulate_sort` (une seule liste de sorts).
- [ ] `_on_list_changed` : garder seulement la synchro du tri preset TMDB + `_start_genres()` (qui ne fait plus que `client.genres(kind)`) + `reload()`.
- [ ] `_update_chips` : garder uniquement la branche TMDB.
- [ ] `reload()` / `_next_page()` : ne garder que la branche TMDB.
- [ ] Docstring du module : "Onglet Anime : catalogue TMDB (discover) en grille de cards."
- [ ] Réécrire `tests/test_ui_anime_tab.py` : supprimer tous les tests AniList (browse_anime fakes, filtres format/statut/tag/épisodes, tris AniList, saison courante) ; garder/adapter les tests TMDB (listes discover, filtres année/note/genre/pays/langue, pagination, caps daemon ancien → état erreur sans plantage). Les fakes monkeypatchent `client.discover_page` / `client.discover_params` / `client.genres`, plus `anime_tmdb_params` si besoin.
- [ ] Vérifier : `py -3.12 -m pytest tests/test_ui_anime_tab.py -q` (background chunké) → PASS.
- [ ] Commit : `feat(anime): onglet anime 100% TMDB, AniList supprimé`

## Task 2 — `pitare/ui/search_tab.py` : supprimer la section anime AniList

**Files:**
- Modify: `pitare/ui/search_tab.py`
- Modify: tests qui monkeypatchent `search_anime` (`test_ui_search_local.py`, `test_ui_search_sections.py`, `test_ui_search_raw_grid.py`, `test_ui_tabs.py`)

- [ ] Supprimer : `from ..anime import TmdbResolver, anime_to_result, search_anime`, `ANIME_PAGE_SIZE`, `self.resolver`, `self.anime_results`, `self._anime_thumb_items`, `sec_anime`/`sec_anime_header`/`anime_grid`/`_make_section("search.section.anime", ...)`, `_fetch_anime`, `_on_anime_done`, `_on_open_anime`, `_anime_chip`, `self._spawn("anime", ...)` dans la recherche, les références dans `_has_results`, `_render`/`_summary` (`search.section.anime`, `search.summary.anime`), la map `"anime": self.anime_grid` (~lignes 1328/1352), et les chips home `home.chip.anime_pop` / `home.query.anime_pop` si elles passent par AniList (vérifier la requête derrière `home.query.anime_pop` — si c'est `search_anime`/`browse_anime`, supprimer le chip ; si c'est un discover TMDB, garder).
- [ ] Docstring du module : retirer la mention AniList.
- [ ] Nettoyer les monkeypatch `st.search_anime` / `at.genre_collection` dans les tests listés.
- [ ] Vérifier : `py -3.12 -m pytest tests/test_ui_search_local.py tests/test_ui_search_sections.py tests/test_ui_search_raw_grid.py tests/test_ui_tabs.py -q` → PASS.
- [ ] Commit : `feat(search): suppression de la section anime AniList de la recherche`

## Task 3 — `pitare/library.py` : plus d'écriture anilist, lecture tolérante

**Files:**
- Modify: `pitare/library.py`
- Modify: `tests/test_library.py`

- [ ] `parse_work_key` : **garder** la branche `"anilist:<id>" -> ("anime", 0, id)` (lecture seule des vieilles données — ne plante pas). Le 3e élément du tuple reste pour compatibilité d'appel, mais aucun writer ne l'utilise plus. Alternative retenue : garder tel quel, documenter "branche legacy lecture seule".
- [ ] `make_media_key(media_type, tmdb_id, anilist_id=0)` : supprimer le paramètre `anilist_id` et la branche `anilist:` → signature `make_media_key(media_type, tmdb_id)`. Mettre à jour les appelants.
- [ ] `work_key_of` : supprimer la logique "AniList prioritaire" ; pour kind `anime` (normalisé en `tv` par les alias — vérifier `MEDIA_TYPE_ALIASES`) : `tmdb:tv:<id>` si tmdb_id, sinon `local:<uri>`.
- [ ] `has_media_identity` : ne plus lire `anilist_id` ; garder `tmdb_id` + `work_key` non `local:` (une vieille clé `anilist:…` reste considérée comme identifiée → ouvre la fiche, ne plante pas).
- [ ] `set_tmdb_id` : garder (persisté côté TMDB) mais corriger la docstring (plus de "anime AniList -> TMDB").
- [ ] `record_play` : la boucle `for meta in ("title", "poster", "overview", "kind", "tmdb_id", "anilist_id")` — retirer `"anilist_id"` de la liste d'écriture (les vieux entries en entrée sont lus toléramment par les vues, c'est OK).
- [ ] Tests `tests/test_library.py` : supprimer les tests d'écriture `anilist:` ; garder un test de **tolérance** : `parse_work_key("anilist:123") == ("anime", 0, 123)` et `has_media_identity({"extra": {"work_key": "anilist:123"}}) is True`.
- [ ] Vérifier : `py -3.12 -m pytest tests/test_library.py -q` → PASS.
- [ ] Commit : `refactor(library): clés anilist en lecture seule, plus d'écriture`

## Task 4 — Vues : `main_window.py`, `media_detail_page.py`, `library_view.py`

**Files:**
- Modify: `pitare/ui/main_window.py`
- Modify: `pitare/ui/media_detail_page.py`
- Modify: `pitare/ui/library_view.py`
- Modify: `tests/test_ui_detail_library.py`, `tests/test_ui_library_view.py`, `tests/test_ui_media_detail.py`, `tests/test_ui_anime_detail.py`

- [ ] `main_window._open_work_detail` (~518-540) : garder le parse tolérant de `anilist:` via `parse_work_key`, mais ne plus écrire `"anilist_id"` dans le `extra` du `TorrentResult` reconstruit ; `kind` : `normalize_media_type(work.get("kind") or key_kind or ("tv" si work a un tmdb_id ou clé tmdb, "movie" sinon))` — une vieille œuvre `anilist:<id>` sans tmdb_id devient `kind="tv"` (c'est une série) mais sans id : la fiche s'ouvre, les boutons bibliothèque sont désactivés (pas de plantage).
- [ ] `main_window._play_entry` (~807) : retirer `"anilist_id"` de la liste de clés copiées dans `extra`.
- [ ] `main_window._toggle_favorite` / `_toggle_tracking` (~869/879) : retirer le kwarg `anilist_id=`.
- [ ] `main_window` ~1137-1138 (`record_play` extra) : retirer le bloc `if ce.get("anilist_id")`.
- [ ] `main_window._play_next_episode` (~1187) : supprimer le fallback `resolve_by_title` (qui utilisait `self.anime_tab.resolver`) ; si `tmdb_id == 0` → retourner `({"error": "no_tmdb"}, None)` directement (déjà géré, pas de plantage).
- [ ] `media_detail_page.py:962-964` : condition devient `if not result.uri and not tmdb_id:` (supprimer `anilist_id`).
- [ ] `library_view._history_entry` (~202-240) : garder la **lecture** tolérante de `anilist_id` depuis les vieux entrées (pour ne pas perdre l'affichage), mais `kind` par défaut : `anilist_id and not tmdb_id` → `"tv"` au lieu de `"anime"` (plus de type "anime" nulle part) ; supprimer l'écriture de `"anilist_id"` dans le dict retourné (~235) et dans ~426/457 garder la lecture seule si encore référencée, sinon nettoyer.
- [ ] Tests : adapter/supprimer les tests qui assert `anilist_id` en écriture ; garder un test de tolérance (vieux entry avec `work_key="anilist:5"` → `_history_entry` ne plante pas, kind `"tv"`).
- [ ] Vérifier : `py -3.12 -m pytest tests/test_ui_detail_library.py tests/test_ui_library_view.py tests/test_ui_media_detail.py tests/test_ui_anime_detail.py -q` → PASS.
- [ ] Commit : `refactor(ui): anilist_id retiré des vues, tolérance lecture seule`

## Task 5 — `episode_queries.py` + `thumbnails.py`

**Files:**
- Modify: `pitare/episode_queries.py`
- Modify: `pitare/ui/thumbnails.py`
- Modify: `tests/test_episode_queries.py`, `tests/test_ui_thumbnails.py`

- [ ] `episode_queries._ALT_TITLE_KEYS` : `("original_title", "original_name")` (TMDB) — retirer `title_english`/`title_native` (n'existent plus côté producteur). Docstring : "extra TMDB".
- [ ] `thumbnails._THUMB_HOST_SUFFIXES` : `()` — supprimer `.anilist.co` ; comment : hotes TMDB uniquement. (`_THUMB_HOSTS` inchangé.)
- [ ] `thumbnails.card_meta` docstring : supprimer la mention AniList. **Garder** la normalisation `note > 10 → /10` (tolérance : vieux entries bibliothèque avec `vote_average` sur /100 ne doivent pas afficher ★82).
- [ ] Tests : `test_ui_thumbnails.py` — retirer les cas `.anilist.co` (ou les passer en "refusé") ; `test_episode_queries.py` — retirer les cas title_english/title_native.
- [ ] Vérifier : `py -3.12 -m pytest tests/test_episode_queries.py tests/test_ui_thumbnails.py -q` → PASS.
- [ ] Commit : `refactor: plus de références AniList dans episode_queries/thumbnails`

## Task 6 — i18n (`pitare/i18n.py`, fr + en)

**Files:**
- Modify: `pitare/i18n.py`
- Modify: `tests/test_i18n.py` (si des clés supprimées y sont référencées)

- [ ] Supprimer des deux langues (fr ~47-101, en ~535-580) : `anime.list.popular`, `anime.list.trending`, `anime.list.season`, `anime.list.top`, `anime.error` (remplacer par `anime.error` → "Erreur : {exc}" générique, gardée pour le worker TMDB), `anime.search.placeholder`, `anime.filter.format`, `anime.filter.status`, `anime.filter.source`, `anime.filter.tag`, `anime.filter.tag.placeholder`, `anime.filter.duration`, `anime.filter.episodes`, `anime.filter.adult`, `anime.sort.trending`, `anime.sort.episodes`, `anime.tmdb.search.unavailable` (plus de search_edit), `anime.no_tmdb` (si plus utilisé — vérifier `media_detail_page`).
- [ ] Garder : `anime.list.tmdb_*`, `anime.tmdb.unavailable`, `anime.loading`, `anime.count`, `anime.filter.all/year/rating/sort/genre/genre.mode.*/country/language*`, `anime.sort.popularity/score/start/title/votes/last_air`, `anime.filter.advanced` (si panneau gardé).
- [ ] Parité fr/en : les deux dictionnaires doivent avoir exactement les mêmes clés (test de parité si existant, sinon `py -3.12 -c` rapide comparant `set(fr)==set(en)`).
- [ ] Commit : `i18n: clés AniList supprimées (fr+en)`

## Task 7 — Tests restants

**Files:**
- Delete: `tests/test_anime.py` (après Task 0, seuls les tests `anime_tmdb_params` en partaient)
- Modify: `tests/test_ui_tabs.py`, `tests/test_ui_command_palette.py`, `tests/test_ui_daemon_menu.py`, `tests/test_ui_shortcuts.py`, `tests/test_ui_filter_layout.py` — supprimer les monkeypatch `genre_collection` / `browse_anime*` / `search_anime` et les tests spécifiques AniList.
- [ ] `tests/test_ui_filter_layout.py` ~212-293 : réécrire le scénario "daemon ancien" → l'onglet affiche l'état erreur TMDB (pas de fallback AniList).
- [ ] Vérifier : run chunké en background (~6 groupes, logs dans `C:\Users\hz230\.vibe\tmp\*.log`) : `py -3.12 -m pytest tests/ -q` jamais en run full foreground (watchdog).
- [ ] Commit : `test: nettoyage des tests AniList`

## Task 8 — Supprimer `pitare/anime.py` + `scripts/capture_screenshots.py` + docs

**Files:**
- Delete: `pitare/anime.py`
- Modify: `scripts/capture_screenshots.py`
- Modify: `README.md`, `CHANGELOG.md`

- [ ] `git rm pitare/anime.py` (après Tasks 0-5, plus aucun import).
- [ ] `scripts/capture_screenshots.py` (~227-240) : remplacer les stubs AniList (`AnimeEntry`, `browse_anime`, `genre_collection`, `search_anime`) par un stub de `ElementumClient.discover_page`/`discover_params`/`genres` retournant des `TorrentResult` TMDB factices pour l'onglet anime et la recherche.
- [ ] README.md : retirer la mention AniList (source du catalogue anime → TMDB).
- [ ] CHANGELOG.md : entrée "BREAKING: AniList supprimé, catalogue anime 100 % TMDB".
- [ ] Ne PAS toucher `docs/AUDIT-*.md`, `docs/STEPUP-UI.md`, `docs/superpowers/**` (historique) ni `vendor/`.
- [ ] Régénérer les captures : `QT_QPA_PLATFORM=offscreen QT_QPA_FONTDIR=/c/Windows/Fonts py -3.12 scripts/capture_screenshots.py` puis commit des PNG.
- [ ] Commit : `chore: suppression du module anime.py, stubs captures TMDB, README/CHANGELOG`

## Task 9 — Vérification globale

- [ ] `grep -rni "anilist" pitare/ tests/ scripts/ --include="*.py"` → 0 hit (hors `__pycache__`) ; les seules occurrences restantes acceptées : `library.py` (branche legacy `parse_work_key`, commentée "lecture seule") et CHANGELOG/docs historiques.
- [ ] Run pytest complet chunké en background (~6 groupes) → tous PASS.
- [ ] Parité i18n fr/en → OK. `tests/test_design_tokens.py` → PASS (inchangé mais rejoué).
- [ ] Smoke UI : lancer l'app offscreen via les captures (déjà fait Task 8) ; onglet Anime affiche les listes TMDB, changement de liste/filtre/pagination sans erreur ; recherche globale sans section anime ; bibliothèque avec une vieille entrée `anilist:5` → s'ouvre sans plantage.
- [ ] Commit final : `feat!: suppression d'AniList (catalogue anime 100 % TMDB)`

---

## Hors scope (géré par l'utilisateur)

- Migration des `work_key` `anilist:<id>` existants dans `library.json` vers `tmdb:tv:<id>` (le cache `anime/tmdb_cache.json` peut servir de source de mapping avant d'être supprimé).
- Suppression du fichier cache `anime/tmdb_cache.json` après migration.
