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
