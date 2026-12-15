from pitare.daemon.manager import DaemonManager


class FakeClient:
    base_url = "http://127.0.0.1:65221"

    def __init__(self, running=False):
        self._running = running

    def ping(self):
        return self._running


def make_manager(tmp_path, daemon_path, autostart=True, running=False):
    return DaemonManager(
        FakeClient(running=running),
        str(daemon_path),
        autostart=autostart,
        log_path=tmp_path / "daemon" / "elementum.log",
    )


def test_already_running_needs_no_launch(tmp_path):
    manager = make_manager(tmp_path, "elementum", running=True)
    assert manager.ensure_running() is True
    assert manager._process is None


def test_autostart_disabled_returns_false(tmp_path):
    manager = make_manager(tmp_path, "elementum", autostart=False)
    assert manager.ensure_running() is False


def test_missing_binary_returns_false(tmp_path):
    manager = make_manager(tmp_path, tmp_path / "inexistant")
    assert manager.ensure_running(wait_seconds=0.1) is False
    assert manager._process is None


def test_non_executable_binary_returns_false(tmp_path):
    binary = tmp_path / "elementum"
    binary.write_bytes(b"\x7fELF" + b"\x00" * 60)
    binary.chmod(0o644)
    manager = make_manager(tmp_path, binary)
    assert manager.ensure_running(wait_seconds=0.1) is False
    assert manager._process is None


def test_launch_failure_is_logged_not_raised(tmp_path):
    binary = tmp_path / "elementum"
    binary.write_bytes(b"\x7fELF" + b"\x00" * 60)
    binary.chmod(0o755)
    # Binaire "executable" mais contenu invalide : le process plante au
    # lancement, ensure_running doit retourner False sans lever d'exception.
    manager = make_manager(tmp_path, binary)
    assert manager.ensure_running(wait_seconds=1.0) is False
    assert (tmp_path / "daemon" / "elementum.log").exists()
