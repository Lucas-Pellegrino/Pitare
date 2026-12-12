# AGENTS.md — Règles de travail de cette session (à respecter impérativement)

Ces règles ont été écrites après un retour utilisateur sévère. Elles priment sur
toute habitude par défaut.

## Méthode superpowers — invocation obligatoire
0. **Invoquer le skill superpowers pertinent AVANT toute action ou réponse**, même à
   1 % de pertinence (règle de `superpowers:using-superpowers`). Les skills de
   processus (brainstorming, debugging) priment sur les habitudes par défaut ;
   ce AGENTS.md prime sur les skills.

   | Situation | Skill à invoquer avant d'agir |
   |---|---|
   | Nouvelle fonctionnalité, idée, modification de comportement | `superpowers:brainstorming` |
   | Spec validée, tâche multi-étapes | `superpowers:writing-plans` |
   | Implémentation d'une feature ou d'un bugfix | `superpowers:test-driven-development` |
   | Bug, test qui échoue, comportement inattendu | `superpowers:systematic-debugging` |
   | 2+ problèmes indépendants à investiguer | `superpowers:dispatching-parallel-agents` |
   | Tâche terminée, grosse feature, avant merge | `superpowers:requesting-code-review` |
   | Avant d'affirmer « c'est bon / ça passe » | `superpowers:verification-before-completion` |
   | Fin de branche de feature | `superpowers:finishing-a-development-branch` |

## Processus
1. **Plan avant code, toujours.** Annoncer scope + étapes + critère de vérification
   avant la première édition de fichier. Aucun traitement « à l'arrache ».
2. **Jamais « réglé » après quelques actions rapides.** Une tâche est terminée
   quand la vérification le prouve (tests + captures revues), pas à la fin de l'écriture.
3. **Ne pas deviner le problème de l'utilisateur.** Sa formulation est le spec.
   Creuser d'abord ce qu'il dit ; en cas d'incompréhension, poser UNE question courte.
4. **Boucles capture → critique → correction → re-vérification.** Commit par passe
   significative. Dire honnêtement ce qui n'a pas été vérifié.
5. **Communiquer sans enfouir** : si blocage, dire exactement quoi et pourquoi.

## Design / UI (Qt/PySide6)
6. **Skills de référence lus en entier et appliqués**, pas juste cités :
   - `jakubkrehel/skills` : better-interface (revue evidence-based, états
     vide/chargement/erreur, sévérité) + better-ui (rayons imbriqués, ombres vs
     bordures, alignement optique)
   - `raphaelsalaja/userinterface-wiki` : 152 règles UI (skills.sh)
   - `pyqt-expert` (LobeHub) : PySide6 desktop, QSS premium, séparation UI/logique
   - `TheQtCompanyRnD/agent-skills` (officiel Qt) : revue Qt, style Fusion cross-platform
   - Références archivées dans `docs/DESIGN_SKILLS.md` ; design system dans `docs/DESIGN.md`
7. **Barre de qualité mesurable** : `tests/test_design_tokens.py` calcule les
   contrastes WCAG et vérifie la présence des états dans le QSS. Toute évolution
   UI doit garder ces tests au vert.
8. **Captures d'écran** : `scripts/capture_screenshots.py` (Qt offscreen, stub API)
   régénère `docs/screenshots/*.png` **en local** :
   `QT_QPA_PLATFORM=offscreen QT_QPA_FONTDIR=/c/Windows/Fonts py -3.12 scripts/capture_screenshots.py`
   → à lancer et committer après toute modif de `pitare/ui/**` (pas de CI dessus).

## Mémoire projet (leçons actées)
- **Aucune hypothèse sans fait concret** : ne pas supposer une cause sans preuve
  (log, repro, mesure). Toujours étayer par un fait observé.
- **On reproduit avant de corriger** : un bug se reproduit d'abord (API, log,
  test), la correction vient ensuite et la re-vérification prouve le fix.
- **On recherche plutôt que deviner** : docs officielles, code source, web quand
  nécessaire — pas de supposition sur le comportement d'une API externe.

## Contraintes projet
9. Communication app ↔ daemon Elementum : **127.0.0.1 uniquement**.
10. Providers préconfigurés = **uniquement contenu libre de droits** ; ajout de
    providers tiers avec avertissement de responsabilité.
11. Licence GPL v3 (cohérence avec Elementum).

## Build, CI & daemon (leçons opérationnelles)
12. **Le daemon Elementum n'est JAMAIS compilé en local** (cgo + libtorrent RC_1_1 + boost
    1.72.0 + OpenSSL 1.1.1w épinglés par libtorrent-go ; ni MSYS2 ni WSL/docker sur le
    poste de dev) -> décision actée : compilation 100 % CI. Le workflow `build-packages.yml` ne tourne
    **que sur les tags v* et en workflow_dispatch** (~20 min, pour ménager le quota Actions) ;
    le workflow `test` tourne sur les push main.
13. **En local, on PULL le daemon de la CI** : `scripts/ensure_daemon.py` télécharge l'artefact
    `elementum-windows-x64` du dernier run `build-packages.yml` en succès (via `gh`) et
    vérifie que le binaire contient les routes de `patches/elementum/*.patch` (extraites
    automatiquement des patches). `build_windows.bat` appelle ce script (step 1) :
    `/rebuild-daemon` = re-pull forcée, `/sync` = dispatch CI sur la branche courante (push
    requise) si les patches locaux sont plus récents que l'artefact.
14. **Un exe buildé en local embarque `build/bin/elementum.exe` tel quel** (`pitare.spec`, var
    d'env `PITARE_DAEMON_BIN` = BUILD-time only, pas runtime). Binaire absent/stale = daemon
    sans les patches (ex. plus de `/api/{movies,shows}/discover` -> fallback client-side).
    Les `.deb` n'embarquent JAMAIS le daemon (`PITARE_DAEMON_BIN` vide côté CI Linux) : il est
    installé dans `/usr/bin/elementum` et trouvé via le PATH.
15. **Vérifier qu'un binaire est patché** : grep des routes dans le binaire NU
    (`movies/discover`, `shows/discover`, `search/torrents`). PAS dans l'exe onefile :
    PyInstaller compresse les binaires embarqués, le grep n'y trouve rien. Pour l'exe, preuve
    live : lancer l'exe puis `curl http://127.0.0.1:65220/api/movies/discover?with_genres=28&limit=1` -> 200.
16. **vendor/elementum reste pristine** : aucune modification jamais commitée. Les patches
    vivent dans `patches/elementum/*.patch` et s'appliquent au build par
    `git apply --directory=vendor/elementum <patch>` — le `--directory=` est OBLIGATOIRE
    (sans lui, git apply résout les chemins depuis la racine du repo Pitare et sort 0 en
    silence sans rien appliquer). Patches cumulatifs : appliquer dans l'ordre alphabétique,
    revert par `git apply -R` en ordre inverse, puis vérifier `git status --porcelain
    vendor/elementum` vide. Les fichiers générés par le bundle (config/default_settings.xml,
    ui/strings/, providers/burst/providers.json + icons/) sont gitignorés.
17. **Build exe local** : tuer d'abord les process `pitare`/`pitare_dbg`/`elementum`
    (powershell Stop-Process), puis `py -3.12 -m PyInstaller --clean --noconfirm pitare.spec` ;
    smoke : `timeout 12 ./dist/pitare.exe` (RC=124 = OK, l'app tourne encore au timeout) ;
    TOC : `printf 'l\nq\n' | py -3.12 -m PyInstaller.utils.cliutils.archive_viewer dist/pitare.exe`.
18. **CI / release** : le tag doit matcher la version de `pyproject.toml` (garde-fou CI).
    `gh run list/view/watch`, logs `gh run view <id> --log`, artefacts
    `gh run download <run-id> -n <name> -D <dir>` (cwd = racine du repo git). Release : bump
    pyproject + `pitare/__init__.py` + CHANGELOG, tag v*, push -> build-packages publie la release.
19. **Daemon standalone en local** : `elementum -configPath=<settings.json> -localHost=127.0.0.1
    -localPort=65220 -disableBackup -disableLibrarySync` (bundle {Version,Info,Platform,Settings},
    généré comme `pitare/daemon/manager.py::_ensure_settings_file`). Port app = 65220
    (`pitare/config.py`).

## Pièges environnement Windows / Git Bash
- `python3` n'existe pas sur le poste -> utiliser `py -3.12`. Fichiers repo en CRLF : écrire/
  éditer via heredoc `py -3.12` (les .bat/.sh gardent leurs CRLF) ; dans un script shell, les
  continuations de ligne sont un backslash SIMPLE (un double backslash casse la continuation).
- pytest et captures : **uniquement en background chunkés** (~6 groupes, logs dans
  `C:\Users\hz230\.vibe\tmp/*.log`) — un run full est tué vers 65 % par le watchdog ; ne JAMAIS
  tuer de process python globalement.
- Sous-agents : `tools.agents.spawn` (noms uniques et réservés), review spec puis qualité
  après chaque tâche, pas 2 implémenteurs en parallèle. Tests de menus contextuels : appeler le
  helper directement, pas `QMenu.exec`.
- i18n : fr + en obligatoires, parité testée.
