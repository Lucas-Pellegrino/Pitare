import sys
from pathlib import Path
from unittest import mock

import pytest

from pitare import updater
from pitare.updater import (
    UpdaterError,
    binary_url,
    download_release,
    ensure_elementum,
    platform_key,
    remote_version,
)


class FakeResp:
    def __init__(self, payload=None, status=200, content=b""):
        self._payload = payload
        self.status_code = status
        self._content = content

    def json(self):
        return self._payload

    def iter_content(self, chunk_size=1):
        yield self._content


def fake_elf_aarch64() -> bytes:
    """En-tete ELF 64-bit little-endian minimal avec e_machine=EM_AARCH64 (183)."""
    return (
        b"\x7fELF"          # magic
        + bytes([2, 1, 1, 0])  # 64-bit, little-endian, version
        + b"\x00" * 8
        + b"\x02\x00"       # e_type = ET_EXEC
        + (183).to_bytes(2, "little")  # e_machine = EM_AARCH64
    )


class FakeSession:
    def __init__(self, sha="abcdef1234567890", content=None):
        self.sha = sha
        self.content = content if content is not None else fake_elf_aarch64()
        self.urls = []

    def get(self, url, **kwargs):
        self.urls.append(url)
        if "api.github.com" in url:
            return FakeResp({"sha": self.sha})
        return FakeResp(status=200, content=self.content)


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


def test_binary_url_maps_platform_dirs():
    assert binary_url("linux_arm64").endswith("/linux_arm64/elementum")
    assert binary_url("linux_amd64").endswith("/linux_x64/elementum")
    assert binary_url("windows_amd64").endswith("/windows_x64/elementum.exe")
    with pytest.raises(UpdaterError):
        binary_url("linux_386")


def test_remote_version_truncates_sha():
    assert remote_version(FakeSession(sha="0123456789abcdefXYZ")) == "0123456789ab"


def test_download_release_writes_binary_and_version(tmp_path):
    with mock.patch.object(sys, "platform", "linux"), mock.patch(
        "platform.machine", return_value="aarch64"
    ):
        session = FakeSession()
        path, version = download_release("linux_arm64", tmp_path / "bin", session=session)
    assert Path(path).read_bytes() == session.content
    assert version == "abcdef123456"
    assert any("raw.githubusercontent.com" in u for u in session.urls)


def test_ensure_installs_when_missing(tmp_path):
    with mock.patch.object(sys, "platform", "linux"), mock.patch(
        "platform.machine", return_value="aarch64"
    ):
        session = FakeSession()
        path = ensure_elementum(tmp_path / "bin", session=session)
    binary = Path(path)
    assert binary.exists()
    assert binary.read_bytes() == session.content
    assert (tmp_path / "bin" / "elementum.version").read_text() == "abcdef123456"


def test_ensure_skips_when_up_to_date(tmp_path):
    with mock.patch.object(sys, "platform", "linux"), mock.patch(
        "platform.machine", return_value="aarch64"
    ):
        install = tmp_path / "bin"
        install.mkdir()
        (install / "elementum").write_bytes(b"old")
        (install / "elementum.version").write_text("abcdef123456")
        session = FakeSession()
        path = ensure_elementum(install, session=session)
    assert Path(path).read_bytes() == b"old"
    assert all("raw.githubusercontent.com" not in u for u in session.urls)


def test_ensure_updates_when_version_differs(tmp_path):
    with mock.patch.object(sys, "platform", "linux"), mock.patch(
        "platform.machine", return_value="aarch64"
    ):
        install = tmp_path / "bin"
        install.mkdir()
        (install / "elementum").write_bytes(b"old")
        (install / "elementum.version").write_text("oldversion00")
        session = FakeSession()
        path = ensure_elementum(install, session=session)
    assert Path(path).read_bytes() == session.content
    assert (install / "elementum.version").read_text() == "abcdef123456"


def test_download_release_rejects_wrong_arch(tmp_path):
    with mock.patch.object(sys, "platform", "linux"), mock.patch(
        "platform.machine", return_value="aarch64"
    ):
        x64_elf = fake_elf_aarch64()[:18] + (62).to_bytes(2, "little")  # EM_X86_64
        session = FakeSession(content=x64_elf)
        with pytest.raises(UpdaterError, match="mauvaise architecture"):
            download_release("linux_arm64", tmp_path / "bin", session=session)


def test_download_release_rejects_non_elf(tmp_path):
    with mock.patch.object(sys, "platform", "linux"), mock.patch(
        "platform.machine", return_value="aarch64"
    ):
        session = FakeSession(content=b"<html>404 Not Found</html>")
        with pytest.raises(UpdaterError, match="pas un ELF"):
            download_release("linux_arm64", tmp_path / "bin", session=session)


def test_remote_version_api_error_raises(tmp_path):
    class BadSession:
        def get(self, url, **kwargs):
            return FakeResp(status=403)

    with pytest.raises(UpdaterError):
        remote_version(BadSession())
    with pytest.raises(UpdaterError):
        ensure_elementum(tmp_path / "bin", session=BadSession())
