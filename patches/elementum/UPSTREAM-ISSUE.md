# Proposition upstream pour elgatito/elementum

À copier-coller en issue (ou PR depuis un fork) sur https://github.com/elgatito/elementum.
(L'app GitHub de Vibe n'a pas les droits d'écriture sur ce repo — à faire depuis l'UI.)

**Titre :** feat(api): JSON endpoint for raw free-text torrent search — GET /api/search/torrents?query=

**Body :**

## Feature request: JSON API endpoint for raw free-text torrent search

**Context:** the JSON API (`/api/*`) only exposes TMDB-based search (`/api/search`) and TMDB-id streams (`/api/movies/{id}/streams`). The raw free-text provider search exists internally (`providers.Search` -> builtin Burst searcher) but is only reachable through the Kodi-coupled legacy route `GET /search?q=...`, which returns an empty body when no Kodi host is connected (`api/search.go`: `if xbmcHost == nil { return }`). Headless clients of the JSON API therefore cannot do a raw search.

The builtin searcher itself works fine without Kodi (see `api/json/streams.go`: "Without Kodi the built-in search still answers"). Only the route gate blocks headless use.

## Proposed patch (tested with `git apply --check` against master)

New file `api/json/search_torrents.go`:

```go
package jsonapi

import (
	"net/http"
	"strconv"

	"github.com/cespare/xxhash/v2"
	"github.com/gin-gonic/gin"

	"github.com/elgatito/elementum/providers"
	"github.com/elgatito/elementum/xbmc"
)

// SearchTorrents: raw free-text search on the configured providers.
// Cached under xxhash(query), like the Kodi /search route.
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

And in `api/json/server.go`, inside `Register()`, right after `RegisterHandlersWithOptions(...)`:

```go
group.GET("/search/torrents", Server{}.SearchTorrents)
```

Result: `GET /api/search/torrents?query=...` returns the same `Stream` list shape as the movie/episode stream endpoints, cached under `xxhash(query)` exactly like the Kodi `/search` route, so both paths share the cache.

Used by [Pitare](https://github.com/Lucas-Pellegrino/Pitare), a desktop client that talks to this daemon headless over `127.0.0.1`.
