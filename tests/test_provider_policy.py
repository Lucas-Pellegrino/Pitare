"""Policy providers : compteur d'échecs persisté + auto-désactivation au seuil."""

from pitare.providers import policy


def test_record_provider_failure_counts_and_resets(tmp_path, monkeypatch):
    monkeypatch.setattr(policy, "_failures_path", lambda: tmp_path / "provider_failures.json")
    assert policy.record_provider_failure("nyaa", "timeout") == 1
    assert policy.record_provider_failure("nyaa", "timeout") == 2
    assert policy.record_provider_failure("nyaa", "ok") == 0  # un succès remet à zéro
    policy.record_provider_failure("nyaa", "timeout")
    policy.record_provider_failure("nyaa", "timeout")
    policy.record_provider_failure("nyaa", "timeout")
    assert policy.load_provider_failures()["nyaa"] == 3
    # persisté sur disque
    import json
    assert json.loads((tmp_path / "provider_failures.json").read_text(encoding="utf-8"))["nyaa"] == 3


def test_apply_provider_policy_disables_after_threshold(tmp_path, monkeypatch):
    monkeypatch.setattr(policy, "_failures_path", lambda: tmp_path / "provider_failures.json")
    for _ in range(policy.FAIL_THRESHOLD):
        policy.record_provider_failure("nyaa", "timeout")

    class FakeClient:
        def __init__(self):
            self.disabled = []

        def list_providers(self):
            return [{"id": "nyaa", "enabled": True}, {"id": "seedpool", "enabled": True}]

        def set_provider_enabled(self, pid, on):
            if not on:
                self.disabled.append(pid)

    client = FakeClient()
    disabled = policy.apply_provider_policy(client)
    assert "nyaa" in disabled and "seedpool" not in disabled
    # le compteur est remis à zéro après désactivation
    assert policy.load_provider_failures().get("nyaa", 0) == 0


def test_reset_provider_failures(tmp_path, monkeypatch):
    monkeypatch.setattr(policy, "_failures_path", lambda: tmp_path / "provider_failures.json")
    policy.record_provider_failure("nyaa", "timeout")
    policy.reset_provider_failures()
    assert policy.load_provider_failures() == {}


def test_apply_policy_static_disables_only_junk_not_network(tmp_path, monkeypatch):
    """VPN : les providers 'network' bloqués ne sont PAS désactivés statiquement
    au démarrage — seul le compteur d'échecs mesuré les désactive (seuil)."""
    monkeypatch.setattr(policy, "_failures_path", lambda: tmp_path / "f.json")

    class FakeClient:
        def __init__(self):
            self.disabled = []

        def list_providers(self):
            return [{"id": "leproduction", "enabled": True},   # kind=junk
                    {"id": "1337x", "enabled": True}]             # kind=network

        def set_provider_enabled(self, pid, on):
            if not on:
                self.disabled.append(pid)

    c = FakeClient()
    disabled = policy.apply_provider_policy(c)
    assert disabled == ["leproduction"]  # 1337x reste actif (VPN ou non : le compteur décide)
