# AUDIT 3 — Stabilisation (2026-12-10)

Audit complet mené en 3 passes parallèles (core/stabilité, UI/UX, tests/CI/packaging) + revue croisée.
Base : 295 tests verts, 21 fichiers UI (~5 900 lignes), 9 067 lignes au total. Verdict UI : 7/10.

## P0 — Crash process / perte de données / bloquant WCAG

| # | Problème | Où |
|---|---|---|
| C1 | `QThread.terminate()` sur workers bloqués HTTP → `QThread destroyed while running` → abort natif (4 widgets) + threads internes `streams_progressive_multi` qui émettent après la fin | `main_window.py:404`, `media_detail_page.py:434`, `catalogue.py:243`, `anime_tab.py:304`, `client.py:511-516` |
| C2 | `library.json` / `settings.json` / `tmdb_cache.json` écrits sans lock ni atomicité, depuis UI + workers → JSON tronqué = perte silencieuse | `library.py:48`, `config.py:69`, `anime.py:279,317` |
| C3 | `QPixmap` construit dans le pool de threads (`_FetchTask.run`) → crash aléatoire Windows | `thumbnails.py:82-85` |
| C4 | `library.json` = JSON valide non-dict → `AttributeError` au démarrage ; `settings.json` types invalides → crash (`window_geometry.encode`) | `library.py:38-46`, `config.py:54-67`, `main_window.py:103` |
| C5 | Appels réseau bloquants (30 s) dans le thread UI : health (timer 10 s), poll playback (2 s), status downloads (2 s), `list_providers` à l'ouverture des params, `ensure_burst` (minutes), `ensure_running` au lancement ; `ReadFile` mpv sans timeout sur Windows | `main_window.py:441,689`, `downloads_view.py:94`, `settings_view.py:313,349-380`, `app.py:158`, `player.py:104` |
| C6 | Fermeture : mpv et la session daemon laissés ouverts | `main_window.py:408-427` |
| C7 | Workers ne catchant que `DaemonError` → UI bloquée « chargement » sans `failed` | `media_detail_page.py:61-71`, `catalogue.py:100-103` |
| U1 | Clavier : Entrée/Espace ne font rien sur les grilles/listes (seul `clicked`) | 7 vues (`search_tab`, `catalogue`, `anime_tab`, `library_view`, `media_detail_page`, `episode_dialog`) |
| U2 | Contraste WCAG A en échec : pill daemon blanc sur `#34D399` (1.92:1), boutons `danger` blanc sur `#F87171` (2.77:1) | `theme.py:75-79,123`, `tokens.py:47` |
| U3 | Focus supprimé (et non stylé) sur checkbox/slider | `theme.py:297,308` |
| U4 | Actions destructives sans confirmation : supprimer œuvre+historique, supprimer torrent, vider la file | `library_view.py:229-238`, `downloads_view.py:149-160`, `queue_panel.py:57-59` |
| T1 | `scripts/fetch_elementum.py` fantôme appelé par 3 scripts de build → jobs deb CI cassés (+ embarqueraient le daemon non patché) | `build_deb.sh:29`, `build_windows.bat:12`, `build_appimage.sh:16` |
| T2 | Aucun workflow CI ne lance les 295 tests | `.github/workflows/` |
| T3 | `screenshots.yml` échoue (create-pull-request, réglage repo) | `screenshots.yml:16-33` |

## P1 — Majeurs

Core : 2 instances concurrentes (pas de lock inter-process) ; `streams_progressive_multi` join 200 s insuffisant ; `_log_file` fd leak ; `resp.close()` manquants ; settings daemon non atomique ; `elementum_default_settings.json` absent du build → crash ; `_on_escape` ignore le worker play ; 2 workers auto-next concurrents ; `record_play` réécrit tout library.json toutes les 2 s ; subliminal region globale (race) ; `.burst_version` écrit avant succès ; `worker.wait(2000)` dans des slots UI ; zip extractall sans hash épinglé ; timeout connect=read=30 s.

UI : providers légaux case non cliquable (`ItemIsUserCheckable` retiré, `settings_view.py:160`) ; icônes fiche invisibles en thème clair (`tokens("dark")` en dur) ; grille Bibliothèque tronquée à 1 ligne ; bouton Supprimer perd `danger` (ordre setObjectName) ; barre de progression perdue au chargement vignette bibliothèque ; Espace déclenche play/pause avec focus sur bouton/checkbox ; filtre 4K vs 2160p incohérent ; pas de bouton Réessayer hors fiche détail ; fiche détail 0 stream = table vide ; clic card bibliothèque = lecture directe (incohérent).

Tests/CI : pas de tests démarrage/arrêt daemon réel, daemon down au lancement, settings corrompu, play() erreur/timeout ; tests flaky (qWait, deadlines) ; couplage aux privés (~200 refs) ; spec non versionné (`*.spec` gitignored) et divergent du .bat ; pyproject deps non épinglées, `__version__` 0.1.0 ≠ 0.3.0 ; image Docker tag flottant ; pas de SHA256SUMS/changelog/signature ; README/HANDOFF périmés (port 7070, updater, 71 tests).

## P2 — Dette

Textes en dur non i18n (liste dans rapport UI §P2-1) ; accents FR absents dans le catalogue i18n ; `queue.empty`/`copy.magnet` définis mais inutilisés ; formats date/nombre non localisés ; raccourcis non documentés ; mode TV incomplet (2 polices scalées par str.replace, cible toast 20px) ; toasts sans plafond ; fichiers gros (`search_tab` 873, `main_window` 859, `media_detail_page` 732, `settings_view` 531) avec coupures proposées (voir rapport UI §5).

## Ce qui marche bien (à préserver)

Vendor pristine + patches au build (SHA pinné, fail-fast) ; suite 100 % offline (FakeSession) ; extraction daemon chemin stable + purge testés ; tokens centraux + contrastes mesurés ; workers avec annulation coopérative dans search_tab ; parité i18n FR/EN parfaite ; `tr_plural` ; geometry persistée ; path traversal/SSRF vérifiés OK (providers_custom, thumbnails whitelist, host 127.0.0.1).

## Plan de stabilisation

Voir `docs/superpowers/plans/2026-12-10-stabilisation.md` : tâches ordonnées P0 core → P0 UI → P1 rapides → CI/docs.
