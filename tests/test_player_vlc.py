from unittest import mock

from pitare.player import VlcPlayer, available_players, make_player
from pitare.player import Player


def test_make_player_auto_prefers_mpv():
    with mock.patch("pitare.player.shutil.which", side_effect=lambda n: "/usr/bin/mpv" if n == "mpv" else None):
        p = make_player("auto")
    assert isinstance(p, Player)


def test_make_player_auto_falls_back_to_vlc():
    with mock.patch("pitare.player.shutil.which", side_effect=lambda n: "/usr/bin/vlc" if n == "vlc" else None):
        p = make_player("auto")
    assert isinstance(p, VlcPlayer)


def test_make_player_forced_vlc():
    p = make_player("vlc")
    assert isinstance(p, VlcPlayer)


def test_available_players():
    with mock.patch("pitare.player.shutil.which", side_effect=lambda n: f"/usr/bin/{n}"):
        assert available_players() == ["mpv", "vlc"]


def test_vlc_play_args():
    p = VlcPlayer("vlc", rc_port=4212)
    with mock.patch("pitare.player.shutil.which", return_value="/usr/bin/vlc"), mock.patch(
        "pitare.player.subprocess.Popen"
    ) as popen:
        p.play("http://127.0.0.1:7070/s", "/tmp/a.srt", 30.0)
    args = popen.call_args[0][0]
    assert args[0] == "/usr/bin/vlc"
    assert "--extraintf" in args and "rc" in args
    assert "--rc-port" in args and "4212" in args
    assert "--sub-file" in args and "/tmp/a.srt" in args


def test_vlc_rc_commands():
    p = VlcPlayer("vlc", rc_port=4212)
    sent = []

    class FakeSock:
        def __init__(self, addr, timeout=None):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def sendall(self, data):
            sent.append(data.decode().strip())

        def settimeout(self, t):
            pass

        def recv(self, n):
            return b""

    with mock.patch("pitare.player.socket.create_connection", side_effect=lambda addr, timeout=None: FakeSock(addr, timeout)):
        p.pause()
        p.seek(42.5)
        p.set_volume(50)
    assert sent == ["pause", "seek 42.5%", "volume 256"]
def test_vlc_exit_code_matches_process_state():
    p = VlcPlayer("vlc", rc_port=4212)
    assert callable(getattr(p, "exit_code", None)), "VlcPlayer.exit_code manquant"
    assert p.exit_code() is None
    p._process = mock.Mock()
    p._process.poll.return_value = 2
    assert p.exit_code() == 2
    p._process.poll.return_value = 0
    assert p.exit_code() == 0
    p._process = None
    assert p.exit_code() is None


def test_vlc_does_not_advertise_resume_preheat():
    assert not getattr(VlcPlayer("vlc"), "supports_resume_preheat", False)
