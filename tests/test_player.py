import subprocess
from unittest import mock

from pitare.player import Player, VlcPlayer


def test_play_builds_mpv_args():
    player = Player("mpv")
    with mock.patch("pitare.player.shutil.which", return_value="/usr/bin/mpv"), mock.patch(
        "pitare.player.platform.machine", return_value="x86_64"
    ), mock.patch(
        "pitare.player.subprocess.Popen"
    ) as popen:
        player.play("http://127.0.0.1:7070/stream/abc", "/tmp/sub.srt")
    args = popen.call_args[0][0]
    assert args[0] == "/usr/bin/mpv"
    assert "http://127.0.0.1:7070/stream/abc" in args
    assert "--hwdec=auto" in args
    assert "--sub-file=/tmp/sub.srt" in args
    assert "--pause" not in args


def test_play_start_paused_adds_pause_and_start_flags():
    player = Player("mpv")
    with mock.patch("pitare.player.shutil.which", return_value="/usr/bin/mpv"), mock.patch(
        "pitare.player.subprocess.Popen"
    ) as popen:
        player.play("http://127.0.0.1:7070/stream/abc", start_percent=24.8,
                    start_paused=True)
    args = popen.call_args[0][0]
    assert "--pause" in args
    assert "--start=24.8%" in args
    assert player.supports_resume_preheat is True


def test_hwdec_auto_safe_on_arm():
    from pitare.player import _hwdec_flag

    with mock.patch("pitare.player.platform.machine", return_value="aarch64"):
        assert _hwdec_flag() == "--hwdec=auto-safe"
    with mock.patch("pitare.player.platform.machine", return_value="x86_64"):
        assert _hwdec_flag() == "--hwdec=auto"


def test_play_missing_binary_raises_clear_error(tmp_path):
    import pytest

    from pitare.player import PlayerError

    player = Player("lecteur-inexistant-xyz", log_path=tmp_path / "player.log")
    with mock.patch("pitare.player.shutil.which", return_value=None):
        with pytest.raises(PlayerError, match="introuvable dans le PATH"):
            player.play("http://127.0.0.1:7070/x")


def test_play_redirects_output_to_log(tmp_path):
    player = Player("mpv", log_path=tmp_path / "player.log")
    with mock.patch("pitare.player.shutil.which", return_value="/usr/bin/mpv"), mock.patch(
        "pitare.player.subprocess.Popen"
    ) as popen:
        player.play("http://127.0.0.1:7070/x")
    assert popen.call_args.kwargs["stdout"] is not None
    assert popen.call_args.kwargs["stdout"] != subprocess.DEVNULL


def test_log_tail(tmp_path):
    from pitare.player import Player

    log_path = tmp_path / "player.log"
    log_path.write_text("ligne1\nligne2\n")
    player = Player("mpv", log_path=log_path)
    assert "ligne2" in player.log_tail()


def test_child_env_strips_meipass_library_paths(monkeypatch):
    import os

    from pitare.player import sanitize_child_env

    sep = os.pathsep  # ';' sur Windows, ':' sur Linux : le filtre split sur os.pathsep
    monkeypatch.setenv(
        "LD_LIBRARY_PATH",
        sep.join(["/tmp/_MEI123456", "/usr/local/lib", "/tmp/_MEIabcdef"]),
    )
    monkeypatch.setenv("LD_PRELOAD", "/tmp/_MEI123456/libx.so /usr/lib/keep.so")
    env = sanitize_child_env()
    assert env["LD_LIBRARY_PATH"] == "/usr/local/lib"
    assert env["LD_PRELOAD"] == "/usr/lib/keep.so"


def test_child_env_drops_vars_when_only_meipass(monkeypatch):
    from pitare.player import sanitize_child_env

    monkeypatch.setenv("LD_LIBRARY_PATH", "/tmp/_MEI123456")
    env = sanitize_child_env()
    assert "LD_LIBRARY_PATH" not in env


def test_play_passes_sanitized_env(tmp_path, monkeypatch):
    from pitare.player import sanitize_child_env  # noqa: F401

    player = Player("mpv", log_path=tmp_path / "player.log")
    monkeypatch.setenv("LD_LIBRARY_PATH", "/tmp/_MEI999")
    with mock.patch("pitare.player.shutil.which", return_value="/usr/bin/mpv"), mock.patch(
        "pitare.player.subprocess.Popen"
    ) as popen:
        player.play("http://127.0.0.1:7070/x")
    env = popen.call_args.kwargs["env"]
    assert "LD_LIBRARY_PATH" not in env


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


def test_mpv_set_speed_and_fullscreen():
    player = Player("mpv")
    with mock.patch.object(Player, "_send") as send:
        player.set_speed(1.5)
        player.toggle_fullscreen()
    assert send.call_args_list[0].args[0] == ["set_property", "speed", 1.5]
    assert send.call_args_list[1].args[0] == ["cycle", "fullscreen"]


def test_vlc_set_speed_and_fullscreen():
    from pitare.player import VlcPlayer

    player = VlcPlayer("vlc")
    with mock.patch.object(VlcPlayer, "_send") as send:
        player.set_speed(0.5)
        player.toggle_fullscreen()
    assert send.call_args_list[0].args[0] == "rate 0.5"
    assert send.call_args_list[1].args[0] == "fullscreen"


def test_play_passes_slang_to_mpv():
    """Task 2 : la langue de sous-titres configuree est passee a mpv (--slang)
    pour selectionner automatiquement la bonne piste."""
    with mock.patch("pitare.player.subprocess.Popen") as popen, \
         mock.patch("pitare.player.shutil.which", return_value="/usr/bin/mpv"):
        popen.return_value.poll.return_value = 0
        player = Player("mpv")
        player.play("http://x/v.mp4", "/tmp/sub.fr.srt", 10.0, subtitle_lang="fr")
    args = popen.call_args[0][0]
    assert "--slang=fr" in args
    assert any(a.startswith("--sub-file=/tmp/sub.fr.srt") for a in args)


def test_play_no_slang_without_lang():
    with mock.patch("pitare.player.subprocess.Popen") as popen, \
         mock.patch("pitare.player.shutil.which", return_value="/usr/bin/mpv"):
        popen.return_value.poll.return_value = 0
        player = Player("mpv")
        player.play("http://x/v.mp4")
    args = popen.call_args[0][0]
    assert not any(a.startswith("--slang") for a in args)


def test_vlc_play_passes_sub_language():
    """VLC : --sub-language=<lang> pour activer le sous-titre dans la langue voulue."""
    with mock.patch("pitare.player.subprocess.Popen") as popen, \
         mock.patch("pitare.player.shutil.which", return_value="/usr/bin/vlc"):
        popen.return_value.poll.return_value = 0
        player = VlcPlayer("vlc")
        player.play("http://x/v.mp4", "/tmp/sub.fr.srt", None, subtitle_lang="fr")
    args = popen.call_args[0][0]
    assert "--sub-language" in args and "fr" in args
