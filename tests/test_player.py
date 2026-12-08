from unittest import mock

from pitare.player import Player


def test_play_builds_mpv_args():
    player = Player("mpv")
    with mock.patch("pitare.player.shutil.which", return_value="/usr/bin/mpv"), mock.patch(
        "pitare.player.subprocess.Popen"
    ) as popen:
        player.play("http://127.0.0.1:7070/stream/abc", "/tmp/sub.srt")
    args = popen.call_args[0][0]
    assert args[0] == "/usr/bin/mpv"
    assert "http://127.0.0.1:7070/stream/abc" in args
    assert "--hwdec=auto" in args
    assert "--sub-file=/tmp/sub.srt" in args


def test_play_without_subtitle():
    player = Player("mpv")
    with mock.patch("pitare.player.shutil.which", return_value="/usr/bin/mpv"), mock.patch(
        "pitare.player.subprocess.Popen"
    ) as popen:
        player.play("http://127.0.0.1:7070/stream/abc")
    args = popen.call_args[0][0]
    assert not any(a.startswith("--sub-file") for a in args)


def test_play_missing_binary_raises():
    import pytest

    from pitare.player import PlayerError

    player = Player("lecteur-inexistant-xyz")
    with mock.patch("pitare.player.shutil.which", return_value=None), mock.patch(
        "pitare.player.subprocess.Popen", side_effect=OSError("no such file")
    ):
        with pytest.raises(PlayerError):
            player.play("http://127.0.0.1:7070/x")


def test_ensure_portable_mpv_extracts_zip(tmp_path, monkeypatch):
    import io
    import zipfile

    from pitare.player import ensure_portable_mpv

    monkeypatch.setattr("pitare.player.sys.platform", "win32")
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("mpv.exe", b"MZ...")
    buf.seek(0)

    class Resp:
        status_code = 200

        def iter_content(self, chunk_size=1):
            yield buf.getvalue()

    class ApiResp:
        status_code = 200

        def json(self):
            return {"assets": [
                {"name": "mpv-v0.42.0-x86_64-w64-mingw32-full.zip",
                 "browser_download_url": "https://example.invalid/mpv-full.zip"},
            ]}

    class Sess:
        def get(self, url, stream=False, timeout=0):
            if "api.github.com" in url:
                return ApiResp()
            assert url == "https://example.invalid/mpv-full.zip"
            return Resp()

    exe = ensure_portable_mpv(tmp_path / "bin", session=Sess())
    assert exe is not None and exe.endswith("mpv.exe")
    assert (tmp_path / "bin" / "mpv" / "mpv.exe").exists()
    # second appel : reutilise le binaire deja extrait (pas de re-telechargement)
    assert ensure_portable_mpv(tmp_path / "bin", session=None) == exe


def test_ensure_portable_mpv_non_windows_returns_none(tmp_path, monkeypatch):
    from pitare.player import ensure_portable_mpv

    monkeypatch.setattr("pitare.player.sys.platform", "linux")
    assert ensure_portable_mpv(tmp_path / "bin") is None


def test_ensure_portable_mpv_download_failure_returns_none(tmp_path, monkeypatch):
    import requests

    from pitare.player import ensure_portable_mpv

    monkeypatch.setattr("pitare.player.sys.platform", "win32")

    class Sess:
        def get(self, url, stream=False, timeout=0):
            raise requests.ConnectionError("offline")

    assert ensure_portable_mpv(tmp_path / "bin", session=Sess()) is None
