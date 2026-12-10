# CHANGELOG

## v0.3.0 — 2026-12-10

Stabilisation post-audit (voir `docs/AUDIT-3.md`).

### Core / stabilité
- Jamais de `QThread.terminate()` : annulation coopérative (`pitare/ui/workers.py`), join propre des threads multi-query
- `library.json` / `settings.json` / cache TMDB : lock + écriture atomique (tmp + replace) + validation des types au chargement
- `QPixmap` construit uniquement dans le thread GUI (pool de vignettes émet des bytes)
- Appels réseau de polling (santé daemon, playback, téléchargements, providers, Burst) hors du thread UI (`PollWorker`) + timeouts connect/read séparés (2 s / 5 s)
- Démarrage du daemon en arrière-plan (fenêtre réactive immédiatement)
- Fermeture propre : lecteur arrêté + `stop_playback` côté daemon
- Daemon lancé depuis un chemin stable (`%APPDATA%/pitare/bin/elementum.exe`) : plus de popup pare-feu Windows à chaque lancement ; bouton « Purger le daemon extrait » (réinstallé au prochain lancement)
- Plus de mise à jour automatique du daemon (les binaires officiels n'ont pas l'API `/api`) ; bouton « Redémarrer le daemon » dans Paramètres

### UI
- Onglet Paramètres dédié (plus de boîte de dialogue) avec visibilité des providers Burst/tiers du daemon
- Écran d'accueil de la recherche : suggestions, tendances, reprendre la lecture
- Définitions de providers perso au format Burst JSON (`daemon/providers/*.json`)
- Recherche épisodes multi-queries en parallèle (SxxEyy + absolu + titres alt)
- Entrée clavier sur toutes les grilles/listes ; contraste WCAG AA (danger, pill daemon) ; focus visible (checkbox/slider) ; confirmations avant suppressions
- Providers légaux cochables ; états « Réessayer » et « Aucun stream » ; filtre 4K/2160p unifié ; i18n FR/EN complète (accents restaurés)

### CI / packaging
- Workflow `test.yml` : les 295 tests tournent en CI (offscreen, 100 % offline)
- Jobs daemon linux amd64/arm64 (artefacts patchés pour les .deb) ; guard tag == version ; SHA256SUMS dans les releases
- `screenshots.yml` : fallback push direct si create-pull-request échoue ; chemins i18n/thème inclus
- `pitare.spec` versionné ; deps bornées en version haute ; `__version__` lu depuis les métadonnées
