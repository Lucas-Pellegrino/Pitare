# Source TMDB pour l'onglet Animés — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Ajouter des listes d'animés alimentées par TMDB (`with_genres=16&with_keywords=210024`) dans l'onglet Animés, en complément d'AniList (jamais mélangées : une entrée de liste = une source unique), dont une liste « sorties récentes » via `air_date.gte`, avec patch daemon 0004 et fallback propre si le daemon est trop ancien.

**Architecture:** Patch Go `0004-api-discover-keywords-airdate.patch` (forward `with_keywords`/`without_keywords` + `air_date.*` + `date.*` en YYYY-MM-DD, plus endpoint `GET /api/discover/params` qui sert de capability marker pour `ensure_daemon.py` ET de détection côté client) → build 100 % CI (`ensure_daemon.py --sync`) → client Python (`discover_params()`, `anime_tmdb_params()`) → UI `anime_tab.py` (entrées « TMDB · … » dans la combo, filtres AniList grisés en source TMDB, cards = `TorrentResult` TMDB directs → fiche détail standard) → tests → captures → rebuild exe.

**Tech Stack:** Go (daemon Elementum, patch uniquement — jamais compilé en local), Python 3.12 / PySide6 (app), pytest (tests chunkés en background), GitHub Actions (`build-packages.yml`, ~20 min), `gh` CLI.

Spec de référence : `docs/superpowers/specs/2026-12-13-anime-tmdb-source-design.md` (validée, option A1).

Faits mesurés 2026-12-13 (API TMDB live) : `keyword/210024` = « anime » ; `discover/tv?with_genres=16&with_keywords=210024` → 4444 séries 100 % ja ; `air_date.gte/lte` filtre sur le dernier épisode diffusé (91 animes/7 j) ; `sort_by=last_air_date.desc` est ignoré par TMDB (ne pas le whitelister).

---

## Task 1 — [FAIT] (patch 0004 commit bebb759, artefact CI run 49108022027 pullé, vérif live OK) — Patch daemon `0004-api-discover-keywords-airdate.patch`

**Files:**
- Create: `patches/elementum/0004-api-discover-keywords-airdate.patch`
- (Le patch modifie `api/json/discover.go`, `api/json/discover_test.go`, et le fichier de routes où 0003 a ajouté `group.GET("/movies/discover", ...)` — voir §Lignes 443-446 du patch 0003.)

Le patch 0004 est cumulatif (s'applique après 0003, ordre alphabétique). Contenu exact :

```diff
diff --git a/api/json/discover.go b/api/json/discover.go
@@
 import (
 	"net/http"
 	"regexp"
 	"strconv"
+	"strings"
@@
 var discoverYearRe = regexp.MustCompile(`^\d{4}$`)
+var discoverDateRe = regexp.MustCompile(`^\d{4}-\d{2}-\d{2}$`)
+var discoverKeywordsRe = regexp.MustCompile(`^[\d|,]+$`)
@@
 func discoverParams(c *gin.Context, mediaType string) (napping.Params, *failure) {
 	dateField, titleField := "primary_release_date", "title"
 	if mediaType == "shows" {
 		dateField, titleField = "first_air_date", "name"
 	}
 	p := napping.Params{}
-	keys := []string{"with_genres", "with_original_language", "with_origin_country", "vote_average.gte", "vote_count.gte"}
+	keys := []string{"with_genres", "with_original_language", "with_origin_country",
+		"with_keywords", "without_keywords", "vote_average.gte", "vote_count.gte"}
 	if mediaType == "movies" {
 		keys = append(keys, "with_cast")
 	}
 	for _, k := range keys {
-		if v := c.Query(k); v != "" {
+		v := c.Query(k)
+		if v == "" {
+			continue
+		}
+		if (k == "with_keywords" || k == "without_keywords") && !discoverKeywordsRe.MatchString(v) {
+			return nil, bad(k + " must be keyword ids (digits, comma=AND, pipe=OR)")
+		}
+		{
 			p[k] = v
 		}
 	}
 	for _, k := range []string{"date.gte", "date.lte"} {
 		v := c.Query(k)
 		if v == "" {
 			continue
 		}
-		if !discoverYearRe.MatchString(v) || v < "1870" || v > "2100" {
-			return nil, bad(k + " must be a year between 1870 and 2100")
-		}
-		if k == "date.gte" {
-			p[dateField+".gte"] = v + "-01-01"
-		} else {
-			p[dateField+".lte"] = v + "-12-31"
+		switch {
+		case discoverYearRe.MatchString(v):
+			if v < "1870" || v > "2100" {
+				return nil, bad(k + " must be a year between 1870 and 2100")
+			}
+			if k == "date.gte" {
+				p[dateField+".gte"] = v + "-01-01"
+			} else {
+				p[dateField+".lte"] = v + "-12-31"
+			}
+		case discoverDateRe.MatchString(v):
+			p[dateField+"."+strings.TrimPrefix(k, "date.")] = v
+		default:
+			return nil, bad(k + " must be a year (YYYY) or a date (YYYY-MM-DD)")
 		}
 	}
+	if mediaType == "shows" {
+		// air_date.gte/lte : filtre sur la date du dernier épisode diffusé (last_air_date)
+		for _, k := range []string{"air_date.gte", "air_date.lte"} {
+			v := c.Query(k)
+			if v == "" {
+				continue
+			}
+			if !discoverDateRe.MatchString(v) {
+				return nil, bad(k + " must be a date (YYYY-MM-DD)")
+			}
+			p[k] = v
+		}
+	}
@@
 func (Server) DiscoverShows(c *gin.Context) {
 	discover(c, "shows", func(p napping.Params, lang string, page, limit int) ([]MediaItem, int) {
 		shows, total := tmdb.DiscoverShows(p, lang, page, limit, tmdb.Lite)
 		return showItems(shows), total
 	})
 }
+
+// discoverSupportedParams : query params acceptés par /api/{movies|shows}/discover.
+func discoverSupportedParams(mediaType string) []string {
+	keys := []string{"with_genres", "with_original_language", "with_origin_country",
+		"with_keywords", "without_keywords", "vote_average.gte", "vote_count.gte",
+		"date.gte", "date.lte", "sort_by", "page", "limit", "lang"}
+	if mediaType == "movies" {
+		return append(keys, "with_cast")
+	}
+	return append(keys, "air_date.gte", "air_date.lte")
+}
+
+// DiscoverParams : GET /api/discover/params (Pitare patch 0004) — capacités discover du
+// daemon, pour que le client détecte un daemon trop ancien (with_keywords absent).
+func (Server) DiscoverParams(c *gin.Context) {
+	c.JSON(http.StatusOK, gin.H{"movies": discoverSupportedParams("movies"), "shows": discoverSupportedParams("shows")})
+}
diff --git a/api/json/<routes>.go b/api/json/<routes>.go
@@
 	group.GET("/movies/discover", Server{}.DiscoverMovies)
 	group.GET("/shows/discover", Server{}.DiscoverShows)
+	group.GET("/discover/params", Server{}.DiscoverParams)
diff --git a/api/json/discover_test.go b/api/json/discover_test.go
@@ tests :
+func TestDiscoverKeywords(t *testing.T) {
+	p, f := discoverParams(discoverContext("with_genres=16&with_keywords=210024"), "shows")
+	if f != nil || p["with_keywords"] != "210024" {
+		t.Errorf("with_keywords = %v (fail %v)", p["with_keywords"], f)
+	}
+	if _, f := discoverParams(discoverContext("with_keywords=abc;DROP"), "shows"); f == nil {
+		t.Error("with_keywords invalide doit échouer 400 avant tout appel upstream")
+	}
+}
+func TestDiscoverAirDate(t *testing.T) {
+	p, f := discoverParams(discoverContext("air_date.gte=2026-12-06&air_date.lte=2026-12-13"), "shows")
+	if f != nil || p["air_date.gte"] != "2026-12-06" || p["air_date.lte"] != "2026-12-13" {
+		t.Errorf("air_date = %v (fail %v)", p, f)
+	}
+	if _, f := discoverParams(discoverContext("air_date.gte=6/12/2026"), "shows"); f == nil {
+		t.Error("air_date mal formée doit échouer 400")
+	}
+	// movies : air_date ignoré (pas de last_air_date côté film), comme with_cast côté shows
+	p, _ = discoverParams(discoverContext("air_date.gte=2026-12-06"), "movies")
+	if _, ok := p["air_date.gte"]; ok {
+		t.Errorf("air_date ne doit pas être forwardé sur movies: %v", p)
+	}
+}
+func TestDiscoverDateFull(t *testing.T) {
+	p, f := discoverParams(discoverContext("date.gte=2020-05-01&date.lte=2021"), "movies")
+	if f != nil || p["primary_release_date.gte"] != "2020-05-01" || p["primary_release_date.lte"] != "2021-12-31" {
+		t.Errorf("date mixte = %v (fail %v)", p, f)
+	}
+}
+func TestDiscoverParamsEndpoint(t *testing.T) {
+	r := discoverEngine()
+	r.GET("/discover/params", Server{}.DiscoverParams)
+	w := httptest.NewRecorder()
+	req := httptest.NewRequest(http.MethodGet, "/api/discover/params", nil)
+	r.ServeHTTP(w, req)
+	if w.Code != http.StatusOK {
+		t.Fatalf("status = %d", w.Code)
+	}
+	var body map[string][]string
+	json.Unmarshal(w.Body.Bytes(), &body)
+	found := false
+	for _, s := range body["shows"] {
+		if s == "with_keywords" {
+			found = true
+		}
+	}
+	if !found {
+		t.Errorf("with_keywords absent de /api/discover/params shows: %v", body)
+	}
+}
```

**Steps:**
- [ ] Rédiger le patch 0004 exactement comme ci-dessus (le contexte `@@` est indicatif : écrire un vrai diff avec `git diff` après avoir appliqué 0003 sur une copie, ou écrire le patch à la main puis valider).
- [ ] Valider l'application : copier `vendor/elementum` dans un tmp, `git apply --check --directory=<tmp>/vendor/elementum patches/elementum/0004-*.patch` (0003 d'abord) → OK. Ne JAMAIS modifier `vendor/elementum` dans le repo.
- [ ] Vérifier que `patch_markers()` d'`ensure_daemon.py` voit la nouvelle route : `py -3.12 -c "import sys; sys.path.insert(0,'scripts'); import ensure_daemon as e; print(e.patch_markers())"` doit contenir `discover/params`.
- [ ] Commit + push (branche main) : `git add patches/elementum/0004-* && git commit -m "feat(daemon): patch 0004 — discover with_keywords/air_date + GET /api/discover/params" ... && git push`.
- [ ] Lancer le build CI en background : `nohup py -3.12 scripts/ensure_daemon.py --sync > C:\Users\hz230\.vibe\tmp\sync0004.log 2>&1 &` (branche pushée requise ; attend le run ~20 min, pull l'artefact). Verdict attendu dans le log : `OK: ... pullé de la CI et patché` et `discover/params` dans les markers.
- [ ] Vérif live (daemon local, voir Task 0 ci-dessous) : `curl "http://127.0.0.1:65220/api/discover/params"` → `with_keywords` présent ; `curl "http://127.0.0.1:65220/api/shows/discover?with_genres=16&with_keywords=210024&limit=5&lang=fr-FR"` → résultats 100 % ja (Doraemon…) et DIFFÉRENTS de `with_genres=16` seul (Simpsons…). Preuve que le forward marche.

## Task 0 [FAIT] (prérequis, 2 min) — Lancer/arrêter le daemon local pour les vérifs curl

Script de probe déjà écrit et validé : `C:\Users\hz230\.vibe\tmp\probe_daemon.py` (génère le settings via `DaemonManager._ensure_settings_file`, lance `build/bin/elementum.exe`, sonde, tue par PID). Le relancer après le re-pull du Task 1.

## Task 2 — [FAIT] (fe190c8, 97 tests OK) — Client Python : `discover_params()` + `anime_tmdb_params()` + tests

**Files:**
- Modify: `pitare/daemon/client.py` (ajouter méthode après `discover_page`, ~ligne 571)
- Modify: `pitare/anime.py` (constantes + helper, en haut du fichier)
- Test: `tests/test_daemon_client.py`, `tests/test_anime.py`

**Steps (TDD):**
- [ ] Test d'abord dans `tests/test_daemon_client.py` : fake `_get` qui répond `{"shows": ["with_keywords", ...], "movies": [...]}` → `client.discover_params()` retourne le dict ; fake qui lève `DaemonError(status=404)` → retourne `{}` ; autre erreur → relancée.
- [ ] Test dans `tests/test_anime.py` : `anime_tmdb_params()` → `{"with_genres": "16", "with_keywords": "210024", "sort_by": "popularity.desc"}` ; `anime_tmdb_params(air_days=30, min_votes=5)` → contient `air_date.gte` = today-30 au format YYYY-MM-DD et `air_date.lte` = today, `vote_count.gte="5"`.
- [ ] Run : `nohup py -3.12 -m pytest tests/test_daemon_client.py tests/test_anime.py -q > C:\Users\hz230\.vibe\tmp\t2.log 2>&1 &` → lire le verdict (fail attendu avant implémentation).
- [ ] Implémentation client.py :
```python
    def discover_params(self) -> dict:
        """GET /api/discover/params (patch daemon 0004) : {"movies": [...], "shows": [...]}
        des query params supportés par /api/{movies|shows}/discover. Daemon sans le patch
        -> 404 -> {} (le client traite alors with_keywords comme non supporté)."""
        try:
            data = self._get("api/discover/params", timeout=10.0)
        except DaemonError as exc:
            if getattr(exc, "status", None) == 404:
                return {}
            raise
        return data if isinstance(data, dict) else {}
```
- [ ] Implémentation anime.py (ajouter `import datetime` en haut si absent) :
```python
ANIME_TMDB_GENRE = "16"        # TMDB genre Animation
ANIME_TMDB_KEYWORD = "210024"  # TMDB keyword "anime" (mesuré 2026-12-13 : 4444 séries 100% ja)


def anime_tmdb_params(air_days: int = 0, sort: str = "popularity.desc", min_votes: int = 0) -> dict:
    """Params /api/{movies,shows}/discover pour isoler les animés TMDB. Nécessite le patch
    daemon 0004 (with_keywords) : un daemon plus ancien l'ignore silencieusement."""
    params = {"with_genres": ANIME_TMDB_GENRE, "with_keywords": ANIME_TMDB_KEYWORD, "sort_by": sort}
    if air_days:
        today = datetime.date.today()
        params["air_date.gte"] = str(today - datetime.timedelta(days=air_days))
        params["air_date.lte"] = str(today)
    if min_votes:
        params["vote_count.gte"] = str(int(min_votes))
    return params
```
- [ ] Run tests → PASS. Commit : `feat(client): discover_params() + anime_tmdb_params() (with_keywords/air_date)` + push.

## Task 3 — [FAIT] (2fad682, 39 tests OK) — UI `anime_tab.py` (A1) + i18n + tests

**Files:**
- Modify: `pitare/ui/anime_tab.py`
- Modify: `pitare/i18n.py` (4 clés listes + 1 tooltip, fr ET en — la parité est testée par `tests/test_i18n.py::test_fr_en_key_parity`)
- Test: `tests/test_ui_anime_tab.py`

**Steps (TDD):**
- [ ] Tests d'abord dans `tests/test_ui_anime_tab.py` (style existant : fixture `app` offscreen, `FakeClient` étendu) :
  - `FakeClient.discover_params()` → `{"shows": ["with_genres", "with_keywords", ...], "movies": [...]}` ; `FakeClient.discover_page(kind, params, page, limit)` enregistre l'appel et retourne un `MediaPage(items=[TorrentResult(...)], page=1, total_pages=3, total_results=70)`.
  - `test_tmdb_list_calls_discover_with_anime_params` : sélectionner l'index de `anime.list.tmdb_recent` dans `list_filter` → attendre worker → assert appel `discover_page("shows", {...with_keywords: "210024", with_genres: "16", air_date.gte …}, page=1)` et grille peuplée avec les titres des items.
  - `test_tmdb_source_disables_anilist_filters` : en source TMDB, `search_edit.isEnabled()` False, `format_filter`/`genre_list`/`sort_filter`… False ; en source AniList, True.
  - `test_tmdb_movies_list_uses_movies_kind` : entrée `anime.list.tmdb_movies` → `discover_page("movies", …)`.
  - `test_tmdb_entries_disabled_when_daemon_too_old` : `discover_params()` → `{}` (404) → les 4 entrées TMDB ont `flags() & Qt.ItemIsEnabled == 0` dans le modèle de la combo + tooltip ; si l'entrée active était TMDB, la combo retombe sur l'index 0.
  - `test_anilist_source_unchanged` : filtres actifs, `browse_anime_page` appelé (réutilise le fixture `browse_calls` existant).
- [ ] Run → FAIL (LISTS n'a pas encore de source). Implémentation :

1. `LISTS` (lignes 51-57) devient des triplets `(clé_i18n, source, preset)` :
```python
LISTS = [
    ("anime.list.popular", "anilist", {"sort": "POPULARITY_DESC"}),
    ("anime.list.trending", "anilist", {"sort": "TRENDING_DESC"}),
    ("anime.list.season", "anilist", {"sort": "TRENDING_DESC", "current_season": True, "status": "RELEASING"}),
    ("anime.list.top", "anilist", {"sort": "SCORE_DESC"}),
    ("anime.list.tmdb_recent", "tmdb", {"kind": "shows", "params": {"air_days": 30, "min_votes": 5, "sort": "popularity.desc"}}),
    ("anime.list.tmdb_popular", "tmdb", {"kind": "shows", "params": {"sort": "popularity.desc"}}),
    ("anime.list.tmdb_top", "tmdb", {"kind": "shows", "params": {"sort": "vote_average.desc", "min_votes": 100}}),
    ("anime.list.tmdb_movies", "tmdb", {"kind": "movies", "params": {"sort": "popularity.desc"}}),
]
```
2. Import : `from ..anime import (..., anime_tmdb_params, ...)` et `from ..daemon.client import TorrentResult` (pour le isinstance dans `_render_page`).
3. `__init__` : ajouter `self._tmdb_discover = True` (optimiste, corrigé par les caps) et `self._tmdb_page_num = 1` ; après `self._start_genres()` ajouter `self._start_discover_caps()`.
4. Nouvelles méthodes :
```python
    def _current_list(self):
        return LISTS[self.list_filter.currentIndex()]

    def _start_discover_caps(self) -> None:
        """Détecte si le daemon supporte with_keywords (patch 0004) via /api/discover/params."""
        from .workers import bind_worker

        worker = _FetchWorker(lambda: self.client.discover_params())
        worker.done.connect(self._on_discover_caps)
        worker.failed.connect(lambda msg: self._on_discover_caps({}))  # daemon ancien/indispo -> pas de TMDB
        bind_worker(self, "_caps_worker", worker)
        worker.start()

    def _on_discover_caps(self, params: dict) -> None:
        shows = params.get("shows") or []
        self._tmdb_discover = "with_keywords" in shows and "air_date.gte" in shows
        self._apply_tmdb_availability()
        self._update_source_ui()

    def _apply_tmdb_availability(self) -> None:
        """Grise (ou réactive) les entrées TMDB de la combo selon le support daemon."""
        model = self.list_filter.model()
        for i, (key, source, _preset) in enumerate(LISTS):
            if source != "tmdb":
                continue
            item = model.item(i)
            flags = item.flags()
            if self._tmdb_discover:
                flags |= Qt.ItemFlag.ItemIsEnabled
                item.setToolTip("")
            else:
                flags &= ~Qt.ItemFlag.ItemIsEnabled
                item.setToolTip(tr("anime.tmdb.unavailable"))
            item.setFlags(flags)
        cur = self.list_filter.currentIndex()
        if LISTS[cur][1] == "tmdb" and not self._tmdb_discover:
            self.list_filter.blockSignals(True)
            self.list_filter.setCurrentIndex(0)
            self.list_filter.blockSignals(False)
            self.reload()

    def _anilist_filter_widgets(self) -> list:
        return [self.search_edit, self.format_filter, self.status_filter, self.year_filter,
                self.rating_filter, self.sort_filter, self.advanced_btn, self.genre_mode,
                self.genre_list, self.source_filter, self.country_filter, self.tag_filter,
                self.duration_filter, self.episodes_filter, self.adult_check, self.filters_btn]

    def _update_source_ui(self) -> None:
        """A1 : en source TMDB, les filtres AniList sont grisés (ils n'ont pas de sens sur
        discover TMDB) ; en source AniList, tout est actif."""
        _key, source, _preset = self._current_list()
        enabled = source == "anilist" or self._tmdb_discover
        for w in self._anilist_filter_widgets():
            w.setEnabled(enabled and (source == "anilist"))
        if source == "tmdb":
            self._update_chips_tmdb()

    def _update_chips_tmdb(self) -> None:
        self.chips.set_chips([])
        self.filters_btn.setText(tr("catalog.filters"))
```
5. `_on_list_changed` (ligne 541) : remplacer `_, kwargs = LISTS[idx]` par `_key, source, kwargs = LISTS[idx]` ; ne synchroniser la combo tri que si source == "anilist" ; appeler `self._update_source_ui()` puis `self.reload()`.
6. `_request_args` (ligne 554) : `_, kwargs = LISTS[...]` → `_key, _src, kwargs = LISTS[...]`.
7. `_update_chips` (ligne ~521) : `_, kwargs = LISTS[...]` → 3-tuple ; et en début de méthode : `if self._current_list()[1] == "tmdb": self._update_chips_tmdb(); return`.
8. `reload()` (ligne 570) :
```python
    def reload(self) -> None:
        if self._worker is not None:
            self._release_worker()
        self.page = 0
        self._anilist_page = 1
        self._tmdb_page_num = 1
        self.grid.clear()
        self._thumb_items.clear()
        self.count_label.setText(tr("anime.loading"))
        self._update_chips()
        _key, source, _preset = self._current_list()
        if source == "tmdb" and self._tmdb_discover:
            kind, params = self._tmdb_request()
            self._start(lambda: (True,) + self._tmdb_page(kind, params, 1))
        else:
            sort, search, filters = self._request_args()
            self._start(lambda: (True,) + browse_anime_page(search=search, page=1, per_page=PAGE_SIZE,
                                                              sort=sort, filters=filters))

    def _tmdb_request(self):
        """(kind, params discover) de l'entrée TMDB sélectionnée."""
        _key, _source, preset = self._current_list()
        return preset.get("kind", "shows"), anime_tmdb_params(**preset.get("params", {}))

    def _tmdb_page(self, kind: str, params: dict, page: int):
        mp = self.client.discover_page(kind, params, page=page, limit=PAGE_SIZE)
        return list(mp.items), int(mp.page) < int(mp.total_pages), int(mp.total_results)
```
9. `_on_loaded` : inchangé (tuple 4) ; dans la branche `else` (append) poser aussi `self._tmdb_page_num = self._pending_page` quand source TMDB (ou simplement toujours, comme `_anilist_page`).
10. `_next_page()` (ligne 668) : branche TMDB avant la branche AniList :
```python
        _key, source, _preset = self._current_list()
        if source == "tmdb" and self._tmdb_discover:
            if not self._has_more or (self._worker is not None and self._worker.isRunning()):
                return
            self._pending_page = self._tmdb_page_num + 1
            kind, params = self._tmdb_request()
            self._start(lambda: (False,) + self._tmdb_page(kind, params, self._pending_page))
            return
```
11. `_render_page()` (ligne 636) : boucle de rendu devient :
```python
        for e in items[self.page * PAGE_SIZE:(self.page + 1) * PAGE_SIZE]:
            if isinstance(e, TorrentResult):  # source TMDB : item déjà prêt (tmdb_id en extra)
                r = e
                cover = (r.extra.get("poster") or r.extra.get("image") or r.extra.get("backdrop") or "") if isinstance(r.extra, dict) else ""
            else:  # AniList : résolution tmdb_id par titre (cache disque)
                tmdb_id = self.resolver.resolve(e)
                r = anime_to_result(e, tmdb_id)
                cover = e.cover
            item = QListWidgetItem()
            item.setSizeHint(CARD_SIZE + QSize(4, 4))
            item.setData(Qt.ItemDataRole.UserRole, r)
            item.setToolTip(r.title)
            self.grid.addItem(item)
            self._thumb_items[r.title] = item
            self._card_icon(item)
            if cover:
                self.loader.request(r.title, cover, r.title)
```
12. i18n `pitare/i18n.py` — fr (après `"anime.list.top"`) :
```python
        "anime.list.tmdb_recent": "TMDB · Sorties récentes",
        "anime.list.tmdb_popular": "TMDB · Populaires",
        "anime.list.tmdb_top": "TMDB · Mieux notés",
        "anime.list.tmdb_movies": "TMDB · Films d'animation",
        "anime.tmdb.unavailable": "Listes TMDB indisponibles : daemon trop ancien (patch 0004 requis), mets à jour le daemon.",
```
    en :
```python
        "anime.list.tmdb_recent": "TMDB · Recent releases",
        "anime.list.tmdb_popular": "TMDB · Popular",
        "anime.list.tmdb_top": "TMDB · Top rated",
        "anime.list.tmdb_movies": "TMDB · Anime movies",
        "anime.tmdb.unavailable": "TMDB lists unavailable: daemon too old (patch 0004 required), update the daemon.",
```
- [ ] Run tests chunkés background : `nohup py -3.12 -m pytest tests/test_ui_anime_tab.py tests/test_anime.py tests/test_daemon_client.py tests/test_i18n.py -q > C:\Users\hz230\.vibe\tmp\t3.log 2>&1 &` → verdict « N passed ». Corriger jusqu'au vert.
- [ ] Commit : `feat(ui): onglet Anime — listes TMDB (A1, sources jamais mélangées, filtres AniList grisés en TMDB)` + push.

## Task 4 — [FAIT] (bde171f, 30 captures dont 07j-anime-tmdb.png vérifiée) — Captures d'écran

**Files:** `scripts/capture_screenshots.py`, `docs/screenshots/*.png`

- [ ] Voir le stub API existant de `capture_screenshots.py` (il fake `browse_anime`) ; ajouter un fake `discover_params` (avec with_keywords) + `discover_page` (retourne 24 `TorrentResult` fictifs) et une capture de l'onglet Animés avec la liste « TMDB · Sorties récentes » sélectionnée (nouveau PNG, ex. `07-anime-tmdb.png`).
- [ ] Run en background : `nohup env QT_QPA_PLATFORM=offscreen QT_QPA_FONTDIR=/c/Windows/Fonts PYTHONPATH=/c/Users/hz230/dev/Pitare py -3.12 scripts/capture_screenshots.py > C:\Users\hz230\.vibe\tmp\caps.log 2>&1 &` → lire le log, vérifier les PNG générés.
- [ ] Commit des PNG + modif du script.

## Task 5 — [FAIT] (CHANGELOG a16064d ; rebuild_all TOUT EST VERT ; run CI 49111724299 = success, tous jobs verts incl. exe-windows avec le fix build_windows.bat 533af9b+5b349a5) — CHANGELOG + rebuild exe + push final

- [ ] `CHANGELOG.md` : entrée (listes TMDB anime dans l'onglet Animés, sorties récentes via air_date, patch daemon 0004, fallback daemon ancien).
- [ ] Rebuild exe en background : `nohup py -3.12 scripts/rebuild_all.py > C:\Users\hz230\.vibe\tmp\rebuild.log 2>&1 &` → verdict « TOUT EST VERT ».
- [ ] Commit + push final.

---

## Self-review (fait à la rédaction)

- Couverture spec : patch 0004 (Task 1) ✓, client (Task 2) ✓, UI A1 + non-mélange + fallback 404/caps (Task 3) ✓, tests (Tasks 2-3) ✓, captures (Task 4) ✓, CI/rebuild (Tasks 1, 5) ✓. Hors scope respecté : pas de last_air_date strict, pas de nouvel onglet, AniList inchangé ✓.
- Pas de placeholder ; signatures cohérentes (`_current_list()` 3-tuple partout ; `LISTS` 3-tuple dès Task 3, tous les lecteurs mis à jour dans la même tâche : `__init__` addItems, `_on_list_changed`, `_request_args`, `_update_chips`) ✓.
- Pièges notés : `with_keywords` ignoré silencieusement par un vieux daemon (pas de 404) → d'où l'endpoint `/api/discover/params` et le grisement des entrées TMDB ; `resolver.resolve` (appels réseau par titre) appelé uniquement en source AniList.
