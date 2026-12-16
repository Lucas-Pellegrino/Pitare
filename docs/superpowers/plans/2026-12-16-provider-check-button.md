# Bouton « Vérifier tous les providers » sur le badge daemon — Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Une action « Vérifier tous les providers » dans le menu du badge daemon (clic sur la pastille) réactive temporairement tous les providers, lance UNE recherche test, et ne garde actifs que les providers qui ne sont pas en erreur (timeout/error).

**Architecture:** Fonction pure `check_all_providers(client, query)` dans `pitare/providers/policy.py` (testable avec un fake client, aucune route daemon nouvelle — on réutilise `/api/search/torrents` + événements `provider_result` du patch 0009). UI : action ajoutée au menu existant du badge dans `main_window._show_daemon_health`, exécutée via `PollWorker`, résultat affiché via `self.notify(...)` + refresh du badge.

**Tech Stack:** PySide6, pytest (chunks offscreen), i18n fr+en (`pitare/i18n.py`).

Spec : `docs/superpowers/specs/2026-12-16-provider-check-button-design.md` (commit 1e047d5).

---

### Task 1: Test de `check_all_providers` (failing)

**Files:**
- Test: `tests/test_provider_policy.py` (ajouter à la fin)

- [ ] **Step 1: écrire le test**

```python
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
            self.calls.append((pid, on))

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
    # réactivation temporaire des désactivés en premier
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
```

- [ ] **Step 2: run** `QT_QPA_PLATFORM=offscreen py -3.12 -m pytest tests/test_provider_policy.py -q` → FAIL (`check_all_providers` / `CHECK_QUERY` inexistants)

- [ ] **Step 3: commit** (test seul, en notant qu'il échoue)

### Task 2: Implémentation de `check_all_providers` dans `policy.py`

**Files:**
- Modify: `pitare/providers/policy.py` (ajouter à la fin, avant `PROVIDER_DOMAINS` ou après `apply_provider_policy`)

- [ ] **Step 1: code**

```python
# Check manuel de tous les providers (bouton du badge daemon) : une recherche
# test interroge tous les providers en parallèle (patch 0009), on ne garde
# actifs que ceux qui ne sont pas en erreur.
CHECK_QUERY = "ubuntu"


def check_all_providers(client: ElementumClient, query: str = CHECK_QUERY) -> dict:
    """Vérifie tous les providers (meme désactivés, réactivés le temps du check)
    via une recherche test. Garde actifs ceux qui répondent (ok/empty), désactive
    ceux en erreur (timeout/error) ou jamais rapportés. Retourne un récap."""
    recap = {"checked": 0, "ok": 0, "empty": 0, "failed": 0,
             "disabled": [], "reenabled": []}
    try:
        providers = client.list_providers()
    except DaemonError as exc:
        log.warning("check providers: daemon injoignable (%s)", exc)
        return recap
    was_enabled = {p.get("id"): bool(p.get("enabled")) for p in providers}
    # réactivation temporaire des désactivés pour qu'ils soient interrogés
    for pid, on in was_enabled.items():
        if pid and not on:
            try:
                client.set_provider_enabled(pid, True)
            except DaemonError as exc:
                log.warning("check providers: impossible de réactiver %s: %s", pid, exc)
    statuses: dict[str, str] = {}

    def _collect(evt: dict) -> None:
        if isinstance(evt, dict) and evt.get("type") == "provider_result" and evt.get("id"):
            statuses[evt["id"]] = evt.get("status") or "error"

    try:
        client.search_torrents(query, providers_cb=_collect)
    except DaemonError as exc:
        log.warning("check providers: recherche test a échoué (%s)", exc)
    for pid, on in was_enabled.items():
        if not pid:
            continue
        recap["checked"] += 1
        status = statuses.get(pid, "timeout")  # jamais rapporté = en erreur
        if status in ("ok", "empty"):
            recap[status] += 1
            try:
                client.set_provider_enabled(pid, True)
                if not on:
                    recap["reenabled"].append(pid)
                record_provider_failure(pid, "ok")
            except DaemonError as exc:
                log.warning("check providers: impossible de garder %s actif: %s", pid, exc)
        else:
            recap["failed"] += 1
            recap["disabled"].append(pid)
            try:
                client.set_provider_enabled(pid, False)
                record_provider_failure(pid, status)
            except DaemonError as exc:
                log.warning("check providers: impossible de désactiver %s: %s", pid, exc)
    return recap
```

- [ ] **Step 2: run** `QT_QPA_PLATFORM=offscreen py -3.12 -m pytest tests/test_provider_policy.py -q` → PASS
- [ ] **Step 3: commit**

### Task 3: i18n fr + en

**Files:**
- Modify: `pitare/i18n.py`

- [ ] **Step 1:** ajouter (fr, près de `daemon.health.refresh` ~ligne 152) :
```python
"daemon.health.check_providers": "Vérifier tous les providers",
"daemon.check.running": "Vérification des providers…",
"daemon.check.done": "{checked} providers vérifiés · {ok} actifs · {failed} désactivés",
"daemon.check.fail": "Vérification des providers impossible (daemon injoignable)",
```
(en, ~ligne 634) :
```python
"daemon.health.check_providers": "Check all providers",
"daemon.check.running": "Checking providers…",
"daemon.check.done": "{checked} providers checked · {ok} active · {failed} disabled",
"daemon.check.fail": "Provider check failed (daemon unreachable)",
```
- [ ] **Step 2:** run `QT_QPA_PLATFORM=offscreen py -3.12 -m pytest tests/test_i18n.py tests/test_provider_policy.py -q` → PASS (parité fr/en)
- [ ] **Step 3:** commit

### Task 4: Action dans le menu du badge daemon + worker

**Files:**
- Modify: `pitare/ui/main_window.py`

- [ ] **Step 1:** extraire un helper testable et ajouter l'action dans `_show_daemon_health` :
```python
def _daemon_menu_items(self) -> list[tuple[str, bool, object]]:
    """(texte, enabled, callback) du menu du badge daemon — testable sans QMenu.exec."""
    items = [(t, False, None) for t in self._daemon_health_menu_texts()]
    items.append((tr("daemon.health.refresh"), True, self._refresh_daemon_label))
    items.append((tr("daemon.health.check_providers"), True, self._check_providers))
    return items

def _show_daemon_health(self) -> None:
    menu = QMenu(self)
    for text, enabled, cb in self._daemon_menu_items():
        act = menu.addAction(text)
        act.setEnabled(enabled)
        if cb is not None:
            act.triggered.connect(cb)
    menu.exec(self.daemon_label.mapToGlobal(self.daemon_label.rect().bottomLeft()))

def _check_providers(self) -> None:
    """Vérifie tous les providers en arrière-plan (bouton du badge daemon)."""
    if getattr(self, "_check_worker", None) is not None and self._check_worker.isRunning():
        return
    from .workers import PollWorker, bind_worker
    from ..providers.policy import check_all_providers
    self.notify(tr("daemon.check.running"), "info")
    w = PollWorker(lambda: check_all_providers(self.client))
    bind_worker(self, '_check_worker', w)
    w.done.connect(self._on_check_done)
    w.failed.connect(lambda _m: self.notify(tr("daemon.check.fail"), "error"))
    w.start()

def _on_check_done(self, recap: dict) -> None:
    if recap.get("checked", 0) == 0:
        self.notify(tr("daemon.check.fail"), "error")
    else:
        self.notify(
            tr("daemon.check.done").format(
                checked=recap["checked"],
                ok=recap["ok"] + recap["empty"],
                failed=recap["failed"],
            ),
            "success" if not recap["failed"] else "warning",
        )
    self._refresh_daemon_label()
```
- [ ] **Step 2:** test dans `tests/test_ui_sidebar.py` (ou nouveau `tests/test_ui_daemon_menu.py`) : instancier la fenêtre (fixture existante, voir test_ui_sidebar) et vérifier `any(text == tr("daemon.health.check_providers") for text, _, _ in window._daemon_menu_items())` + simuler `_on_check_done` avec un récap et vérifier le toast (spy sur `window.notify`).
- [ ] **Step 3:** run chunk offscreen → PASS
- [ ] **Step 4:** commit

### Task 5: Vérification globale

- [ ] Run chunks : `test_provider_policy.py test_i18n.py test_ui_sidebar.py test_ui_daemon_menu.py test_daemon_client.py test_config.py`
- [ ] `git status` propre, log des commits
