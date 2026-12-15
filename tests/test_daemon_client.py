import pytest
import requests

from pitare.daemon.client import DaemonError, ElementumClient


def make_response(payload, status=200):
    class Resp:
        status_code = status

        def json(self):
            return payload

    return Resp()


def client_with(handler):
    session = requests.Session()
    session.get = handler
    return ElementumClient(session=session)


def test_host_must_be_loopback():
    with pytest.raises(ValueError):
        ElementumClient(host="192.168.1.10")


def test_base_url():
    c = ElementumClient(port=7070)
    assert c.base_url == "http://127.0.0.1:7070"
    assert c._url("search") == "http://127.0.0.1:7070/search"
    c2 = ElementumClient(port=65220, api_prefix="/api")
    assert c2._url("search") == "http://127.0.0.1:65220/api/search"


def test_search_normalizes_results():
    def handler(url, params=None, timeout=None):
        assert url.endswith("/search")
        assert params["query"] == "big buck bunny"
        return make_response(
            {"results": [
                {"title": "Big Buck Bunny", "uri": "magnet:?xt=1", "quality": "1080p",
                 "size": 1_500_000_000, "seeders": 42, "source": "Internet Archive", "type": "movie"},
            ]}
        )

    results = client_with(handler).search("big buck bunny", "movie")
    assert len(results) == 1
    r = results[0]
    assert r.title == "Big Buck Bunny"
    assert r.seeders == 42
    assert r.size == 1_500_000_000


def test_search_connection_error_raises_daemon_error():
    def handler(url, params=None, timeout=None):
        raise requests.ConnectionError("refused")

    with pytest.raises(DaemonError):
        client_with(handler).search("x")


def test_stream_url_relative_is_absolutized():
    c = ElementumClient()
    session = requests.Session()
    session.post = lambda url, json=None, timeout=None: make_response({"url": "/stream/abc"})
    c._session = session
    assert c.stream_url("magnet:?xt=1") == "http://127.0.0.1:65221/stream/abc"


def test_stream_url_missing_raises():
    c = ElementumClient()
    session = requests.Session()
    session.post = lambda url, json=None, timeout=None: make_response({})
    c._session = session
    with pytest.raises(DaemonError):
        c.stream_url("magnet:?xt=1")


def test_ping_false_on_error():
    def handler(url, params=None, timeout=None):
        raise requests.ConnectionError("refused")

    assert client_with(handler).ping() is False
