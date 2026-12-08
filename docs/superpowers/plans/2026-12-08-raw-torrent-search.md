# Recherche brute sur providers torrent — Plan d'implémentation (2026-12-08)

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.
> **Note Lucas :** exécution en natif dans cette session (pas de sous-agents), commits fréquents sur `main` (push direct autorisé).

**Goal:** Permettre une recherche texte libre sur les providers de torrents configurés du daemon (Burst), affichée dans l'onglet Recherche de Pitare, avec lecture directe d'un résultat.

**Architecture:** Le daemon (elgatito/elementum, commit épinglé `22a6a782d73b2128434026b4cf5bfe711da8a17a`) n'expose pas la recherche brute en JSON (vérifié : `/api/search` = TMDB seul, `/search?q=` gate sur Kodi). On ajoute un patch Git `patches/elementum/` appliqué au build CI du daemon, exposant `GET /api/search/torrents?query=...` qui appelle `providers.Search` (Burst, fonctionne sans Kodi) et met en cache sous `xxhash(query)`. Côté Pitare : `ElementumClient.search_torrents()` + mode « recherche brute » dans `SearchTab` (résultats = torrents cliquables → lecture directe).

**Tech Stack:** Go 1.24 (patch daemon, gin), Python 3.12 / PySide6 (client UI), pytest, GitHub Actions.

**Faits de référence** (vérifiés dans la source clonée de elgatito/elementum) :
- `api/json/streams.go:72-93` : pattern cache-then-search (`providers.GetCachedTorrents(key)` → `providers.SetCachedTorrents(key, ...)` → `toStreams(torrents)`), `providersUnavailable` et `fail(c, ...)`/`bad(...)` existent dans le package `jsonapi`.
- `api/search.go:230-244` : `searchLinks` = `providers.GetSearchers(xbmcHost, callbackHost)` puis `providers.Search(xbmcHost, searchers, query)` ; cache legacy sous `xxhash.Sum64String(query)` (`github.com/cespare/xxhash/v2`, déjà dépendance).
- `api/json/server.go:36-55` : `Register(r, s)` monte le groupe `/api` (recovery + basicAuth) puis `RegisterHandlersWithOptions` ; on enregistre notre route juste après, sur le même `group`.
- Sans Kodi, `xbmc.GetXBMCHostWithContext(c)` rend `host = nil` et le builtin searcher (Burst) répond quand même (`providers.Available(nil)`).

---

### Task 1: Patch daemon + CI

**Files:**
- Create: `patches/elementum/0001-api-search-torrents.patch`
- Modify: `.github/workflows/build-packages.yml` (job `daemon-windows`)

- [ ] **Step 1:** Créer le patch (Nouveau fichier `api/json/search_torrents.go` + route dans `api/json/server.go`) :

```go
// api/json/search_torrents.go (nouveau fichier, package jsonapi)
package jsonapi

import (
	"net/http"
	"strconv"

	"github.com/cespare/xxhash/v2"
	"github.com/gin-gonic/gin"

	"github.com/elgatito/elementum/providers"
	"github.com/elgatito/elementum/xbmc"
)

// SearchTorrents recherche brute (texte libre) sur les providers configures.
// Mise en cache sous la cle xxhash(query), comme la route Kodi /search.
func (Server) SearchTorrents(c *gin.Context) {
	query := c.Query("query")
	if query == "" {
		fail(c, bad("query is required"))
		return
	}
	key := strconv.FormatUint(xxhash.Sum64String(query), 10)
	if torrents, err := providers.GetCachedTorrents(key); err == nil && len(torrents) > 0 {
		c.JSON(http.StatusOK, toStreams(torrents))
		return
	}
	host, _ := xbmc.GetXBMCHostWithContext(c)
	if !providers.Available(host) {
		fail(c, providersUnavailable)
		return
	}
	searchers := providers.GetSearchers(host, providers.CallbackHost(c, host))
	if len(searchers) == 0 {
		fail(c, providersUnavailable)
		return
	}
	torrents := providers.Search(host, searchers, query)
	if err := providers.SetCachedTorrents(key, torrents); err != nil {
		log.Warningf("Caching raw search for %q: %v", query, err)
	}
	c.JSON(http.StatusOK, toStreams(torrents))
}
```

```go
// api/json/server.go, dans Register(), juste apres RegisterHandlersWithOptions(group, Server{}, ...) :
	group.GET("/search/torrents", Server{}.SearchTorrents)
```

Générer le patch contre le commit épinglé :
```bash
cd /tmp/elementum   # clone du commit 22a6a782d73b2128434026b4cf5bfe711da8a17a
# ... appliquer les 2 changements ci-dessus ...
git add -A && git diff --cached > /c/Users/hz230/dev/Pitare/patches/elementum/0001-api-search-torrents.patch
```

- [ ] **Step 2:** Modifier `.github/workflows/build-packages.yml`, job `daemon-windows` : ajouter `- uses: actions/checkout@v4` en premier step (pour avoir le patch), puis après `git checkout "$ELEMENTUM_SHA"` :
```yaml
          git apply "$GITHUB_WORKSPACE/patches/elementum/0001-api-search-torrents.patch"
```
- [ ] **Step 3:** Vérifier le patch applique : `cd /tmp/elementum && git apply --check <patch>` (exit 0).
- [ ] **Step 4:** Commit : `git add patches/ .github/workflows/build-packages.yml && git commit -m "feat(daemon): patch endpoint /api/search/torrents + apply dans la CI"`

**Caveat dev local :** le binaire daemon local (`%APPDATA%\pitare\bin\elementum.exe`) n'aura l'endpoint qu'après un run CI produisant un nouvel artefact `elementum-windows-x64`. En attendant, les tests passent par `FakeSession` et l'UI affiche l'erreur daemon proprement (état error + Réessayer, déjà en place).

### Task 2: Client `ElementumClient.search_torrents()`

**Files:**
- Modify: `pitare/daemon/client.py`
- Test: `tests/test_daemon_client.py`

- [ ] **Step 1:** Écrire le test :
```python
def test_search_torrents_parses_streams(fake_session_factory):
    client = ElementumClient(session=fake_session_factory([("/api/search/torrents", [{
        "uri": "magnet:?xt=urn:btih:" + "c" * 40, "name": "Big.Buck.Bunny.1080p",
        "resolution": "1080p", "size_bytes": 1_500_000_000, "seeds": 42,
        "provider": "YTS", "info_hash": "c" * 40,
    }])]))
    results = client.search_torrents("big buck bunny")
    assert len(results) == 1
    r = results[0]
    assert r.title == "Big.Buck.Bunny.1080p"
    assert r.uri.startswith("magnet:?xt=urn:btih:cccc")
    assert r.quality == "1080p" and r.seeders == 42 and r.source == "YTS"
```
(Vérifier le nom exact du fixture existant dans `tests/test_daemon_client.py` — `FakeSession` y est défini localement ; réutiliser le même pattern.)
- [ ] **Step 2:** Run `py -3.12 -m pytest tests/test_daemon_client.py -q` → FAIL (AttributeError).
- [ ] **Step 3:** Implémentation dans `client.py` (à côté de `search()`, ~ligne 168) :
```python
def search_torrents(self, query: str) -> list[TorrentResult]:
    """Recherche brute (texte libre) sur les providers de torrents du daemon.

    Endpoint patché (patches/elementum/) : GET /api/search/torrents?query=...
    """
    data = self._get("api/search/torrents", params={"query": query}, timeout=180.0)
    items = data if isinstance(data, list) else data.get("streams", data.get("items", []))
    return [self._stream_to_result(s, 0, "torrent") for s in items if isinstance(s, dict)]
```
- [ ] **Step 4:** Run `py -3.12 -m pytest tests/test_daemon_client.py -q` → PASS.
- [ ] **Step 5:** Commit.

### Task 3: UI — mode « recherche brute » dans SearchTab

**Files:**
- Modify: `pitare/ui/search_tab.py`, `pitare/i18n.py`
- Test: `tests/test_ui_tabs.py`

- [ ] **Step 1:** Test :
```python
def test_search_tab_raw_mode_lists_torrents_and_plays(app):
    from pitare.ui.search_tab import SearchTab
    routes = [("/api/search/torrents", [{
        "uri": "magnet:?xt=urn:btih:" + "c" * 40, "name": "Big.Buck.Bunny.1080p",
        "resolution": "1080p", "size_bytes": 1_500_000_000, "seeds": 42,
        "provider": "YTS", "info_hash": "c" * 40,
    }])]
    client = ElementumClient(session=FakeSession(routes))
    tab = SearchTab(client)
    tab.mode_filter.setCurrentText("Providers")  # mode brut
    tab.search_input.setText("big buck bunny")
    tab._on_search()
    assert len(tab.results) == 1
    assert tab.grid.count() == 1
    played = []
    tab.play_requested.connect(lambda r: played.append(r))
    tab.grid.setCurrentRow(0)
    tab._on_open()
    assert len(played) == 1 and played[0].uri.startswith("magnet:")
```
- [ ] **Step 2:** Run → FAIL.
- [ ] **Step 3:** Implémentation dans `search_tab.py` :
  - Ajouter `self.mode_filter = QComboBox()` avec `["TMDB", "Providers"]` dans la barre (avant `type_filter`) ; `currentIndexChanged` → `_on_search`.
  - `_on_search()` : si mode Providers → `self.results = self.client.search_torrents(query)` (uri non vide), sinon flux TMDB actuel. Le `type_filter` est désactivé en mode Providers.
  - `_render()` : inchangé (cartes) — en mode brut le chip = `r.quality` (au lieu de l'année) et pas de poster (placeholder).
  - `_on_open()` : si `result.uri` non vide (torrent direct) → `self.play_requested.emit(result)` ; sinon ouvrir la page détail comme aujourd'hui.
  - Ajouter un label d'avertissement visible en mode Providers : `tr("search.raw.warning")` (« Recherche brute sur les providers configurés — contenu libre de droits uniquement »).
- [ ] **Step 4:** i18n (`pitare/i18n.py`), fr + en :
  - `"search.mode.tmdb": "TMDB"`, `"search.mode.providers": "Providers"`,
  - `"search.raw.warning": "Recherche brute sur les providers configurés (contenu libre de droits uniquement)."` / `"Raw search on configured providers (free/libre content only)."`
- [ ] **Step 5:** Run `py -3.12 -m pytest tests/test_ui_tabs.py -q` → PASS.
- [ ] **Step 6:** Commit.

### Task 4: Vérification globale + doc

- [ ] **Step 1:** `py -3.12 -m pytest -q --deselect tests/test_player_ipc.py` → tout PASS (les 3 tests `test_player_ipc` restent exclus, échec préexistant Windows/socket Unix).
- [ ] **Step 2:** Mettre à jour `README.md` (section recherche : deux modes) et la spec `docs/superpowers/specs/2026-12-08-raw-torrent-search-design.md` (courte, décisions + faits).
- [ ] **Step 3:** Commit + push main. Rebuild exe (`py -3.12 -m PyInstaller ...` directement, le .bat a des fins de ligne mixtes) + zip.
- [ ] **Step 4:** Note pour la release : l'endpoint `/api/search/torrents` n'existe dans le daemon qu'après le prochain run CI de `build-packages.yml` (déclenché sur tag `v*`) — à documenter dans la release.
