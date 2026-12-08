import io
import json
import zipfile
from pathlib import Path

import pytest

from pitare.burst import (
    BurstError,
    download_burst,
    enable_all_providers,
    ensure_burst,
    pick_zip_asset,
    read_providers_from,
)


def make_zip(providers) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("script.elementum.burst/providers.json", json.dumps({"providers": providers}))
        zf.writestr("script.elementum.burst/addon.xml", "<addon/>")
    return buf.getvalue()


PROVIDERS = [{"id": "yts", "name": "YTS"}, {"id": "rarbg", "name": "RARBG"}, {"id": "archive", "name": "Internet Archive"}]


class FakeResp:
    def __init__(self, payload=None, status=200, content=b""):
        self._payload = payload
        self.status_code = status
        self.content = content

    def json(self):
        return self._payload


class FakeSession:
    def __init__(self):
        self.urls = []

    def get(self, url, **kwargs):
        self.urls.append(url)
        if "releases/latest" in url:
            return FakeResp({
                "tag_name": "v0.0.102",
                "assets": [
                    {"name": "script.elementum.burst-0.0.102.zip", "browser_download_url": "https://x/burst.zip"},
                    {"name": "checksums.txt", "browser_download_url": "https://x/sums"},
                ],
            })
        return FakeResp(status=200, content=make_zip(PROVIDERS))


def test_pick_zip_asset():
    release = {"assets": [{"name": "sums.txt"}, {"name": "script.elementum.burst-0.0.102.zip"}]}
    assert pick_zip_asset(release)["name"].endswith(".zip")
    with pytest.raises(BurstError):
        pick_zip_asset({"assets": []})


def test_download_and_read_providers(tmp_path):
    dest, tag = download_burst(tmp_path / "burst", session=FakeSession())
    assert tag == "v0.0.102"
    providers = read_providers_from(dest)
    assert [p["id"] for p in providers] == ["yts", "rarbg", "archive"]


def test_enable_all_providers_calls_api():
    class FakeClient:
        def __init__(self):
            self.calls = []

        def enable_provider(self, pid):
            self.calls.append(pid)
            return {"id": pid, "enabled": True}

    client = FakeClient()
    recap = enable_all_providers(client, PROVIDERS)
    assert recap["total"] == 3
    assert len(recap["enabled"]) == 3
    assert client.calls == ["yts", "rarbg", "archive"]


def test_ensure_burst_full_flow(tmp_path):
    class FakeClient:
        def enable_provider(self, pid):
            return {"id": pid, "enabled": True}

    recap = ensure_burst(tmp_path / "burst", FakeClient(), session=FakeSession())
    assert recap["version"] == "v0.0.102"
    assert recap["providers_count"] == 3
    assert len(recap["activation"]["enabled"]) == 3
    assert (tmp_path / "burst" / ".burst_version").read_text() == "v0.0.102"


def test_read_providers_dict_keyed_by_id(tmp_path):
    # Format actuel de Burst : {"yts": {...}, "rarbg": {...}} indexe par id.
    payload = {"yts": {"name": "YTS"}, "rarbg": {"name": "RARBG"}}
    d = tmp_path / "burst"
    (d / "burst" / "providers").mkdir(parents=True)
    (d / "burst" / "providers" / "providers.json").write_text(json.dumps(payload))
    providers = read_providers_from(d)
    ids = sorted(p["id"] for p in providers)
    assert ids == ["rarbg", "yts"]
