import ctypes
import json
import sys
import threading
import time
import uuid
from ctypes import wintypes

import pytest

from pitare.player import Player, PlayerError

pytestmark = pytest.mark.skipif(not sys.platform.startswith("win"), reason="named pipe Windows uniquement")


class _PipeServer:
    """Vrai named pipe Windows : répond à la requête ou reste muet."""

    def __init__(self, respond: bool):
        self.respond = respond
        self.release = threading.Event()
        self.errors = []
        bs = chr(92)
        self.name = bs*2 + "." + bs + "pipe" + bs + "pitare-test-" + uuid.uuid4().hex
        self.k = ctypes.WinDLL("kernel32", use_last_error=True)
        self.k.CreateNamedPipeW.restype = wintypes.HANDLE
        self.k.CreateNamedPipeW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD,
                                            wintypes.DWORD, wintypes.DWORD, wintypes.DWORD,
                                            wintypes.DWORD, wintypes.LPVOID]
        self.k.ConnectNamedPipe.restype = wintypes.BOOL
        self.k.ConnectNamedPipe.argtypes = [wintypes.HANDLE, wintypes.LPVOID]
        self.k.ReadFile.restype = wintypes.BOOL
        self.k.ReadFile.argtypes = [wintypes.HANDLE, wintypes.LPVOID, wintypes.DWORD,
                                    ctypes.POINTER(wintypes.DWORD), wintypes.LPVOID]
        self.k.WriteFile.restype = wintypes.BOOL
        self.k.WriteFile.argtypes = [wintypes.HANDLE, wintypes.LPCVOID, wintypes.DWORD,
                                     ctypes.POINTER(wintypes.DWORD), wintypes.LPVOID]
        self.k.CancelIoEx.restype = wintypes.BOOL
        self.k.CancelIoEx.argtypes = [wintypes.HANDLE, wintypes.LPVOID]
        self.k.CloseHandle.argtypes = [wintypes.HANDLE]
        self.handle = self.k.CreateNamedPipeW(self.name, 3, 0, 1, 65536, 65536, 0, None)
        if self.handle in (None, 0, ctypes.c_void_p(-1).value):
            raise RuntimeError(f"CreateNamedPipeW: {ctypes.get_last_error()}")
        self.thread = threading.Thread(target=self._run, daemon=True)

    def start(self):
        self.thread.start()

    def _run(self):
        try:
            if not self.k.ConnectNamedPipe(self.handle, None):
                err = ctypes.get_last_error()
                if err != 535:  # ERROR_PIPE_CONNECTED
                    self.errors.append(f"ConnectNamedPipe: {err}")
                    return
            buf = ctypes.create_string_buffer(4096)
            read = wintypes.DWORD(0)
            if not self.k.ReadFile(self.handle, buf, len(buf), ctypes.byref(read), None):
                self.errors.append(f"ReadFile: {ctypes.get_last_error()}")
                return
            if self.respond:
                payload = json.dumps({"data": 42}).encode() + b"\n"
                written = wintypes.DWORD(0)
                if not self.k.WriteFile(self.handle, payload, len(payload), ctypes.byref(written), None):
                    self.errors.append(f"WriteFile: {ctypes.get_last_error()}")
                    return
            else:
                self.release.wait(10)
        except Exception as exc:
            self.errors.append(repr(exc))

    def close(self):
        self.release.set()
        if self.handle not in (None, 0):
            self.k.CancelIoEx(self.handle, None)
            self.k.CloseHandle(self.handle)
            self.handle = None
        self.thread.join(2)


def _call_get_property(name, result):
    try:
        result.append(Player("mpv", ipc_path=name).get_property("time-pos"))
    except Exception as exc:
        result.append(exc)


def test_win_ipc_roundtrip_still_works():
    server = _PipeServer(respond=True)
    server.start()
    result = []
    thread = threading.Thread(target=_call_get_property, args=(server.name, result), daemon=True)
    thread.start()
    thread.join(3)
    blocked = thread.is_alive()
    server.close()
    thread.join(2)
    assert not blocked
    assert result == [42], result
    assert server.errors == []


def test_win_ipc_times_out_when_mpv_does_not_answer(monkeypatch):
    monkeypatch.setattr("pitare.player.IPC_TIMEOUT_MS", 200, raising=False)
    server = _PipeServer(respond=False)
    server.start()
    result = []
    thread = threading.Thread(target=_call_get_property, args=(server.name, result), daemon=True)
    started = time.monotonic()
    thread.start()
    thread.join(2)
    blocked = thread.is_alive()
    elapsed = time.monotonic() - started
    # Libère l'implémentation actuelle (ReadFile synchrone) avant l'assertion :
    # le test rouge ne doit jamais laisser un thread ou un handle orphelin.
    server.close()
    thread.join(2)
    assert not blocked, "get_property reste bloqué sur un pipe muet"
    assert elapsed < 1.5
    assert result and isinstance(result[0], PlayerError)
    assert "timeout" in str(result[0]).lower() or "délai" in str(result[0]).lower()
    assert server.errors == []



def test_win_ipc_inline_completion_uses_overlapped_result(monkeypatch):
    """Compteur inline non fiable : GetOverlappedResult doit être appelé même si ReadFile retourne TRUE."""
    from unittest import mock

    response = json.dumps({"data": 42}).encode() + bytes([10])
    kernel32 = mock.Mock()
    kernel32.WaitNamedPipeW.return_value = True
    kernel32.CreateFileW.return_value = 123
    kernel32.CreateEventW.side_effect = [1001, 1002]
    kernel32.CloseHandle.return_value = True
    kernel32.WaitForSingleObject.side_effect = AssertionError("wait inattendu sur une I/O inline")
    kernel32.CancelIoEx.side_effect = AssertionError("cancel inattendu sur une I/O inline")
    calls = {"write_size": 0, "get_result": 0}

    def set_done(pointer, value):
        ctypes.cast(pointer, ctypes.POINTER(wintypes.DWORD)).contents.value = value

    def write_inline(handle, buffer, size, done, overlapped):
        calls["write_size"] = size
        set_done(done, size)
        return True

    def read_inline(handle, buffer, size, done, overlapped):
        # La réponse est dans le buffer mais le compteur direct reste à 0 :
        # c'est précisément le cas documenté comme non fiable pour une I/O overlapped.
        ctypes.memmove(buffer, response, len(response))
        return True

    def get_result(handle, overlapped, done, wait):
        calls["get_result"] += 1
        value = calls["write_size"] if calls["get_result"] == 1 else len(response)
        set_done(done, value)
        return True

    kernel32.WriteFile.side_effect = write_inline
    kernel32.ReadFile.side_effect = read_inline
    kernel32.GetOverlappedResult.side_effect = get_result
    monkeypatch.setattr(ctypes, "WinDLL", lambda *a, **k: kernel32)

    player = Player("mpv", ipc_path="pipe-inline")
    assert player.get_property("time-pos") == 42
    assert calls["get_result"] == 2  # une fois pour WriteFile, une fois pour ReadFile
