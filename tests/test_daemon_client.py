import pytest
import requests

from pitare.daemon.client import DaemonError, ElementumClient


def make_response(payload, status=200):
    class Resp:
        status_code = status

        def json(self):
            return payload

    return Resp()


class FakeSession:
    def __init__(self, handler):
        self.handler = handler
        self.calls = []

    def request(self, method, url, params=None, json=None, timeout=None, stream=False):
        self.calls.append((method, url, params, json))
        return self.handler(method, url, params=params, payload=json)


def client_with(handler):
    return ElementumClient(session=FakeSession(handler))


def test_host_must_be_loopback():
    with pytest.raises(ValueError):
        ElementumClient(host="192.168.1.10")


def test_base_url():
    c = ElementumClient(port=65220)
    assert c.base_url == "http://127.0.0.1:65220"
    assert c._url("api/search") == "http://127.0.0.1:65220/api/search"


def test_ping_uses_system_info():
    def handler(method, url, params=None, payload=None):
        assert url.endswith("/api/system/info")
        return make_response({"version": "0.1.0"})

    assert client_with(handler).ping() is True


def test_ping_false_on_error():
    def handler(method, url, params=None, payload=None):
        raise requests.ConnectionError("refused")

    assert client_with(handler).ping() is False


def test_search_media_maps_items():
    def handler(method, url, params=None, payload=None):
        assert url.endswith("/api/search")
        assert params["query"] == "matrix"
        assert params["type"] == "movie"
        return make_response({"items": [
            {"type": "movie", "tmdb_id": 603, "title": "The Matrix", "year": 1999},
        ]})

    results = client_with(handler).search("matrix", "film")
    assert len(results) == 1
    r = results[0]
    assert r.title == "The Matrix"
    assert r.uri == ""
    assert r.extra["tmdb_id"] == 603


def test_search_all_types_queries_movie_and_show():
    seen = []

    def handler(method, url, params=None, payload=None):
        seen.append(params["type"])
        return make_response({"items": []})

    client_with(handler).search("x", None)
    assert seen == ["movie", "show"]


def test_streams_movie():
    def handler(method, url, params=None, payload=None):
        assert url.endswith("/api/movies/603/streams")
        return make_response([
            {"uri": "magnet:?xt=1", "name": "The.Matrix.1999.1080p", "provider": "YTS",
             "size_bytes": 1_500_000_000, "seeds": 42, "resolution": "1080p", "info_hash": "abc"},
        ])

    streams = client_with(handler).streams(603, "movie")
    assert len(streams) == 1
    s = streams[0]
    assert s.uri == "magnet:?xt=1"
    assert s.quality == "1080p"
    assert s.seeders == 42
    assert s.size == 1_500_000_000
    assert s.source == "YTS"
    assert s.extra["tmdb_id"] == 603


def test_streams_https_uri_is_normalized_to_magnet():
    """Burst renvoie des pages web (https://.../torrent/<hash>#...) : /api/playback
    exige un magnet, donc l'URI doit etre reconstruite depuis info_hash."""
    from pitare.daemon.client import to_magnet_uri

    assert to_magnet_uri("magnet:?xt=urn:btih:ABC") == "magnet:?xt=urn:btih:ABC"
    assert to_magnet_uri(
        "https://bitsearch.to/torrent/A779FA758F2229586EEBC2E5960EB32FE5659596#torrent-comments|User-Agent=x",
        info_hash="/torrent/a779fa758f2229586eebc2e5960eb32fe5659596#torrent-comments",
        title="Sintel",
    ) == "magnet:?xt=urn:btih:a779fa758f2229586eebc2e5960eb32fe5659596&dn=Sintel"
    # sans hash btih valide (40 hexa), on ne peut pas reconstruire de magnet
    assert to_magnet_uri("https://example.com/page", info_hash="/torrent/666da89bcf6b5b0715b6f41f") == "https://example.com/page"

    def handler(method, url, params=None, payload=None):
        assert url.endswith("/api/movies/45745/streams")
        return make_response([
            {"uri": "https://yts.pw/torrent/download/A779FA758F2229586EEBC2E5960EB32FE5659596",
             "name": "Sintel 720p", "info_hash": "A779FA758F2229586EEBC2E5960EB32FE5659596"},
        ])

    streams = client_with(handler).streams(45745, "movie")
    assert streams[0].uri == "magnet:?xt=urn:btih:a779fa758f2229586eebc2e5960eb32fe5659596&dn=Sintel%20720p"


def test_play_normalizes_non_magnet_uri():
    seen = []

    def handler(method, url, params=None, payload=None):
        if method == "POST" and url.endswith("/api/playback"):
            seen.append(payload["uri"])
            return make_response({"id": "s9", "state": "ready",
                                  "stream_url": "http://127.0.0.1:65220/api/stream/s9/0?sig=x"}, status=201)
        raise AssertionError(url)

    import pitare.daemon.client as client_mod
    orig_sleep = client_mod.time.sleep
    client_mod.time.sleep = lambda s: None
    try:
        session = client_with(handler).play(
            "https://bitsearch.to/torrent/A779FA758F2229586EEBC2E5960EB32FE5659596#torrent-comments", 45745, "movie", wait_seconds=1)
    finally:
        client_mod.time.sleep = orig_sleep
    assert seen == ["magnet:?xt=urn:btih:a779fa758f2229586eebc2e5960eb32fe5659596"]
    assert session["state"] == "ready"


def test_play_resolves_burst_html_page_to_magnet():
    """Les pages Burst (bitsearch.to/...|User-Agent=...) ne sont pas des magnets :
    le client telecharge la page (avec les headers |Key=Value) et extrait le
    magnet embarque (HTML echappe) avant le POST /api/playback."""
    seen = []
    page = ('<a href="magnet:?xt&#x3D;urn:btih:A779FA758F2229586EEBC2E5960EB32FE5659596'
            '&amp;dn&#x3D;Sintel">dl</a>')

    class PageResp:
        status_code = 200
        headers = {}
        text = page

        def iter_content(self, n):
            yield self.text.encode()

        def close(self):
            pass

    class Sess(FakeSession):
        def get(self, url, headers=None, timeout=0, **kw):
            assert url == "https://bitsearch.to/torrent/666da89bcf6b5b0715b6f41f"
            assert headers and headers["User-Agent"].startswith("Mozilla")
            assert kw.get("allow_redirects") is False  # redirects manuels revalidés (SSRF)
            return PageResp()

    def handler(method, url, params=None, payload=None):
        if method == "POST" and url.endswith("/api/playback"):
            seen.append(payload["uri"])
            return make_response({"id": "s7", "state": "ready",
                                  "stream_url": "http://127.0.0.1:65220/api/stream/s7/0?sig=x"}, status=201)
        raise AssertionError(url)

    import pitare.daemon.client as client_mod
    orig_sleep = client_mod.time.sleep
    client_mod.time.sleep = lambda s: None
    try:
        session = ElementumClient(session=Sess(handler)).play(
            "https://bitsearch.to/torrent/666da89bcf6b5b0715b6f41f#torrent-comments"
            "|User-Agent=Mozilla/5.0 (Windows NT 10.0; Win64; x64)",
            45745, "movie", wait_seconds=1)
    finally:
        client_mod.time.sleep = orig_sleep
    assert seen == ["magnet:?xt=urn:btih:A779FA758F2229586EEBC2E5960EB32FE5659596"]
    assert session["state"] == "ready"


def test_resolve_uri_rejects_non_http_scheme():
    """SSRF : un schéma non http(s) n'est jamais téléchargé (retourné tel quel)."""
    c = client_with(lambda *a, **k: make_response([]))
    assert c._resolve_uri("file:///etc/passwd") == "file:///etc/passwd"


def test_resolve_uri_blocks_link_local_metadata():
    """SSRF : 169.254.169.254 (métadonnées cloud) bloquée sans AUCUN appel réseau."""
    class Sess(FakeSession):
        def get(self, url, headers=None, timeout=0, **kw):
            raise AssertionError("aucun appel réseau ne doit avoir lieu: " + url)

    c = ElementumClient(session=Sess(lambda *a, **k: make_response([])))
    out = c._resolve_uri("http://169.254.169.254/latest/meta-data|User-Agent=x")
    assert out.startswith("http://169.254.169.254")  # inchangé : pas de magnet extrait


def test_resolve_uri_rejects_userinfo():
    c = client_with(lambda *a, **k: make_response([]))
    assert c._resolve_uri("http://user:pass@127.0.0.1/x") == "http://user:pass@127.0.0.1/x"


def test_resolve_uri_follows_safe_redirect_only(monkeypatch):
    """SSRF : redirect 302 suivi seulement si la cible est revalidée sûre."""
    import pitare.daemon.client as client_mod

    # DNS factice : tout nom d'hôte résout vers une IP publique (test sans réseau)
    monkeypatch.setattr(client_mod.socket, "getaddrinfo",
                        lambda host, *a, **k: [(2, 1, 6, "", ("93.184.216.34", 0))])
    page = '<a href="magnet:?xt=urn:btih:a779fa758f2229586eebc2e5960eb32fe5659596">dl</a>'
    calls = []

    class Resp:
        def __init__(self, status, headers=None, text=""):
            self.status_code = status
            self.headers = headers or {}
            self._text = text

        def iter_content(self, n):
            if self._text:
                yield self._text.encode()

        def close(self):
            pass

    class Sess(FakeSession):
        def get(self, url, headers=None, timeout=0, **kw):
            calls.append(url)
            if url == "https://provider.example/page":
                return Resp(302, {"Location": "https://cdn.example/magnet-page"})
            if url == "https://cdn.example/magnet-page":
                return Resp(200, text=page)
            if url == "https://evil.example/":
                return Resp(302, {"Location": "http://169.254.169.254/latest"})
            raise AssertionError(url)

    c = ElementumClient(session=Sess(lambda *a, **k: make_response([])))
    out = c._resolve_uri("https://provider.example/page|User-Agent=x")
    assert out == "magnet:?xt=urn:btih:a779fa758f2229586eebc2e5960eb32fe5659596"
    assert "https://cdn.example/magnet-page" in calls

    calls.clear()
    out = c._resolve_uri("https://evil.example/")
    assert out == "https://evil.example/"  # redirect vers link-local refusé
    assert "http://169.254.169.254/latest" not in calls


def test_fetch_provider_page_caps_size():
    import pitare.daemon.client as client_mod

    class Resp:
        status_code = 200
        headers = {}

        def iter_content(self, n):
            yield b"x" * (6 * 1024 * 1024)  # un seul gros chunk

        def close(self):
            pass

    class Sess(FakeSession):
        def get(self, url, headers=None, timeout=0, **kw):
            return Resp()

    text = client_mod._fetch_provider_page(Sess(lambda *a, **k: None), "http://127.0.0.1/x", {})
    assert 0 < len(text) <= client_mod._MAX_PROVIDER_PAGE_BYTES


def test_build_info_404_returns_empty():
    def handler(method, url, params=None, payload=None):
        raise DaemonError("erreur daemon (404)", status=404)

    c = client_with(handler)
    assert c.build_info() == {}


def test_streams_episode_requires_season_episode():
    c = client_with(lambda *a, **k: make_response([]))
    with pytest.raises(DaemonError):
        c.streams(100, "show")
    with pytest.raises(DaemonError):
        c.streams(100, "show", season=1)


def test_streams_episode_path():
    def handler(method, url, params=None, payload=None):
        assert url.endswith("/api/shows/100/seasons/2/episodes/5/streams")
        return make_response([])

    assert client_with(handler).streams(100, "episode", season=2, episode=5) == []


def test_play_returns_ready_session():
    states = iter(["buffering", "ready"])

    def handler(method, url, params=None, payload=None):
        if method == "POST" and url.endswith("/api/playback"):
            assert payload["uri"] == "magnet:?xt=1"
            assert payload["type"] == "movie"
            assert payload["tmdb_id"] == 603
            return make_response({"id": "abc123", "state": "buffering"}, status=201)
        if url.endswith("/api/playback/abc123"):
            state = next(states)
            if state == "ready":
                return make_response({"id": "abc123", "state": "ready",
                                      "stream_url": "http://127.0.0.1:65220/api/stream/abc123/0?sig=x"})
            return make_response({"id": "abc123", "state": state})
        raise AssertionError(url)

    import pitare.daemon.client as client_mod
    orig_sleep = client_mod.time.sleep
    client_mod.time.sleep = lambda s: None
    try:
        session = client_with(handler).play("magnet:?xt=1", 603, "movie", wait_seconds=5)
    finally:
        client_mod.time.sleep = orig_sleep
    assert session["state"] == "ready"
    assert session["stream_url"].startswith("http://127.0.0.1:65220/api/stream/")


def test_play_sends_positive_start_percent():
    seen = []

    def handler(method, url, params=None, payload=None):
        if method == "POST" and url.endswith("/api/playback"):
            seen.append(payload)
            return make_response({"id": "s1", "state": "ready",
                                  "stream_url": "http://127.0.0.1:65220/api/stream/s1/0?sig=x"},
                                 status=201)
        raise AssertionError(url)

    client_with(handler).play("magnet:?xt=1", 603, "movie", start_percent=24.8)
    assert seen[0]["start_percent"] == 24.8


def test_play_omits_start_percent_by_default():
    seen = []

    def handler(method, url, params=None, payload=None):
        if method == "POST" and url.endswith("/api/playback"):
            seen.append(payload)
            return make_response({"id": "s1", "state": "ready",
                                  "stream_url": "http://127.0.0.1:65220/api/stream/s1/0?sig=x"},
                                 status=201)
        raise AssertionError(url)

    client_with(handler).play("magnet:?xt=1", 603, "movie")
    assert "start_percent" not in seen[0]


def test_play_choosing_file_returns_files():
    def handler(method, url, params=None, payload=None):
        if method == "POST":
            return make_response({"id": "s1", "state": "choosing_file",
                                  "files": [{"index": 0, "name": "a.mkv", "size_bytes": 1},
                                            {"index": 1, "name": "b.mkv", "size_bytes": 2}]}, status=201)
        raise AssertionError(url)

    import pitare.daemon.client as client_mod
    orig_sleep = client_mod.time.sleep
    client_mod.time.sleep = lambda s: None
    try:
        session = client_with(handler).play("magnet:?xt=1", 603, "movie", wait_seconds=1)
    finally:
        client_mod.time.sleep = orig_sleep
    assert session["state"] == "choosing_file"
    assert len(session["files"]) == 2


def test_status_wraps_torrents():
    def handler(method, url, params=None, payload=None):
        assert url.endswith("/api/torrents")
        return make_response([{"info_hash": "abc", "name": "Sintel", "progress": 0.5}])

    status = client_with(handler).status()
    assert status["torrents"][0]["info_hash"] == "abc"


def test_control_torrent_actions():
    calls = []

    def handler(method, url, params=None, payload=None):
        calls.append((method, url, params))
        return make_response({}, status=204)

    c = client_with(handler)
    c.control_torrent("pause", "abc")
    c.control_torrent("resume", "abc")
    c.control_torrent("delete", "abc")
    assert calls[0] == ("POST", "http://127.0.0.1:65220/api/torrents/abc/pause", None)
    assert calls[1] == ("POST", "http://127.0.0.1:65220/api/torrents/abc/resume", None)
    assert calls[2][0] == "DELETE" and calls[2][2] == {"delete_files": "true"}
    with pytest.raises(DaemonError):
        c.control_torrent("nope", "abc")


def test_enable_provider_uses_put():
    def handler(method, url, params=None, payload=None):
        assert method == "PUT"
        assert url.endswith("/api/providers/yts")
        assert payload == {"enabled": True}
        return make_response({"id": "yts", "enabled": True})

    assert client_with(handler).enable_provider("yts")["enabled"] is True


def test_connection_error_raises_daemon_error():
    def handler(method, url, params=None, payload=None):
        raise requests.ConnectionError("refused")

    with pytest.raises(DaemonError):
        client_with(handler).search("x")


def test_daemon_manager_writes_settings_file_and_args(tmp_path):
    import json

    from pitare.daemon.manager import DaemonManager

    c = ElementumClient(port=65220, session=FakeSession(lambda *a, **k: make_response({})))
    m = DaemonManager(c, "elementum", work_dir=tmp_path / "daemon")
    args = m._args()
    assert any(a.startswith("-configPath=") for a in args)
    assert "-localHost=127.0.0.1" in args
    assert "-localPort=65220" in args
    settings_file = tmp_path / "daemon" / "settings.json"
    assert settings_file.exists()
    bundle = json.loads(settings_file.read_text())
    assert bundle["Version"] == 1
    assert bundle["Info"]["ID"] == "plugin.video.elementum"
    assert bundle["Platform"]["OS"]
    settings = bundle["Settings"]
    assert settings["download_path"].endswith("downloads")
    assert settings["torrents_path"].endswith("torrents")
    assert settings["library_path"].endswith("library")
    assert settings["download_storage"] == 1
    assert (tmp_path / "daemon" / "downloads").is_dir()


def test_daemon_manager_repairs_invalid_settings_file(tmp_path):
    import json

    from pitare.daemon.manager import DaemonManager

    work = tmp_path / "daemon"
    work.mkdir()
    bad = work / "settings.json"
    bad.write_text(json.dumps({"Version": 1, "Settings": {}}))
    c = ElementumClient(port=65220, session=FakeSession(lambda *a, **k: make_response({})))
    m = DaemonManager(c, "elementum", work_dir=work)
    m._args()
    bundle = json.loads(bad.read_text())
    assert "download_path" in bundle["Settings"]
    assert (work / "settings.json.bak").exists()


def test_list_movies_returns_media():
    def handler(method, url, params=None, payload=None):
        assert url.endswith("/api/movies/lists/popular")
        return make_response({"items": [
            {"type": "movie", "tmdb_id": 603, "title": "The Matrix", "year": 1999},
        ]})

    results = client_with(handler).list("movies", "popular")
    assert len(results) == 1
    assert results[0].title == "The Matrix"
    assert results[0].extra["tmdb_id"] == 603


def test_show_returns_details_with_seasons():
    def handler(method, url, params=None, payload=None):
        assert url.endswith("/api/shows/1399")
        return make_response({
            "type": "show", "tmdb_id": 1399, "title": "Game of Thrones",
            "seasons": [{"season_number": 1, "name": "Season 1", "episode_count": 10}],
            "number_of_seasons": 8,
        })

    show = client_with(handler).show(1399)
    assert show["title"] == "Game of Thrones"
    assert show["seasons"][0]["season_number"] == 1


def test_season_returns_episodes():
    def handler(method, url, params=None, payload=None):
        assert url.endswith("/api/shows/1399/seasons/1")
        return make_response({
            "season_number": 1, "name": "Season 1",
            "episodes": [{"tmdb_id": 62085, "season_number": 1, "episode_number": 1, "name": "Winter Is Coming"}],
        })

    season = client_with(handler).season(1399, 1)
    assert season["episodes"][0]["name"] == "Winter Is Coming"


def test_search_torrents_maps_streams():
    def handler(method, url, params=None, payload=None):
        assert url.endswith("/api/search/torrents")
        assert params["query"] == "big buck bunny"
        return make_response([
            {"uri": "magnet:?xt=urn:btih:" + "c" * 40, "name": "Big.Buck.Bunny.1080p",
             "resolution": "1080p", "size_bytes": 1_500_000_000, "seeds": 42,
             "provider": "YTS", "info_hash": "c" * 40},
        ])

    results = client_with(handler).search_torrents("big buck bunny")
    assert len(results) == 1
    r = results[0]
    assert r.title == "Big.Buck.Bunny.1080p"
    assert r.uri == "magnet:?xt=urn:btih:" + "c" * 40
    assert r.quality == "1080p"
    assert r.seeders == 42
    assert r.size == 1_500_000_000
    assert r.source == "YTS"


def test_xxh64_reference_vectors():
    from pitare.daemon.client import _xxh64

    assert _xxh64(b"") == 0xEF46DB3751D8E999
    assert _xxh64(b"abc") == 0x44BC2CF5AD770999


def test_play_without_tmdb_id_sends_fake_xxhash_id():
    """Torrent brut (recherche providers) : /api/playback exige tmdb_id >= 1.
    On envoie xxhash64(uri), comme la route Kodi /search (xxhash(query))."""
    from pitare.daemon.client import _xxh64

    sent = {}

    def handler(method, url, params=None, payload=None):
        if url.endswith("/api/playback") and method == "POST":
            sent.update(payload)
            return make_response({"id": "s1", "state": "ready", "stream_url": "http://127.0.0.1:65220/api/stream/s1/0"})
        raise AssertionError(url)

    uri = "magnet:?xt=urn:btih:" + "a" * 40
    client_with(handler).play(uri, 0, "movie", info_hash="a" * 40)
    assert sent["tmdb_id"] == ((_xxh64(uri.encode()) & 0x7FFFFFFFFFFFFFFF) or 1)
    assert 1 <= sent["tmdb_id"] <= 2**63 - 1  # int64 Go : jamais de 400 'cannot unmarshal'


def test_search_torrents_ndjson_streams_progress():
    """Daemon patche : reponse NDJSON, progress_cb appele a chaque ligne, results final."""
    lines = [
        '{"type":"progress","done":1,"total":3,"waiting":["YTS","1337x"]}',
        '{"type":"progress","done":2,"total":3,"waiting":["YTS"]}',
        '{"type":"results","streams":[{"uri":"magnet:?xt=urn:btih:' + 'c'*40 + '","name":"Sintel.1080p","resolution":"1080p","info_hash":"' + 'c'*40 + '"}]}',
    ]

    class StreamResp:
        status_code = 200
        headers = {"Content-Type": "application/x-ndjson"}

        def iter_lines(self, decode_unicode=False):
            return iter(lines)

    class StreamSession:
        def request(self, method, url, params=None, json=None, timeout=None, stream=False):
            assert url.endswith("/api/search/torrents")
            assert stream is True
            return StreamResp()

    events = []
    client = ElementumClient(session=StreamSession())
    results = client.search_torrents("sintel", progress_cb=lambda d, t, w: events.append((d, t, list(w))))
    assert events == [(1, 3, ["YTS", "1337x"]), (2, 3, ["YTS"])]
    assert len(results) == 1
    assert results[0].title == "Sintel.1080p"
    assert results[0].uri.startswith("magnet:?xt=urn:btih:cccc")


def test_search_torrents_ndjson_partial_streams_events():
    """Patch 0002 : un event {"type":"streams"} par provider -> streams_cb au fur et a mesure."""
    lines = [
        '{"type":"progress","done":1,"total":2,"waiting":["1337x"]}',
        '{"type":"streams","streams":[{"uri":"magnet:?xt=urn:btih:' + 'a'*40 + '","name":"Sintel.1080p.YTS","seeds":10,"info_hash":"' + 'a'*40 + '"}]}',
        '{"type":"streams","streams":[{"uri":"magnet:?xt=urn:btih:' + 'b'*40 + '","name":"Sintel.720p.1337x","seeds":99,"info_hash":"' + 'b'*40 + '"}]}',
        '{"type":"results","streams":[{"uri":"magnet:?xt=urn:btih:' + 'a'*40 + '","name":"Sintel.1080p.YTS","seeds":10,"info_hash":"' + 'a'*40 + '"},{"uri":"magnet:?xt=urn:btih:' + 'b'*40 + '","name":"Sintel.720p.1337x","seeds":99,"info_hash":"' + 'b'*40 + '"}]}',
    ]

    class StreamResp:
        status_code = 200
        headers = {"Content-Type": "application/x-ndjson"}

        def iter_lines(self, decode_unicode=False):
            return iter(lines)

    class StreamSession:
        def request(self, method, url, params=None, json=None, timeout=None, stream=False):
            return StreamResp()

    partials = []
    client = ElementumClient(session=StreamSession())
    results = client.search_torrents("sintel", streams_cb=lambda s: partials.append([r.title for r in s]))
    # streams_cb recoit chaque event partiel (le cumul est fait par streams_progressive)
    assert partials == [["Sintel.1080p.YTS"], ["Sintel.720p.1337x"]]
    assert len(results) == 2  # event final, dedup (hash differents ici)


def test_streams_progressive_builds_episode_query_and_sorts():
    """streams_progressive: query 'titre SxxEyy', partiels dedup+tries pousses a chaque event."""
    captured = {}

    class StreamResp:
        status_code = 200
        headers = {"Content-Type": "application/x-ndjson"}

        def iter_lines(self, decode_unicode=False):
            return iter([
                '{"type":"streams","streams":[{"uri":"magnet:?xt=urn:btih:' + 'a'*40 + '","name":"GoT.S01.COMPLETE.1080p","seeds":50,"info_hash":"' + 'a'*40 + '"}]}',
                '{"type":"streams","streams":[{"uri":"magnet:?xt=urn:btih:' + 'b'*40 + '","name":"GoT.S01E02.1080p","seeds":5,"info_hash":"' + 'b'*40 + '"}]}',
                '{"type":"results","streams":[{"uri":"magnet:?xt=urn:btih:' + 'a'*40 + '","name":"GoT.S01.COMPLETE.1080p","seeds":50,"info_hash":"' + 'a'*40 + '"},{"uri":"magnet:?xt=urn:btih:' + 'b'*40 + '","name":"GoT.S01E02.1080p","seeds":5,"info_hash":"' + 'b'*40 + '"}]}',
            ])

    class StreamSession:
        def request(self, method, url, params=None, json=None, timeout=None, stream=False):
            captured["query"] = params["query"]
            return StreamResp()

    partials = []
    client = ElementumClient(session=StreamSession())
    results = client.streams_progressive(1399, "episode", season=1, episode=2, title="Game of Thrones",
                                         streams_cb=lambda s: partials.append([r.title for r in s]))
    assert captured["query"] == "Game of Thrones S01E02"
    # a chaque event partiel, le SxxEyy passe devant le pack
    assert partials[-1][0] == "GoT.S01E02.1080p"
    assert results[0].title == "GoT.S01E02.1080p"


def test_streams_episode_matching_torrents_first():
    """Pour un episode, les torrents SxxEyy correspondant passent avant les packs de saison."""
    def handler(method, url, params=None, payload=None):
        assert url.endswith("/api/shows/1399/seasons/1/episodes/2/streams")
        return make_response([
            {"uri": "magnet:?xt=1", "name": "Game.of.Thrones.S01.COMPLETE.1080p", "seeds": 900,
             "info_hash": "a" * 40, "resolution": "1080p"},
            {"uri": "magnet:?xt=2", "name": "GoT.S01E02.1080p.WEBRip", "seeds": 12,
             "info_hash": "b" * 40, "resolution": "1080p"},
            {"uri": "magnet:?xt=3", "name": "GoT.S01E02.720p", "seeds": 30,
             "info_hash": "c" * 40, "resolution": "720p"},
        ])

    streams = client_with(handler).streams(1399, "episode", 1, 2)
    assert [s.title for s in streams] == [
        "GoT.S01E02.1080p.WEBRip",  # match épisode : qualité d'abord (1080p > 720p), même avec moins de seeds
        "GoT.S01E02.720p",      # match épisode, 30 seeds
        "Game.of.Thrones.S01.COMPLETE.1080p",  # pack de saison en dernier malgré 900 seeds
    ]


def test_streams_movie_title_relevance_first():
    """Fiche film : les torrents correspondant au titre passent avant le junk des providers."""
    def handler(method, url, params=None, payload=None):
        assert url.endswith("/api/movies/46648/streams")
        return make_response([
            {"uri": "magnet:?xt=1", "name": "CIA.2017.1080p.WEBRip [saison 2]", "seeds": 500,
             "info_hash": "a" * 40, "resolution": "1080p"},
            {"uri": "magnet:?xt=2", "name": "Law.and.Order.SVU.S11E04.1080p", "seeds": 8,
             "info_hash": "b" * 40, "resolution": "1080p"},
            {"uri": "magnet:?xt=3", "name": "Law & Order Special Victims Unit 1999 1080p", "seeds": 40,
             "info_hash": "c" * 40, "resolution": "1080p"},
        ])

    streams = client_with(handler).streams(46648, "movie", title="Law & Order: Special Victims Unit")
    assert streams[0].title.startswith("Law & Order Special Victims Unit")  # score 1.0, 40 seeds
    assert streams[1].title.startswith("Law.and.Order.SVU.S11E04")          # score partiel, 8 seeds
    assert streams[2].title.startswith("CIA")                                # aucun rapport -> dernier


def test_set_provider_enabled_puts_flag():
    calls = []

    def handler(method, url, params=None, payload=None):
        calls.append((method, url, payload))
        return make_response({"id": "leproduction", "enabled": payload.get("enabled")})

    c = client_with(handler)
    c.set_provider_enabled("leproduction", False)
    assert calls == [("PUT", "http://127.0.0.1:65220/api/providers/leproduction", {"enabled": False})]


def test_provider_policy_disables_only_blocked_enabled():
    from pitare.providers.policy import apply_provider_policy

    def handler(method, url, params=None, payload=None):
        if url.endswith("/api/providers") and method == "GET":
            return make_response([
                {"id": "leproduction", "enabled": True},
                {"id": "1337x", "enabled": True},
                {"id": "bitsearch", "enabled": False},
                {"id": "filebase", "enabled": True},
                {"id": "zooqle", "enabled": True},
            ])
        if "/api/providers/" in url:
            return make_response({"ok": True})
        raise AssertionError(url)

    c = client_with(handler)
    disabled = apply_provider_policy(c)
    assert disabled == ["leproduction"]  # seul le kind=junk est désactivé statiquement ; les kind=network suivent le compteur d'échecs


def test_streams_dedup_by_info_hash_keeps_best_seeders():
    h = "a" * 40

    def handler(method, url, params=None, payload=None):
        return make_response([
            {"uri": f"magnet:?xt=urn:btih:{h}", "name": "Film.1080p", "provider": "A",
             "size_bytes": 1000, "seeds": 5, "info_hash": h},
            {"uri": f"magnet:?xt=urn:btih:{h.upper()}", "name": "Film.1080p", "provider": "B",
             "size_bytes": 1000, "seeds": 30, "info_hash": h.upper()},
            {"uri": "magnet:?xt=urn:btih:" + "b" * 40, "name": "Autre.720p", "provider": "A",
             "size_bytes": 500, "seeds": 2, "info_hash": "b" * 40},
        ])

    streams = client_with(handler).streams(603, "movie")
    assert len(streams) == 2
    best = next(s for s in streams if "Film" in s.title)
    assert best.seeders == 30
    assert best.source == "B"
    assert "A" in best.extra["also_on"]


def test_streams_dedup_by_name_and_size_without_hash():
    def handler(method, url, params=None, payload=None):
        return make_response([
            {"uri": "magnet:?xt=1", "name": "Film.1080p.WEB-DL", "provider": "A", "size_bytes": 1000, "seeds": 3},
            {"uri": "magnet:?xt=2", "name": "film 1080p web dl", "provider": "B", "size_bytes": 1000, "seeds": 9},
            {"uri": "magnet:?xt=3", "name": "Film.1080p.WEB-DL", "provider": "C", "size_bytes": 2000, "seeds": 99},
        ])

    streams = client_with(handler).streams(603, "movie")
    # meme nom normalise + meme taille -> agrege ; taille différente -> conserve
    assert len(streams) == 2
    by_name = [s for s in streams if s.size == 1000]
    assert len(by_name) == 1
    assert by_name[0].seeders == 9


def test_health_aggregates_system_providers_torrents():
    def handler(method, url, params=None, payload=None):
        if url.endswith("/api/system/info"):
            return make_response({"version": "0.0.1", "auth_required": False})
        if url.endswith("/api/providers"):
            return make_response([
                {"id": "a", "enabled": True},
                {"id": "b", "enabled": False},
                {"id": "c", "enabled": True},
            ])
        if url.endswith("/api/torrents"):
            return make_response({"torrents": [{"hash": "x"}, {"hash": "y"}]})
        raise AssertionError(url)

    h = client_with(handler).health()
    assert h == {"online": True, "version": "0.0.1", "providers_enabled": 2,
                 "providers_total": 3, "torrents_active": 2}


def test_health_offline_when_daemon_down():
    def handler(method, url, params=None, payload=None):
        raise requests.ConnectionError("down")

    h = client_with(handler).health()
    assert h["online"] is False
    assert h["providers_total"] == 0


def test_sort_episode_streams_absolute_number():
    """Le tri reconnaît le numéro absolu (anime) au même niveau que SxxEyy."""
    from pitare.daemon.client import TorrentResult, _sort_episode_streams

    rs = [
        TorrentResult(title="Naruto Pack Saison 2", uri="u1", seeders=900),
        TorrentResult(title="Naruto - 27 1080p", uri="u2", seeders=10),
        TorrentResult(title="Naruto S02E03 1080p", uri="u3", seeders=50),
    ]
    out = _sort_episode_streams(rs, 2, 3, "Naruto", absolute=27)
    assert out[0].uri in ("u2", "u3")  # SxxEyy ou absolu 27 en premier, pas le pack
    # rétrocompat : sans absolute, seul SxxEyy est prioritaire
    out2 = _sort_episode_streams(rs, 2, 3, "Naruto")
    assert out2[0].uri == "u3"


def test_sort_episode_streams_absolute_does_not_match_sxxeyy():
    """'S02E27' ne doit PAS être pris pour l'absolu 27 (E collé à un autre numéro)."""
    import re
    from pitare.daemon.client import TorrentResult, _sort_episode_streams

    rs = [
        TorrentResult(title="Naruto S02E27 1080p", uri="u1", seeders=99),  # PAS l'épisode absolu 27
        TorrentResult(title="Naruto - 27 1080p", uri="u2", seeders=1),
    ]
    out = _sort_episode_streams(rs, 2, 3, "Naruto", absolute=27)
    assert out[0].uri == "u2"


def test_streams_progressive_multi_merges_parallel_queries():
    """streams_progressive_multi lance les queries en parallèle, merge, dedup, trie.
    La query SxxEyy est toujours lancée."""
    def handler(method, url, params=None, payload=None):
        assert url.endswith("/api/search/torrents")
        q = params["query"]
        if "S01E02" in q:
            return make_response({"streams": [{"title": "Naruto S01E02 1080p", "seeders": 50, "size_bytes": 100, "uri": "magnet:?a"}]})
        if "- 5" in q:
            return make_response({"streams": [{"title": "Naruto - 05 1080p", "seeders": 30, "size_bytes": 100, "uri": "magnet:?b"}]})
        return make_response({"streams": []})

    c = client_with(handler)
    out = c.streams_progressive_multi("Naruto", 1, 2, absolute=5)
    uris = {r.uri for r in out}
    assert "magnet:?a" in uris and "magnet:?b" in uris
    queries = [call[2]["query"] for call in c._session.calls]
    assert any("S01E02" in q for q in queries), queries
    # SxxEyy en tête du tri
    assert out[0].uri == "magnet:?a"


def test_streams_progressive_multi_cancel_event_emits_nothing():
    """cancel_event posé : aucun streams_cb émis après annulation, retour propre."""
    import threading

    def handler(method, url, params=None, payload=None):
        return make_response({"streams": [{"title": "x", "seeders": 1, "size_bytes": 1, "uri": "magnet:?z"}]})

    c = client_with(handler)
    ev = threading.Event()
    ev.set()  # déjà annulé avant le lancement
    emitted = []
    out = c.streams_progressive_multi("Naruto", 1, 2, streams_cb=emitted.append, cancel_event=ev)
    assert out == []
    assert emitted == []


def test_streams_progressive_multi_one_query_failing_does_not_fail_others():
    """Une query qui plante (exception non DaemonError) ne fait pas échouer les autres."""
    def handler(method, url, params=None, payload=None):
        q = params["query"]
        if "S01E02" in q:
            return make_response({"streams": [{"title": "Naruto S01E02", "seeders": 9, "size_bytes": 1, "uri": "magnet:?ok"}]})
        raise AssertionError("route inconnue simulée")

    c = client_with(handler)
    out = c.streams_progressive_multi("Naruto", 1, 2)
    assert [r.uri for r in out] == ["magnet:?ok"]


def test_streams_progressive_multi_all_fail_generic_raises():
    """Si aucune query ne répond (exceptions génériques), DaemonError est levée."""
    def handler(method, url, params=None, payload=None):
        raise AssertionError("tout plante")

    c = client_with(handler)
    with pytest.raises(DaemonError):
        c.streams_progressive_multi("Naruto", 1, 2)


def test_streams_progressive_multi_alt_titles():
    def handler(method, url, params=None, payload=None):
        q = params["query"]
        if q.startswith("Naruto EN"):
            return make_response({"streams": [{"title": "Naruto EN S01E02", "seeders": 5, "size_bytes": 1, "uri": "magnet:?en"}]})
        return make_response({"streams": []})

    c = client_with(handler)
    out = c.streams_progressive_multi("Naruto", 1, 2, alt_titles=["Naruto EN"])
    assert any(r.uri == "magnet:?en" for r in out)
    queries = [call[2]["query"] for call in c._session.calls]
    assert "Naruto EN S01E02" in queries


def test_streams_progressive_multi_all_fail_raises():
    def handler(method, url, params=None, payload=None):
        return make_response({}, status=500)

    c = client_with(handler)
    with pytest.raises(DaemonError):
        c.streams_progressive_multi("X", 1, 1)


def test_sort_episode_streams_filters_other_episodes():
    """Les torrents d'un AUTRE épisode (SxxEyy différent, numéro isolé différent)
    sont écartés ; les packs sans marqueur d'épisode restent."""
    from pitare.daemon.client import TorrentResult, _sort_episode_streams

    rs = [
        TorrentResult(title="Serie demo S01E02 1080p", uri="u1", seeders=100),
        TorrentResult(title="Serie demo - The Final Season - 27 VOSTFR", uri="u2", seeders=67),
        TorrentResult(title="Serie demo S03E01 1080p", uri="u3", seeders=50),
        TorrentResult(title="Serie demo Saison 1 complete 1080p", uri="u4", seeders=30),
        TorrentResult(title="Serie demo 2026 1080p BluRay", uri="u5", seeders=10),  # année : pas un épisode
    ]
    out = _sort_episode_streams(rs, 1, 2, "Serie demo")
    uris = [r.uri for r in out]
    assert "u1" in uris and "u4" in uris and "u5" in uris
    assert "u2" not in uris and "u3" not in uris
    assert out[0].uri == "u1"  # l'épisode exact en premier


def test_sort_episode_streams_filter_fallback_keeps_all():
    """Si tout est en conflit d'épisode, on garde la liste (mieux que rien)."""
    from pitare.daemon.client import TorrentResult, _sort_episode_streams

    rs = [
        TorrentResult(title="Serie demo S03E01 1080p", uri="u1", seeders=5),
        TorrentResult(title="Serie demo S04E02 1080p", uri="u2", seeders=3),
    ]
    out = _sort_episode_streams(rs, 1, 2, "Serie demo")
    assert len(out) == 2


def test_episode_conflict_absolute_number():
    """Le numéro absolu demandé n'est pas un conflit ('- 27' pour épisode 27)."""
    from pitare.daemon.client import _episode_conflict

    assert not _episode_conflict("Naruto - 27 1080p", 2, 3, absolute=27)
    assert _episode_conflict("Naruto - 28 1080p", 2, 3, absolute=27)
    assert _episode_conflict("Naruto S02E27 1080p", 2, 3, absolute=None)
    assert not _episode_conflict("Naruto S02E03 1080p", 2, 3, absolute=27)
    assert not _episode_conflict("Naruto Saison 2 Complete", 2, 3, absolute=27)
    assert not _episode_conflict("Naruto 2026 1080p WEB-DL", 2, 3, absolute=27)


def test_episode_cell_label():
    """Colonne Épisode : SxxEyy exact -> ('S02E03', True) ; numéro absolu égal à
    l'épisode demandé -> normalisé en SxxE03 exact ; autre marqueur -> brut, non exact."""
    from pitare.daemon.client import episode_cell_label

    assert episode_cell_label("Shingeki no Kyojin S02E03 1080p", 2, 3, 28) == ("S02E03", True)
    # sans contexte de saison, "S2 - 28" reste un marqueur brut non exact
    assert episode_cell_label("Shingeki no Kyojin S2 - 28 [1080p]", 2, 3, 28) == ("#28", False)
    # avec episode_count de la saison (12 < 28) : c'est un numéro absolu -> exact
    assert episode_cell_label("Shingeki no Kyojin S2 - 28 [1080p]", 2, 3, 28, season_episode_count=12) == ("S02E03", True)
    # "Final Season" résolue via last_season=4 : autre saison -> marqueur brut non exact
    assert episode_cell_label("Shingeki no Kyojin - The Final Season - 27 [1080p]", 2, 2, 27, last_season=4) == ("#27", False)
    assert episode_cell_label("Shingeki no Kyojin S2 - 27 [1080p]", 2, 3, 28) == ("#27", False)
    assert episode_cell_label("Shingeki no Kyojin S03E01 1080p", 2, 3, 28) == ("S03E01", False)
    assert episode_cell_label("Shingeki no Kyojin Saison 2 complete", 2, 3, 28) == ("", False)
    assert episode_cell_label("Film 2026 1080p WEB-DL", 2, 3, 28) == ("", False)


def test_episode_conflict_mentioned_season():
    """Une saison explicitement mentionnée et différente de la saison demandée
    fait conflit ('The Final Season - 27' pour S02E02, last_season=4)."""
    from pitare.daemon.client import _episode_conflict, _mentioned_season

    assert _mentioned_season("Shingeki no Kyojin - The Final Season - 27", last_season=4) == 4
    assert _mentioned_season("Shingeki no Kyojin Season 2 - 27") == 2
    assert _mentioned_season("Shingeki no Kyojin S2 - 27") == 2
    assert _mentioned_season("Shingeki no Kyojin S02E03 1080p") is None  # SxxEyy n'est pas une mention de saison
    assert _episode_conflict("Shingeki no Kyojin - The Final Season - 27 VOSTFR", 2, 2, 27, last_season=4)
    assert not _episode_conflict("Shingeki no Kyojin - 27 [1080p]", 2, 2, 27)  # absolu global = exact
    # "S2 - 27" avec S2 = 12 épisodes : 27 > 12 -> numéro absolu 27 = S02E02 -> pas de conflit
    assert not _episode_conflict("Shingeki no Kyojin S2 - 27 [1080p]", 2, 2, 27, season_episode_count=12)
    # "S2 - 28" = absolu 28 = S02E03, pas S02E02 -> conflit
    assert _episode_conflict("Shingeki no Kyojin S2 - 28 [1080p]", 2, 2, 27, season_episode_count=12)


def test_streams_progressive_multi_emits_partial_ndjson():
    """streams_progressive_multi forward les events NDJSON 'streams' partiels :
    streams_cb est appelé avec du contenu AVANT la fin de la recherche."""
    import json as _json

    class NDResp:
        status_code = 200
        headers = {"Content-Type": "application/x-ndjson"}
        def __init__(self, lines): self._lines = lines
        def iter_lines(self, decode_unicode=True):
            for ln in self._lines:
                yield ln

    class Sess:
        def request(self, method, url, params=None, **kw):
            assert url.endswith("/api/search/torrents")
            if "S01E02" in params["query"]:
                return NDResp([
                    _json.dumps({"type": "streams", "streams": [
                        {"uri": "magnet:?xt=urn:btih:" + "a" * 40, "name": "Naruto S01E02 1080p", "seeds": 5, "info_hash": "a" * 40}]}),
                    _json.dumps({"type": "results", "streams": []}),
                ])
            return NDResp([_json.dumps({"type": "results", "streams": []})])

    c = ElementumClient(session=Sess())
    partials = []
    out = c.streams_progressive_multi("Naruto", 1, 2, streams_cb=lambda s: partials.append(list(s)))
    assert partials and partials[0], "au moins un partiel avec du contenu avant la fin"
    assert any(r.title == "Naruto S01E02 1080p" for r in out)


def test_lang_injected_on_api_get_when_set():
    seen = {}

    def handler(method, url, params=None, payload=None):
        seen.update(params or {})
        return make_response({"items": []})

    c = client_with(handler)
    c.set_lang("fr")
    c.search("matrix", "movie")
    assert seen.get("lang") == "fr"


def test_lang_not_sent_by_default_and_not_on_post_or_non_api():
    seen = []

    def handler(method, url, params=None, payload=None):
        seen.append((method, url, dict(params or {})))
        return make_response({"items": []} if "search" in url else {})

    c = client_with(handler)
    c.search("matrix", "movie")
    assert "lang" not in seen[-1][2]
    c.set_lang("en")
    c._post("api/watched/movie", {"tmdb_id": 1})
    assert "lang" not in seen[-1][2]  # POST non concerne
    c._get("status")
    assert "lang" not in seen[-1][2]  # hors prefixe api/ non concerne
    c.search("matrix", "movie", page=2)
    assert seen[-1][2]["lang"] == "en" and seen[-1][2]["page"] == 2


def test_lang_does_not_override_explicit_param():
    seen = {}

    def handler(method, url, params=None, payload=None):
        seen.update(params or {})
        return make_response({"items": []})

    c = client_with(handler)
    c.set_lang("fr")
    c._get("api/search", params={"query": "x", "type": "movie", "lang": "de"})
    assert seen["lang"] == "de"


def test_movie_detail_path():
    def handler(method, url, params=None, payload=None):
        assert url.endswith("/api/movies/603")
        return make_response({"tmdb_id": 603, "runtime": 136})
    assert client_with(handler).movie(603)["runtime"] == 136


def test_person_and_credits_paths():
    urls = []
    def handler(method, url, params=None, payload=None):
        urls.append(url)
        return make_response({"movies": [], "shows": []})
    c = client_with(handler)
    c.person(6384)
    c.person_credits(6384)
    assert urls[0].endswith("/api/people/6384")
    assert urls[1].endswith("/api/people/6384/credits")


def test_genres_kind_mapping():
    def handler(method, url, params=None, payload=None):
        assert url.endswith("/api/shows/genres")
        return make_response([{"id": 18, "name": "Drame"}])
    assert client_with(handler).genres("shows") == [{"id": 18, "name": "Drame"}]


def test_trakt_chart_maps_media_items():
    def handler(method, url, params=None, payload=None):
        assert url.endswith("/api/trakt/movies/lists/trending")
        assert params["page"] == 2
        return make_response({"items": [{"type": "movie", "tmdb_id": 603, "title": "Matrix", "year": 1999,
                                         "overview": "", "poster": None, "backdrop": None, "rating": 8.2, "genres": []}]})
    out = client_with(handler).trakt("movies", "trending", page=2)
    assert out[0].title == "Matrix" and out[0].extra["tmdb_id"] == 603 and out[0].media_type == "movie"


def test_library_list_add_remove():
    calls = []
    def handler(method, url, params=None, payload=None):
        calls.append((method, url, payload))
        return make_response({"items": []}, status=204 if method in ("POST", "DELETE") else 200)
    c = client_with(handler)
    c.library_list("shows")
    c.library_add("movies", 603)
    c.library_remove("movies", 603)
    assert calls[0][1].endswith("/api/library/shows")
    assert calls[1][0] == "POST" and calls[1][1].endswith("/api/library/movies/603")
    assert calls[2][0] == "DELETE" and calls[2][1].endswith("/api/library/movies/603")


def test_mark_watched_unwatched_payload():
    calls = []
    def handler(method, url, params=None, payload=None):
        calls.append((method, url, payload))
        return make_response({}, status=204)
    c = client_with(handler)
    c.mark_watched("episode", 1396, season=2, episode=5)
    c.mark_unwatched("movie", 603)
    assert calls[0][0] == "POST" and calls[0][1].endswith("/api/watched/episode")
    assert calls[0][2] == {"tmdb_id": 1396, "season": 2, "episode": 5}
    assert calls[1][0] == "DELETE" and calls[1][1].endswith("/api/watched/movie") and calls[1][2] == {"tmdb_id": 603}


def test_next_up_path():
    def handler(method, url, params=None, payload=None):
        assert url.endswith("/api/tracker/shows/progress")
        return make_response({"items": [{"show": {"tmdb_id": 1399}, "season": 3, "episode": 1}]})
    out = client_with(handler).next_up()
    assert out[0]["season"] == 3


def test_list_supports_year_and_limit():
    def handler(method, url, params=None, payload=None):
        assert url.endswith("/api/movies/lists/by_genre")
        assert params["genre"] == 28 and params["year"] == 2013 and params["limit"] == 100 and params["page"] == 3
        return make_response({"items": []})
    client_with(handler).list("movies", "by_genre", genre=28, year=2013, page=3, limit=100)

def _routed_client(routes):
    """client_with avec un handler route par suffixe d'URL -> payload ou (status, payload)."""

    def handler(method, url, params=None, payload=None):
        for suffix, resp in routes.items():
            if url.endswith(suffix):
                if isinstance(resp, tuple):
                    status, body = resp
                    return make_response(body, status=status)
                return make_response(resp)
        raise AssertionError(f"URL inattendue: {url}")

    return client_with(handler)


def test_daemon_error_carries_status():
    client = _routed_client({"/api/movies/lists/popular": (404, {"error": "not found"})})
    with pytest.raises(DaemonError) as exc:
        client.list("movies", "popular")
    assert exc.value.status == 404


def test_list_page_keeps_pagination_meta():
    client = _routed_client({"/api/movies/lists/popular": {
        "items": [{"title": "A", "type": "movie"}],
        "page": 2, "limit": 100, "total_pages": 9, "total_results": 850,
    }})
    page = client.list_page("movies", "popular", page=2, limit=100)
    assert page.total_pages == 9 and page.total_results == 850 and page.page == 2 and page.limit == 100
    assert [r.title for r in page.items] == ["A"]


def test_search_page_passes_limit_and_parses_meta():
    client = _routed_client({"/api/search": {
        "items": [{"title": "Matrix", "type": "movie"}],
        "page": 1, "limit": 20, "total_pages": 3, "total_results": 55,
    }})
    page = client.search_page("matrix", media_type="movie", page=1, limit=20)
    assert page.items[0].extra["title"] == "Matrix" and page.total_pages == 3
    sent = client._session.calls[-1][2]  # FakeSession.calls = [(method, url, params, json)]
    assert sent["limit"] == 20 and sent["type"] == "movie" and sent["query"] == "matrix"


def test_search_page_defaults_to_movie_when_type_unknown():
    client = _routed_client({"/api/search": {"items": [], "page": 1, "limit": 20, "total_pages": 0, "total_results": 0}})
    client.search_page("x", media_type="nimportequoi")
    assert client._session.calls[-1][2]["type"] == "movie"


def test_discover_page_404_raises_with_status_404():
    client = _routed_client({"/api/movies/discover": (404, {"error": "not found"})})
    with pytest.raises(DaemonError) as exc:
        client.discover_page("movies", params={"with_genres": "28"})
    assert exc.value.status == 404


def test_discover_page_builds_query_params():
    client = _routed_client({"/api/movies/discover": {"items": [], "page": 1, "limit": 100, "total_pages": 0, "total_results": 0}})
    client.discover_page("movies", params={"with_genres": "28|12", "sort_by": "vote_average.desc", "vote_average.gte": None, "empty": ""}, page=1, limit=100)
    sent = client._session.calls[-1][2]
    assert sent["with_genres"] == "28|12" and sent["sort_by"] == "vote_average.desc"
    assert sent["page"] == 1 and sent["limit"] == 100
    assert "vote_average.gte" not in sent and "empty" not in sent  # None/empty filtres


def test_discover_params_returns_caps():
    client = _routed_client({"/api/discover/params": {
        "movies": ["with_genres", "with_cast"],
        "shows": ["with_genres", "with_keywords", "air_date.gte"],
    }})
    caps = client.discover_params()
    assert "with_keywords" in caps["shows"] and "air_date.gte" in caps["shows"]
    assert "with_cast" in caps["movies"]


def test_discover_params_404_returns_empty_dict():
    client = _routed_client({"/api/discover/params": (404, {"error": "not found"})})
    assert client.discover_params() == {}


def test_discover_params_other_error_raises():
    client = _routed_client({"/api/discover/params": (500, {"error": "boom"})})
    with pytest.raises(DaemonError):
        client.discover_params()


def test_list_and_search_still_return_plain_lists():
    def handler(method, url, params=None, payload=None):
        if url.endswith("/api/movies/lists/popular"):
            return make_response({"items": [{"title": "A", "type": "movie"}], "page": 1, "limit": 100, "total_pages": 1, "total_results": 1})
        if url.endswith("/api/search"):
            return make_response({"items": [{"title": f"R-{params['type']}", "type": params["type"]}]})
        raise AssertionError(url)

    c = client_with(handler)
    assert [r.title for r in c.list("movies", "popular")] == ["A"]
    both = c.search("b")  # media_type=None -> movie ET show, fusionnes
    assert [r.media_type for r in both] == ["movie", "show"]


def test_title_score_ignores_accents():
    from pitare.daemon.client import _title_score
    assert _title_score("Opération Kaboul", "Operation Kaboul 2026 HDRip") == 1.0
    assert _title_score("Dune", "Dune 2021 1080p") == 1.0
    assert _title_score("Dune", "Inception 2010 1080p") == 0.0
    # sans repli ascii, "Élève" se découpe en tokens < 3 lettres -> score 0 ; avec repli -> 1.0
    assert _title_score("Élève", "Eleve 2020 1080p") == 1.0


def test_sort_movie_streams_alt_titles_and_year_bonus():
    from pitare.daemon.client import TorrentResult, _sort_movie_streams

    def r(title, seeds=0):
        return TorrentResult(title=title, uri="magnet:?xt=urn:btih:" + "a" * 40, seeders=seeds)

    res = [r("Random junk 1080p", 999), r("Operation Kaboul 2025 1080p", 10), r("Operation Kaboul 1080p", 50)]
    out = _sort_movie_streams(res, "Opération Kaboul", alt_titles=["Operation Kaboul"], year=2025)
    assert out[0].title.startswith("Operation Kaboul 2025")  # score 1 + bonus année, malgré moins de seeds
    assert out[1].title.startswith("Operation Kaboul 1080p")
    assert out[-1].title.startswith("Random junk")  # bruit repoussé en bas, jamais supprimé


def test_sort_movie_streams_signature_compatible_sans_alt():
    from pitare.daemon.client import TorrentResult, _sort_movie_streams
    res = [TorrentResult(title="Junk", uri="u1", seeders=5), TorrentResult(title="Dune 2021", uri="u2", seeders=1)]
    out = _sort_movie_streams(res, "Dune")  # appel historique à 2 args
    assert out[0].title == "Dune 2021"


def test_search_movies_progressive_merges_raw_queries_and_native_streams():
    from pitare.daemon.client import TorrentResult

    c = client_with(lambda m, u, params=None, payload=None: make_response({}))

    def fake_search(query, progress_cb=None, streams_cb=None, providers_cb=None):
        if "2025" in query:
            res = [TorrentResult(title="Operation Kaboul 2025 1080p", uri="magnet:?xt=urn:btih:" + "b" * 40,
                                 seeders=10, extra={"info_hash": "b" * 40})]
        else:
            res = [TorrentResult(title="Junk release 1080p", uri="magnet:?xt=urn:btih:" + "c" * 40,
                                 seeders=99, extra={"info_hash": "c" * 40})]
        if streams_cb:
            streams_cb(res)
        return res

    c.search_torrents = fake_search
    c.movie = lambda tmdb_id, lang=None: (
        {"title": "Operation Kabul", "original_title": "Sárkányok Kabul felett"}
        if lang is None else {"title": "Operation Kabul"}
    )
    # route native /api/movies/{id}/streams : un pertinent + un doublon du raw (même info_hash)
    c.streams = lambda tmdb_id, media_type="movie", **kw: [
        TorrentResult(title="Operation Kabul (2026) HDRip 720p", uri="magnet:?xt=urn:btih:" + "b" * 40,
                      seeders=677, extra={"info_hash": "b" * 40}),
        TorrentResult(title="Operation Kabul 2026 1080p", uri="magnet:?xt=urn:btih:" + "d" * 40,
                      seeders=400, extra={"info_hash": "d" * 40}),
    ]
    emissions = []
    out = c.search_movies_progressive(1481600, "Opération Kaboul", year=2025,
                                      streams_cb=lambda s: emissions.append(list(s)))
    hashes = [r.extra.get("info_hash") for r in out]
    assert len(out) == len(set(hashes)) == 3  # b*40 partagé raw+natif dédupliqué
    assert emissions, "émissions progressives attendues"
    assert out[0].extra.get("info_hash") == "b" * 40  # pertinent (score alt titre + 677 seeds) d'abord
    assert out[-1].title == "Junk release 1080p"  # bruit en bas


def test_search_movies_progressive_all_fail_raises():
    c = client_with(lambda m, u, params=None, payload=None: make_response({}))

    def boom(query, progress_cb=None, streams_cb=None, providers_cb=None):
        raise DaemonError("down")

    c.search_torrents = boom
    c.movie = lambda tmdb_id, lang=None: (_ for _ in ()).throw(DaemonError("down"))
    c.streams = lambda *a, **kw: (_ for _ in ()).throw(DaemonError("down"))
    with pytest.raises(DaemonError):
        c.search_movies_progressive(1, "X", year=2020)


def test_title_score_is_token_based_not_substring():
    from pitare.daemon.client import _title_score

    assert _title_score("The", "Another 2020 1080p") == 0.0   # avant : 1.0 (sous-chaîne de "another")
    assert _title_score("Her", "Where 2023 1080p") == 0.0     # avant : 1.0 (sous-chaîne de "where")
    assert _title_score("It", "It 2017 1080p BluRay") == 1.0   # token court conservé (avant : 0.0)


def test_title_score_partial_match():
    from pitare.daemon.client import _title_score

    # 2 tokens sur 3 présents -> 2/3
    assert abs(_title_score("Attack on Titan", "Attack Titan 1080p") - 2 / 3) < 1e-9


def test_movie_sort_year_bonus_only_when_title_matches():
    from pitare.daemon.client import TorrentResult, _sort_movie_streams

    junk = TorrentResult(title="Random junk 2017 1080p", uri="magnet:?xt=urn:btih:aaaa", seeders=999)
    good = TorrentResult(title="It 2017 1080p BluRay", uri="magnet:?xt=urn:btih:bbbb", seeders=2)
    out = _sort_movie_streams([junk, good], "It", year=2017)
    assert out[0].title.startswith("It 2017")  # avant : junk (999 seeds + bonus année)


def test_episode_sort_title_first_not_exact_first():
    """Un SxxEyy exact d'une AUTRE série ne doit pas passer devant le bon média :
    le score de titre prime sur le marqueur d'épisode."""
    from pitare.daemon.client import TorrentResult, _sort_episode_streams

    wrong_show = TorrentResult(title="Zeta News S01E02 1080p", uri="magnet:?xt=urn:btih:cccc", seeders=500)
    right_pack = TorrentResult(title="My Show S01 COMPLETE 1080p", uri="magnet:?xt=urn:btih:dddd", seeders=10)
    out = _sort_episode_streams([wrong_show, right_pack], 1, 2, "My Show")
    assert out[0].title.startswith("My Show")  # avant : wrong_show (SxxEyy exact en premier)


def test_pick_autoplay_stream_rejects_wrong_show():
    """Garde auto-next : jamais de lecture automatique d'un torrent hors-sujet,
    même s'il porte le bon marqueur SxxEyy."""
    from pitare.daemon.client import TorrentResult, pick_autoplay_stream

    wrong = TorrentResult(title="Zeta News S01E02 1080p", uri="magnet:?xt=urn:btih:eeee", seeders=500)
    assert pick_autoplay_stream([wrong], "Breaking Bad", 1, 2) is None
    good = TorrentResult(title="Breaking Bad S01E02 1080p", uri="magnet:?xt=urn:btih:ffff", seeders=3)
    assert pick_autoplay_stream([good], "Breaking Bad", 1, 2) is good


def test_pick_autoplay_stream_rejects_no_episode_marker():
    from pitare.daemon.client import TorrentResult, pick_autoplay_stream

    pack = TorrentResult(title="Breaking Bad S01 COMPLETE 1080p", uri="magnet:?xt=urn:btih:abcd", seeders=900)
    assert pick_autoplay_stream([pack], "Breaking Bad", 1, 2) is None  # pas de S01E02 -> pas d'auto-next


def test_sort_movie_streams_tie_break_quality_before_seeders():
    """À score de titre égal, la qualité prime sur les seeders (4K > 1080p > 720p) :
    l'ordre affiché reflète la pertinence, pas le nombre de seeders."""
    from pitare.daemon.client import TorrentResult, _sort_movie_streams

    q4k = TorrentResult(title="Dune 2021 2160p", uri="u1", quality="2160p", seeders=3)
    q720 = TorrentResult(title="Dune 2021 720p", uri="u2", quality="720p", seeders=900)
    q1080 = TorrentResult(title="Dune 2021 1080p", uri="u3", quality="1080p", seeders=10)
    out = _sort_movie_streams([q720, q1080, q4k], "Dune", year=2021)
    assert [r.uri for r in out] == ["u1", "u3", "u2"]


def test_sort_episode_streams_tie_break_quality_before_seeders():
    """Épisode : même score de titre et même exactitude -> qualité d'abord, seeders ensuite."""
    from pitare.daemon.client import TorrentResult, _sort_episode_streams

    q4k = TorrentResult(title="Naruto S02E03 2160p", uri="u1", quality="4K", seeders=1)
    q720 = TorrentResult(title="Naruto S02E03 720p", uri="u2", quality="720p", seeders=500)
    out = _sort_episode_streams([q720, q4k], 2, 3, "Naruto")
    assert [r.uri for r in out] == ["u1", "u2"]


def test_rank_torrents_tie_break_quality_before_seeders():
    """Recherche brute : même pertinence à la requête -> qualité d'abord."""
    from pitare.daemon.client import TorrentResult, rank_torrents

    q720 = TorrentResult(title="My Movie 2024 720p", uri="u1", quality="720p", seeders=800)
    q1080 = TorrentResult(title="My Movie 2024 1080p", uri="u2", quality="1080p", seeders=5)
    out = rank_torrents("My Movie 2024", [q720, q1080])
    assert [r.uri for r in out] == ["u2", "u1"]


def test_rank_torrents_orders_by_relevance_then_seeders():
    """rank_torrents : la pertinence à la requête prime sur les seeders."""
    from pitare.daemon.client import TorrentResult, rank_torrents

    off = TorrentResult(title="Completely unrelated 2019 1080p", uri="magnet:?xt=urn:btih:1111", seeders=900)
    on = TorrentResult(title="My Movie 2024 1080p BluRay", uri="magnet:?xt=urn:btih:2222", seeders=5)
    out = rank_torrents("My Movie 2024", [off, on])
    assert out[0].uri.endswith("2222")


def test_rank_torrents_detects_episode_marker():
    from pitare.daemon.client import TorrentResult, rank_torrents

    pack = TorrentResult(title="My Show S01 COMPLETE", uri="magnet:?xt=urn:btih:3333", seeders=800)
    ep = TorrentResult(title="My Show S01E02 1080p", uri="magnet:?xt=urn:btih:4444", seeders=2)
    out = rank_torrents("My Show S01E02", [pack, ep])
    assert out[0].uri.endswith("4444")


def test_search_torrents_ndjson_provider_events():
    """Patch 0009 : events provider_result + providers_summary -> providers_cb."""
    lines = [
        '{"type":"provider_result","id":"seedpool","status":"ok","count":2,"error":""}',
        '{"type":"provider_result","id":"zooqle","status":"timeout","count":0,"error":"context deadline exceeded"}',
        '{"type":"progress","done":2,"total":2,"waiting":[]}',
        '{"type":"results","streams":[]}',
        '{"type":"providers_summary","answered":1,"empty":0,"failed":["zooqle"]}',
    ]

    class StreamResp:
        status_code = 200
        headers = {"Content-Type": "application/x-ndjson"}

        def iter_lines(self, decode_unicode=False):
            return iter(lines)

    class StreamSession:
        def request(self, method, url, params=None, json=None, timeout=None, stream=False):
            return StreamResp()

    events = []
    client = ElementumClient(session=StreamSession())
    client.search_torrents("x", providers_cb=events.append)
    kinds = [e.get("type") for e in events]
    assert kinds == ["provider_result", "provider_result", "providers_summary"]
    assert events[1]["id"] == "zooqle" and events[1]["status"] == "timeout"
    assert events[-1]["failed"] == ["zooqle"]


def test_episode_conflict_wrong_series_same_episode():
    """Un torrent avec le BON SxxEyy mais aucun token du titre = une AUTRE série :
    c'est un conflit (c'est ce qui polluait les recherches, ex. Ranma 1/2 S01E18
    -> Cougar Town S01E18)."""
    from pitare.daemon.client import _episode_conflict

    assert _episode_conflict("Chicago Fire S01E18 1080p", 1, 18, 18, title="Ranma 1/2", alt_titles=["Ranma"])
    assert not _episode_conflict("[New-raws] RANMA S2 - 18 [1080p]", 1, 18, 18, title="Ranma 1/2", alt_titles=["Ranma"])
    assert not _episode_conflict("Ranma 1/2 S01E18 1080p", 1, 18, 18, title="Ranma 1/2")
    # sans titre fourni : comportement historique inchangé (pas de filtre titre)
    assert not _episode_conflict("Chicago Fire S01E18 1080p", 1, 18, 18)


def test_sort_episode_streams_filters_wrong_series_alt_titles_scored():
    from pitare.daemon.client import TorrentResult, _sort_episode_streams

    rs = [
        TorrentResult(title="Cougar Town S01E18 HDTV XviD-2HD", uri="u1", seeders=2686),
        TorrentResult(title="[New-raws] RANMA S2 - 18 [1080p] [NF].mkv", uri="u2", seeders=5),
        TorrentResult(title="Ranma 1/2 S01E18 1080p", uri="u3", seeders=3),
    ]
    out = _sort_episode_streams(rs, 1, 18, "Ranma 1/2", absolute=18, alt_titles=["Ranma ½", "Ranma"])
    uris = [r.uri for r in out]
    assert "u1" not in uris          # autre série écartée malgré le bon S01E18
    assert uris[0] in ("u2", "u3")   # les deux formes du bon titre en tête (score 1.0 + exact)
    assert set(uris) == {"u2", "u3"}


def test_title_score_acronym_match():
    """'GoT' matche 'Game of Thrones' via l'acronyme des initiales (>= 2 tokens)."""
    from pitare.daemon.client import _title_score, _episode_conflict

    assert _title_score("Game of Thrones", "GoT.S01E02.1080p") >= 0.8
    assert not _episode_conflict("GoT.S01E02.1080p", 1, 2, None, title="Game of Thrones")
    # acronyme non présent -> toujours 0 (mauvaise série)
    assert _episode_conflict("Cougar Town S01E02 1080p", 1, 2, None, title="Game of Thrones")


def test_title_score_ignores_single_digit_tokens():
    """'Ranma 1/2' : les tokens '1'/'2' ne doivent pas matcher le '1' de '[eztv]1'."""
    from pitare.daemon.client import _title_score, _episode_conflict

    assert _title_score("Ranma 1/2", "Cougar Town S01E18 [eztv]1") == 0.0
    assert _title_score("Ranma 1/2", "[New-raws] RANMA S2 - 18 [1080p]") > 0
    assert _episode_conflict("Cougar Town S01E18 HDTV XviD-2HD [eztv]1", 1, 18, 18,
                            title="Ranma 1/2", alt_titles=["Ranma"])


def test_episode_conflict_e34_marker_other_series():
    """' E34' doit être reconnu comme marqueur d'épisode : un nom d'AUTRE série
    avec ce marqueur et aucun token du titre est un conflit (capture Ranma S01E34 :
    'Jeong Do Jeon E34 ...', 'The Legendary Witch E34 ...' à 2256 seeds)."""
    from pitare.daemon.client import _episode_conflict

    assert _episode_conflict(
        "Jeong Do Jeon E34 2014-05-04 HDTV H264 720p-WITH [CTRG]",
        1, 34, 34, title="Ranma1/2", alt_titles=["Ranma ½", "Ranma"])
    assert _episode_conflict(
        "The Legendary Witch E34 150215 HDTV H264 720p-WITH1",
        1, 34, 34, title="Ranma1/2", alt_titles=["Ranma ½", "Ranma"])
    assert _episode_conflict(
        "The Woman Who Married Three Times E34 2014-03-09 HDTV H264 720p",
        1, 34, 34, title="Ranma1/2", alt_titles=["Ranma ½", "Ranma"])
    # 'E27' pour un épisode 34 reste un conflit de numéro
    assert _episode_conflict("Naruto E27 1080p", 1, 34, 34, title="Ranma1/2")
    # date '2014-05-04' : PAS un numéro d'épisode
    assert not _episode_conflict("Some Movie 2014-05-04 1080p", 1, 34, 34, title="Some Movie")


def test_episode_cell_label_bracketed_anime_number():
    """Format fansub '[34]' : reconnu comme l'épisode demandé (label exact),
    '(1080p)' non reconnu, '[2024]' (année) non reconnu, '[01-12]' (pack) non reconnu."""
    from pitare.daemon.client import episode_cell_label

    assert episode_cell_label("[Nekomoe kissaten][Ranma ½ 2024][34](1080p)[JPSC]",
                              1, 34, 34) == ("S01E34", True)
    assert episode_cell_label("(1080p) Blu-ray", 1, 34, 34) == ("", False)
    assert episode_cell_label("Movie [2024] 1080p", 1, 34, 34) == ("", False)
    assert episode_cell_label("Pack [01-12] 1080p", 1, 34, 34) == ("", False)


def test_title_score_glued_fraction_title():
    """Le titre TMDB réel est 'Ranma1/2' (sans espace) : il doit scorer comme 'Ranma 1/2'."""
    from pitare.daemon.client import _title_score

    good = "[Nekomoe kissaten][Ranma ½ 2024][34](1080p)[JPSC]"
    assert _title_score("Ranma1/2", good) == 1.0
    assert _title_score("Ranma 1/2", good) == 1.0
    assert _title_score("Ranma1/2", "Jeong Do Jeon E34 2014-05-04 HDTV 720p-WITH [CTRG]") == 0.0


def test_sort_episode_streams_ranma_e34_capture_regression():
    """Repro exacte de la capture utilisateur (Ranma 1/2, S01E34, absolute=34) :
    les résultats hors sujet 'E34' sont écartés, le fansub Ranma est en tête."""
    from pitare.daemon.client import TorrentResult, _sort_episode_streams

    rs = [
        TorrentResult(title="Jeong Do Jeon E34 2014-05-04 HDTV H264 720p-WITH [CTRG]", uri="j1", seeders=2256),
        TorrentResult(title="The Legendary Witch E34 150215 HDTV H264 720p-WITH1", uri="j2", seeders=1435),
        TorrentResult(title="The Woman Who Married Three Times E34 2014-03-09 HDTV H264 720p", uri="j3", seeders=735),
        TorrentResult(title="[Nekomoe kissaten][Ranma ½ 2024][34](1080p)[JPSC]", uri="g1", seeders=53),
        TorrentResult(title="Голодные игры: Сойка-пересмешница. Часть I 1080p", uri="j4", seeders=17),
    ]
    out = _sort_episode_streams(rs, 1, 34, "Ranma1/2", absolute=34,
                                alt_titles=["Ranma ½", "Ranma", "らんま1/2"])
    uris = [r.uri for r in out]
    assert "j1" not in uris and "j2" not in uris and "j3" not in uris
    assert uris[0] == "g1"


def test_anime_tmdb_params_defaults():
    from pitare.daemon.client import anime_tmdb_params

    p = anime_tmdb_params()
    assert p == {"with_genres": "16", "with_keywords": "210024", "sort_by": "popularity.desc"}
    assert "vote_count.gte" not in p  # plus de filtre sur le nombre de votes (2026-12-14)


def test_anime_tmdb_params_air_days_and_origins():
    import datetime

    from pitare.daemon.client import anime_tmdb_params

    today = datetime.date.today()
    p = anime_tmdb_params(air_days=30, sort="vote_average.desc", origins=["fr", "CN"])
    assert p["air_date.gte"] == str(today - datetime.timedelta(days=30))
    assert p["air_date.lte"] == str(today)
    assert "vote_count.gte" not in p
    assert p["sort_by"] == "vote_average.desc"
    assert p["with_keywords"] == "210024"
    assert p["anime_pool"] == "FR,CN"  # pool OR : keyword 210024 OR (genre 16 + origines)


def test_anime_tmdb_params_no_origins_no_pool():
    from pitare.daemon.client import anime_tmdb_params

    assert "anime_pool" not in anime_tmdb_params(origins=[])
    assert "anime_pool" not in anime_tmdb_params(origins=None)


def test_daemon_manager_clears_stale_lockfile(tmp_path):
    """.lockfile avec un PID mort (kill/crash) : supprimé avant de relancer le daemon."""
    from pitare.daemon.manager import DaemonManager
    c = ElementumClient(port=65220, session=FakeSession(lambda *a, **k: make_response({})))
    work = tmp_path / "daemon"
    work.mkdir()
    lock = work / ".lockfile"
    lock.write_text("999999999")  # PID inexistant
    m = DaemonManager(c, "elementum", work_dir=work)
    m._clear_stale_lockfile()
    assert not lock.exists()


def test_daemon_manager_keeps_lockfile_of_living_pid(tmp_path):
    """.lockfile avec un PID vivant (le process courant) : conservé."""
    import os
    from pitare.daemon.manager import DaemonManager
    c = ElementumClient(port=65220, session=FakeSession(lambda *a, **k: make_response({})))
    work = tmp_path / "daemon"
    work.mkdir()
    lock = work / ".lockfile"
    lock.write_text(str(os.getpid()))
    m = DaemonManager(c, "elementum", work_dir=work)
    m._clear_stale_lockfile()
    assert lock.exists()


def test_daemon_manager_clears_garbage_lockfile(tmp_path):
    """.lockfile illisible (pas un PID) : supprimé, il bloquerait ensureSingleInstance."""
    from pitare.daemon.manager import DaemonManager
    c = ElementumClient(port=65220, session=FakeSession(lambda *a, **k: make_response({})))
    work = tmp_path / "daemon"
    work.mkdir()
    lock = work / ".lockfile"
    lock.write_text("not-a-pid")
    m = DaemonManager(c, "elementum", work_dir=work)
    m._clear_stale_lockfile()
    assert not lock.exists()


def test_daemon_manager_stop_clears_lockfile_of_killed_daemon(tmp_path):
    """Après TerminateProcess, stop() doit retirer le lock laissé par le daemon tué."""
    from pitare.daemon.manager import DaemonManager

    class FakeProcess:
        def __init__(self):
            self.terminated = False

        def poll(self):
            return 0 if self.terminated else None

        def terminate(self):
            self.terminated = True

        def wait(self, timeout=None):
            return 0

    c = ElementumClient(port=65220, session=FakeSession(lambda *a, **k: make_response({})))
    work = tmp_path / "daemon"
    work.mkdir()
    lock = work / ".lockfile"
    lock.write_text("999999999")  # PID du daemon maintenant mort
    m = DaemonManager(c, "elementum", work_dir=work)
    process = FakeProcess()
    m._process = process
    m.stop()
    assert process.terminated
    assert not lock.exists(), "lockfile stale laissé après un stop() normal sous Windows"


def test_daemon_manager_stop_keeps_lockfile_of_living_external_daemon(tmp_path):
    """Un daemon externe vivant (non possédé par ce manager) ne doit pas perdre son lock."""
    import os
    from pitare.daemon.manager import DaemonManager

    c = ElementumClient(port=65220, session=FakeSession(lambda *a, **k: make_response({})))
    work = tmp_path / "daemon"
    work.mkdir()
    lock = work / ".lockfile"
    lock.write_text(str(os.getpid()))
    m = DaemonManager(c, "elementum", work_dir=work)
    m.stop()
    assert lock.exists()


def test_pid_alive_sans_sous_processus(monkeypatch):
    """Windows : _pid_alive ne doit lancer AUCUN sous-processus.

    L'implémentation PowerShell ouvrait une fenêtre console au démarrage de l'app
    (subprocess sans CREATE_NO_WINDOW depuis un process windowed) et bloquait
    1-2 s. On attend un check natif : PID courant vivant, PID inexistant mort.
    """
    import os
    import subprocess

    from pitare.daemon.manager import DaemonManager

    class SubprocessInterdit(BaseException):
        pass

    def interdit(*args, **kwargs):
        raise SubprocessInterdit("subprocess interdit dans _pid_alive")

    monkeypatch.setattr(subprocess, "run", interdit)
    monkeypatch.setattr(subprocess, "Popen", interdit)
    assert DaemonManager._pid_alive(os.getpid()) is True
    assert DaemonManager._pid_alive(999999999) is False


def test_play_loggue_le_swarm_pendant_lattente(caplog):
    """Diagnostic famine : client.play doit journaliser peers/seeds/download_rate à chaque poll."""
    import logging
    states = iter([
        {"id": "abc123", "state": "buffering", "buffer_progress": 10.0, "peers": 2, "seeds": 0, "download_rate": 1024},
        {"id": "abc123", "state": "ready", "stream_url": "http://127.0.0.1:65220/api/stream/abc123/0?sig=x",
         "buffer_progress": 100.0, "peers": 5, "seeds": 4, "download_rate": 99999},
    ])

    def handler(method, url, params=None, payload=None):
        if method == "POST":
            return make_response({"id": "abc123", "state": "buffering"}, status=201)
        return make_response(next(states))

    import pitare.daemon.client as client_mod
    orig_sleep = client_mod.time.sleep
    client_mod.time.sleep = lambda s: None
    try:
        with caplog.at_level(logging.DEBUG, logger="pitare"):
            client_with(handler).play("magnet:?xt=1", 603, "movie", wait_seconds=5)
    finally:
        client_mod.time.sleep = orig_sleep
    swarm_logs = [r for r in caplog.records if "peers" in r.getMessage() and "seeds" in r.getMessage()]
    assert swarm_logs, "aucun log peers/seeds pendant l'attente du flux"


def test_play_timeout_loggue_le_dernier_etat(caplog):
    """Sur timeout, le dernier état connu (state/peers/seeds) doit être journalisé en WARNING."""
    import logging

    def handler(method, url, params=None, payload=None):
        if method == "POST":
            return make_response({"id": "abc123", "state": "buffering"}, status=201)
        return make_response({"id": "abc123", "state": "buffering", "buffer_progress": 42.0,
                              "peers": 0, "seeds": 0, "download_rate": 0})

    import pitare.daemon.client as client_mod
    orig_sleep = client_mod.time.sleep
    client_mod.time.sleep = lambda s: None
    try:
        with caplog.at_level(logging.DEBUG, logger="pitare"):
            with pytest.raises(DaemonError):
                client_with(handler).play("magnet:?xt=1", 603, "movie", wait_seconds=0.05)
    finally:
        client_mod.time.sleep = orig_sleep
    warnings = [r for r in caplog.records if r.levelno >= logging.WARNING]
    assert any("buffering" in r.getMessage() for r in warnings), "dernier état non logué sur timeout"
