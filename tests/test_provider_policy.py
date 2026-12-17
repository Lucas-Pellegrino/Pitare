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


def test_check_all_providers_keeps_non_error_only(tmp_path, monkeypatch):
    """Check complet : réactive les désactivés, une seule recherche test,
    garde actifs ok/empty, désactive timeout/error/absent, récap + compteurs."""
    monkeypatch.setattr(policy, "_failures_path", lambda: tmp_path / "f.json")

    class FakeClient:
        def __init__(self):
            self.calls = []          # (pid, enabled) dans l'ordre
            self.queries = []

        def list_providers(self):
            return [
                {"id": "nyaa", "enabled": True},
                {"id": "seedpool", "enabled": True},
                {"id": "1337x", "enabled": False},   # désactivé -> réactivé pour le check
                {"id": "yggtorrent", "enabled": False},
            ]

        def set_provider_enabled(self, pid, on):
            self.calls.append((pid, bool(on)))

        def search_torrents(self, query, providers_cb=None, **kw):
            self.queries.append(query)
            for evt in [
                {"type": "provider_result", "id": "nyaa", "status": "ok", "count": 5},
                {"type": "provider_result", "id": "seedpool", "status": "empty", "count": 0},
                {"type": "provider_result", "id": "1337x", "status": "timeout", "count": 0},
                # yggtorrent jamais rapporté -> traité comme timeout
                {"type": "providers_summary", "answered": 1, "empty": 1, "failed": ["1337x"]},
            ]:
                providers_cb(evt)
            return []

    client = FakeClient()
    recap = policy.check_all_providers(client)
    assert client.queries == [policy.CHECK_QUERY]          # UNE seule recherche
    # réactivation temporaire des désactivés
    assert ("1337x", True) in client.calls and ("yggtorrent", True) in client.calls
    # règle : ok/empty -> actif ; timeout/absent -> désactivé
    assert ("nyaa", True) in client.calls
    assert ("seedpool", True) in client.calls
    assert ("1337x", False) in client.calls
    assert ("yggtorrent", False) in client.calls
    assert recap == {"checked": 4, "ok": 1, "empty": 1, "failed": 2,
                     "disabled": ["1337x", "yggtorrent"], "reenabled": []}
    # compteurs d'échecs : ok remet à zéro, timeout incrémente
    failures = policy.load_provider_failures()
    assert failures.get("1337x") == 1 and failures.get("yggtorrent") == 1
    assert "nyaa" not in failures and "seedpool" not in failures


def test_empty_is_not_a_failure(tmp_path, monkeypatch):
    """Régression : 'empty' = provider sain qui a répondu 0 résultat (patch 0009).
    Ça ne doit PAS incrémenter le compteur d'échecs, sinon le provider est
    auto-désactivé au seuil après 3 recherches normales (désactivation "sans raison")."""
    monkeypatch.setattr(policy, "_failures_path", lambda: tmp_path / "f.json")
    for _ in range(policy.FAIL_THRESHOLD + 2):
        assert policy.record_provider_failure("nyaa", "empty") == 0
    assert "nyaa" not in policy.load_provider_failures()

    class FakeClient:
        def list_providers(self):
            return [{"id": "nyaa", "enabled": True}]

        def set_provider_enabled(self, pid, on):
            raise AssertionError("nyaa ne doit pas etre desactive apres des 'empty'")

    assert policy.apply_provider_policy(FakeClient()) == []


def test_empty_resets_counter_and_only_timeout_error_count(tmp_path, monkeypatch):
    """'ok' et 'empty' remett le compteur à zéro ; seuls 'timeout'/'error' comptent."""
    monkeypatch.setattr(policy, "_failures_path", lambda: tmp_path / "f.json")
    policy.record_provider_failure("nyaa", "timeout")
    policy.record_provider_failure("nyaa", "timeout")
    policy.record_provider_failure("nyaa", "empty")  # réponse saine -> reset
    assert "nyaa" not in policy.load_provider_failures()
    policy.record_provider_failure("nyaa", "error")
    policy.record_provider_failure("nyaa", "timeout")
    assert policy.load_provider_failures()["nyaa"] == 2
