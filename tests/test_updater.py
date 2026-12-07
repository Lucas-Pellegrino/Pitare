import sys
from pathlib import Path
from unittest import mock

import pytest

from pitare import updater
from pitare.updater import UpdaterError, ensure_elementum, pick_asset, platform_key


class FakeResp:
    def __init__(self, payload=None, status=200, content=b""):
        self._payload = payload
        self.status_code = status
        self._content = content

    def json(self):
        return self._payload

    def iter_content(self, chunk_size=1):
        yield self._content


class FakeSession:
    def __init__(self, release, content=b"#!/bin/sh\necho elementum\n"):
        self.release = release
        self.content = content
        self.urls = []

    def get(self, url, **kwargs):
        self.urls.append(url)
        if "api.github.com" in url:
            return FakeResp(self.release)
        return FakeResp(status=200, content=self.content)


RELEASE = {
    "tag_name": "v0.2.0",
    "assets": [
        {"name": "elementum.linux.arm64.zip", "browser_download_url": "https://x/arm64.zip"},
        {"name": "elementum.linux.amd64", "browser_download_url": "https://x/amd64"},
        {"name": "elementum.windows.amd64.exe", "browser_download_url": "https://x/win.exe"},
        {"name": "checksums.txt", "browser_download_url": "https://x/sums"},
    ],
}


def test_platform_key_linux_arm64():
    with mock.patch.object(sys, "platform", "linux"), mock.patch(
        "platform.machine", return_value="aarch64"
    ):
        assert platform_key() == "linux_arm64"


def test_platform_key_linux_amd64():
    with mock.patch.object(sys, "platform", "linux"), mock.patch(
        "platform.machine", return_value="x86_64"
    ):
        assert platform_key() == "linux_amd64"


def test_platform_key_windows():
    with mock.patch.object(sys, "platform", "win32"):
        assert platform_key() == "windows_amd64"


def test_pick_asset_selects_platform_binary():
    assert pick_asset(RELEASE["assets"], "linux_arm64")["name"] == "elementum.linux.arm64.zip"
    assert pick_asset(RELEASE["assets"], "linux_amd64")["name"] == "elementum.linux.amd64"
    assert pick_asset(RELEASE["assets"], "windows_amd64")["name"] == "elementum.windows.amd64.exe"


def test_ensure_installs_when_missing(tmp_path):
    with mock.patch.object(sys, "platform", "linux"), mock.patch(
        "platform.machine", return_value="aarch64"
    ):
        session = FakeSession(RELEASE)
        path = ensure_elementum(tmp_path / "bin", session=session)
    binary = Path(path)
    assert binary.exists()
    assert binary.read_bytes() == session.content
    assert (tmp_path / "bin" / "elementum.version").read_text() == "v0.2.0"


def test_ensure_skips_when_up_to_date(tmp_path):
    with mock.patch.object(sys, "platform", "linux"), mock.patch(
        "platform.machine", return_value="aarch64"
    ):
        install = tmp_path / "bin"
        install.mkdir()
        (install / "elementum").write_bytes(b"old")
        (install / "elementum.version").write_text("v0.2.0")
        session = FakeSession(RELEASE)
        path = ensure_elementum(install, session=session)
    assert Path(path).read_bytes() == b"old"
    assert session.urls == [updater.RELEASES_API]


def test_ensure_updates_when_tag_differs(tmp_path):
    with mock.patch.object(sys, "platform", "linux"), mock.patch(
        "platform.machine", return_value="aarch64"
    ):
        install = tmp_path / "bin"
        install.mkdir()
        (install / "elementum").write_bytes(b"old")
        (install / "elementum.version").write_text("v0.1.0")
        session = FakeSession(RELEASE)
        path = ensure_elementum(install, session=session)
    assert Path(path).read_bytes() == session.content
    assert (install / "elementum.version").read_text() == "v0.2.0"


def test_ensure_no_matching_asset_raises(tmp_path):
    release = {"tag_name": "v9", "assets": [{"name": "macos.dmg", "browser_download_url": "u"}]}
    with mock.patch.object(sys, "platform", "linux"), mock.patch(
        "platform.machine", return_value="aarch64"
    ), pytest.raises(UpdaterError):
        ensure_elementum(tmp_path / "bin", session=FakeSession(release))


def test_ensure_api_error_raises(tmp_path):
    class BadSession:
        def get(self, url, **kwargs):
            return FakeResp(status=403)

    with pytest.raises(UpdaterError):
        ensure_elementum(tmp_path / "bin", session=BadSession())
