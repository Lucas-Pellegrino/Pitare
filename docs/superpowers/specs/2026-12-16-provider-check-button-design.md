# Design — Bouton « Vérifier tous les providers » sur le badge daemon

Date : 2026-12-16

## Objectif

Ajouter une action « Vérifier tous les providers » dans le menu du badge status
du daemon (clic sur la pastille daemon de la sidebar). Le check porte sur **tous**
les providers, y compris ceux désactivés : ceux-ci sont réactivés temporairement,
testés, puis seuls ceux qui ne sont pas en erreur restent actifs.

## Définitions

- **Check** : lancer une recherche brute fixe via `GET /api/search/torrents?query=<requête test>`
  (patch daemon 0001 + 0009) et lire les événements `provider_result`
  (`status` ∈ `ok` / `empty` / `timeout` / `error`) émis par le daemon.
- **En erreur** : statut `timeout` ou `error`. Un provider `ok` (résultats) ou
  `empty` (répond, 0 résultat) **n'est pas** en erreur et reste actif.
- **Requête test** : constante fixe, ex. `"ubuntu"` — le contenu des résultats
  importe peu, seul le statut par provider compte.

## Comportement

1. Lister tous les providers (`client.list_providers()`).
2. Réactiver temporairement chaque provider désactivé (`set_provider_enabled(pid, True)`).
3. Lancer UNE recherche test (`client.search_torrents(CHECK_QUERY, providers_cb=collect)`)
   — le daemon interroge tous les providers actifs en parallèle.
4. Appliquer la règle :
   - `ok` / `empty` → `set_provider_enabled(pid, True)` (no-op si déjà actif) +
     `record_provider_failure(pid, "ok")` (compteur remis à zéro)
   - `timeout` / `error` → `set_provider_enabled(pid, False)` +
     `record_provider_failure(pid, status)` (compteur incrémenté, cohérent avec
     l'auto-désactivation au seuil FAIL_THRESHOLD=3)
   - provider présent dans la liste mais **absent** des événements (jamais
     rapporté) → traité comme `timeout`
5. Retourner un récap `{checked, ok, empty, failed, disabled: [...], reenabled: [...]}`.
6. UI : toast de récap + refresh du badge santé (`_refresh_daemon_label`).

## Architecture

- `pitare/providers/policy.py` : nouvelle fonction pure/testable
  `check_all_providers(client, query: str = CHECK_QUERY) -> dict`.
  Ne dépend que de l'interface client (list_providers / set_provider_enabled /
  search_torrents / providers_cb) → testable avec un fake client.
- `pitare/ui/main_window.py` : action `tr("daemon.health.check_providers")` ajoutée
  dans `_show_daemon_health()` ; au déclenchement, `PollWorker` appelle
  `check_all_providers`, puis toast (`ui/toasts.py`) + `_refresh_daemon_label()`.
- `pitare/i18n.py` : clés fr + en (parité testée par tests/test_i18n.py).

## Hors scope

- Aucun patch daemon (pas de nouvelle route) : on réutilise `/api/search/torrents`.
- Pas de check individuel par provider : une seule recherche teste tous les
  providers en parallèle.
- Pas de modification de FAIL_THRESHOLD ni de l'auto-désactivation existante.

## Tests

- `tests/test_provider_policy.py` : fake client enregistrant les appels ;
  vérifier réactivation temporaire, règle ok/empty→actif, timeout/error→désactivé,
  provider absent des events → désactivé, récap correct, compteurs d'échecs
  (record_provider_failure) appelés avec le bon statut.
- Test i18n parité fr/en (existant, à compléter avec les nouvelles clés).
- Test du texte du menu daemon (helper `_daemon_health_menu_texts`-style ou
  vérification que l'action check existe dans le menu — via helper direct,
  pas `QMenu.exec`).
