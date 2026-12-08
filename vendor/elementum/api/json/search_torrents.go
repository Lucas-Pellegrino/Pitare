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
