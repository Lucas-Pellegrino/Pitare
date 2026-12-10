import json
import socket
import sys
import threading
from unittest import mock

import pytest

from pitare.player import Player

# Ces tests couvrent le chemin IPC Unix socket (FakeSock) : sur Windows le
# Player passe par un named pipe (CreateFileW), non mockable ici.
pytestmark = pytest.mark.skipif(sys.platform == "win32", reason="IPC Unix socket uniquement")


class FakeSock:
    def __init__(self):
        self.sent = b""

    def settimeout(self, t):
        pass

    def connect(self, path):
        pass

    def sendall(self, data):
        self.sent += data

    def recv(self, n):
        return json.dumps({"data": False}).encode() + b"\n"

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def make_player():
    p = Player("mpv", ipc_path="/tmp/fake.sock")
    p._process = mock.Mock()
    p._process.poll.return_value = None
    return p


def test_pause_sends_set_property():
    p = make_player()
    fake = FakeSock()
    with mock.patch.object(socket, "socket", return_value=fake):
        p.pause(True)
    cmd = json.loads(fake.sent.decode())["command"]
    assert cmd == ["set_property", "pause", True]


def test_seek_absolute_percent():
    p = make_player()
    fake = FakeSock()
    with mock.patch.object(socket, "socket", return_value=fake):
        p.seek(42.5)
    cmd = json.loads(fake.sent.decode())["command"]
    assert cmd == ["seek", "42.5%", "absolute-percent"]


def test_volume_clamped():
    p = make_player()
    fake = FakeSock()
    with mock.patch.object(socket, "socket", return_value=fake):
        p.set_volume(250)
    cmd = json.loads(fake.sent.decode())["command"]
    assert cmd == ["set_property", "volume", 100]


def test_play_adds_ipc_and_start_args():
    p = Player("mpv", ipc_path="/tmp/x.sock")
    with mock.patch("pitare.player.shutil.which", return_value="/usr/bin/mpv"), mock.patch(
        "pitare.player.subprocess.Popen"
    ) as popen:
        p.play("http://127.0.0.1:7070/s", "/tmp/a.srt", 33.0)
    args = popen.call_args[0][0]
    assert "--input-ipc-server=/tmp/x.sock" in args
    assert "--start=33.0%" in args
    assert "--sub-file=/tmp/a.srt" in args
