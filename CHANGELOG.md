# CHANGELOG

## Non publié

### Supprimé
- **AniList retiré** : l'onglet Anime et la recherche unifiée sont 100 % TMDB (daemon patché, `/api/{movies,shows}/discover`). Supprimé : `pitare/anime.py` (GraphQL AniList, `TmdbResolver` + cache disque), les listes AniList (Populaires/Tendance/Saison en cours/Mieux notés), la recherche texte de l'onglet Anime et les filtres sans équivalent discover (format, statut, source, tag, durée, épisodes, adulte). Les anciennes `work_key` `anilist:<id>` restent lisibles (migration des bibliothèques existantes à la charge de l'utilisateur).

### Ajouté
- **Taille du texte réglable** : slider « Taille du texte » dans Paramètres > Apparence (80–200 %, pas de 10, défaut 100 %), appliqué immédiatement au relâchement et persisté (`Settings.text_scale`). Toutes les tailles de police du QSS sont mises à l'échelle uniformément, y compris en mode TV.

## 0.5.3 — 2026-12-16

### Correctifs
- **Genres cassés dans les filtres** : les noms TMDB contenant « & » (ex. « Action & Adventure », « Science-Fiction & Fantastique ») s'affichaient « Action _Adventure » — Qt prenait le & pour un mnémonique dans les chips (GenrePicker) et les chips de filtres actifs. Le texte des boutons est échappé (`qt_amp`, & -> &&) ; les valeurs de filtre restent brutes.
- **Sous-titres automatiques** : `pick_subtitle` ne retombe plus sur une langue non demandée (retourne None) ; le choix « Sans sous-titres » du dialogue n'est plus ignoré (`resolve_languages`) ; pour un film, la recherche part du « Titre + année » de la fiche au lieu du titre brut du torrent (moins de sous-titres hors œuvre).
- **Tri des torrents** : à pertinence égale, la qualité (4K > 1080p > 720p) passe avant le nombre de seeders (`_sort_movie_streams`, `_sort_episode_streams`, `rank_torrents`).

## 0.5.2 — 2026-12-15

### Correctifs (Raspberry Pi — commit a34847a)
- **Player mpv qui plantait au lancement sur Pi 5** : le binaire onefile PyInstaller exporte `LD_LIBRARY_PATH` vers son dossier `_MEIxxx` (vieille libfontconfig embarquée, sans `FcConfigSetDefaultSubstitute`) ; mpv héritait de cet env et crashait (`symbol lookup error: libpangoft2`). `sanitize_child_env()` (`player.py`) retire les entrées `_MEI` de `LD_LIBRARY_PATH`/`DYLD_*`/`LD_PRELOAD` pour les processus externes (mpv, vlc) et pour le lancement du daemon (`daemon/manager.py`).
- **Test** : `test_child_env_strips_meipass_library_paths` utilisait le séparateur `:` en dur → échec sur Windows (`os.pathsep` = `;`) ; il construit maintenant la valeur avec `os.pathsep` (115 tests player/daemon passent en local).

## 0.5.1 — 2026-12-15

### Correctifs (Raspberry Pi / deb arm64 — commit b1b134c)
- **deb arm64** (`scripts/build_deb.sh`) : `chmod 0755` explicite des binaires + vérification ELF avant `dpkg-deb` — l'artefact CI elementum était livré en 644, `shutil.which()` ne le trouvait pas et le daemon ne démarrait jamais sur Pi.
- **Player mpv** (`player.py`) : sortie mpv redirigée vers `~/.config/pitare/player.log` (invisible depuis le .desktop sinon), erreur claire si le binaire est absent du PATH, `--hwdec=auto-safe` sur ARM (`auto` tente vulkan/CUDA et échoue sur Pi 5), `log_tail()`/`exit_code()` pour diagnostiquer un crash au lancement.
- **UI** (`main_window.py`) : alerte avec le journal mpv si le lecteur meurt dans les 3 s après le lancement (avant : aucun message) ; clé i18n `player.crashed_body` (fr/en).
- **Tests** : hwdec ARM, binaire absent, redirection log, log_tail (`tests/test_player.py`).

### CI
- **deb arm64** : la vérification ELF du binaire embarqué n'utilise plus le paquet `file` (absent du conteneur `Dockerfile.arm64` → build QEMU en échec) mais `od` sur l'en-tête ELF (magic, classe 64-bit, e_machine) — `scripts/build_deb.sh`.

## 0.5.0 — 2026-12-15

### Correctifs (revue globale 2026-12-15 — 22 constats, agent kimi-reviewer)
- **Clés d'œuvre normalisées** (`library.py`) : `show`/`serie`/`episode` → `tv` (une série était
  enregistrée `tmdb:movie:<id>`, dispersant favoris/épisodes vus/historique) ; anime :
  AniList prioritaire, sinon `tmdb:tv:<id>` ; les clés legacy restent lisibles en alias (pas de
  migration destructive).
- **Lecture** (`main_window.py`) : « épisode suivant » réparé (`_PlayWorker` déballait un
  couple, le résultat nu plantait en TypeError → la lecture ne partait jamais) ; Échap annule
  VRAIMENT (bump de génération + `cancel_worker` + graveyard — avant, un worker tardif
  démarrait la lecture APRÈS Échap) ; la reprise depuis l'historique conserve les métadonnées
  (work_key/kind/ids/poster/saison/épisode) ; l'auto-next part du média en cours
  (`self.current`), pas de la fiche affichée, avec le même fallback multi-queries ; une reprise
  de série avec saison+épisode part en `type=episode`.
- **Fiche détail** : saison synthétique anime avec `season_number` (recherches en S01E…, plus
  S00E…) ; badges « vu » aussi sur les fiches TMDB sans uri ; mutations vu/bibliothèque avec
  rollback + toast si le daemon échoue (plus d'état fantôme).
- **Divers UI** : `library_view.refresh()` vide `_thumb_items` (plus d'items C++ supprimés
  rappelés au rethème/vignette tardive) ; catalogue : un seul clic sur › affiche la page serveur
  fetchée ; `anime_tmdb_origins: []` conservé tel quel (distinct du défaut `["FR"]`) ;
  résolution TMDB des animes DANS le worker (plus de gel du thread GUI) et `tmdb_id=0` jamais
  persisté sur erreur réseau ; `anime_pool` non envoyé si le daemon ne l'expose pas.
- **SSRF** (`client._resolve_uri`) : schéma http(s) seul, pas d'userinfo, DNS résolu et IP
  link-local/multicast/unspecified/reserved bloquées (métadonnées cloud 169.254.169.254),
  redirects suivis manuellement et revalidés (×5 max), taille plafonnée à 5 Mo. Les IP
  privées/loopback restent autorisées (indexeurs locaux type Jackett).
- **Command palette** : un échec de source retire `_pending` (l'état vide apparaissait
  enfin quand tout échoue), partiels NDJSON branchés (`streams_cb`) + génération + dédup,
  `WA_DeleteOnClose`, Échap annule les recherches en cours.
- **Daemon (patch 0008)** : mutex sur les écritures NDJSON de `/api/search/torrents` (race
  multi-providers) + `c.Request.Context()` (la déconnexion annule la recherche) ; dates
  `date.*`/`air_date.*` validées par `time.Parse` (2020-13-45 → 400 ; un test Go était rouge)
  ; `without_genres` whitelisted + ids genres validés ; page du pool discover en échec → 502
  (plus de pool partiel présenté comme complet) ; nouveau `GET /api/build_info` = digest sha256
  ordonné des patches (embarqué via `//go:embed`, régénéré par la CI avant `make`) — le client
  refuse/remplace un daemon déjà lancé sur 65220 dont le build ne correspond pas.
- **CI / scripts** : job `daemon-tests` (`make test` sur vendor patché, image linux-x64) en
  prérequis des builds daemon ; `manifest.json` (digest + upstream sha) publié avec l'artefact
  Windows et vérifié par `ensure_daemon.py` (remplace la détection par chaînes de routes) ;
  `rebuild_all.py` : groupes de tests calculés depuis `tests/test_*.py` (7 fichiers étaient
  oubliés) et verdict sur le returncode pytest (un crash après les tests ne passe plus vert).
- **Docs** : README des patches 0004-0008 documentés ; DESIGN.md : « thème clair » retiré des
  vues couvertes (supprimé depuis 2026-12-13).

### Ajouté
- **Modernisation UI 2026 (approche « Maximal »)** — spec : `docs/superpowers/specs/2026-12-12-modernisation-ui-design.md`, plan : `docs/superpowers/plans/2026-12-12-modernisation-ui.md` :
  - **Tokens v4** : dérivés d'accent custom en **OKLCH** (désaturation perceptuelle en dark, `accent_text` ajusté jusqu'à 4.5:1), échelle **MOTION** (120/180/260 ms, pop 220/160, shimmer 1.8 s), `surface_highlight` (bord haut des panneaux surélevés), police **Segoe UI Variable** (font système Win11), réglage **« Réduire les animations »** (accessibilité : aucune transition animée).
  - **Fenêtre frameless + titlebar custom Windows 11** (win32 uniquement, kill-switch `win11_frameless`) : barre de titre custom (logo, nom, boutons 46×32 min/max/close, hover close rouge Win11) avec drag/resize/snap natifs via `WM_NCHITTEST` (hit-test factorisé en fonction pure testée), coins arrondis DWM. Hors win32 : barre native inchangée.
  - **Mica Win11** (`win11_mica`, défaut ON) : fond fenêtre translucide + surfaces rgba (sidebar, topbar, volet filtres, menus, palette, toasts) — le matériau DWM transparaît ; `DWMWA_USE_IMMERSIVE_DARK_MODE` pour un Mica sombre en thème dark. Jamais actif en offscreen (captures stables). Contraste testé sur Mica simulé.
  - **Motion tokenisée** : volet filtres et command palette en glissé (géométrie, jamais de `QGraphicsEffect` sur enfant positionné manuellement), toasts avec **barre de progression** de l'auto-dismiss (gèle au survol), skeletons shimmer 1.8 s.
  - **Paramètres** : champ de recherche filtrant les sections + contenu max-width 1080 centré.
  - **Command palette** : section « Récent » (5 dernières actions persistées).
  - Hover carte : bordure accent + surface ; audit iconographie (stroke 1.8 uniforme, caps rondes, test).

### Ajouté (suite)
### Ajouté (suite 2026-12-13)
- **Cards enrichies + hover (2026-12-13)** — spec : `docs/superpowers/specs/2026-12-13-cards-hover-enrichment-design.md`, plan : `docs/superpowers/plans/2026-12-13-cards-hover-enrichment.md` : arrondis **retirés** (cartes plein cadre, `radius=0`, QSS `#cardGrid::item` border-radius 0) ; au **hover**, l'overlay remonte à 30 % et révèle une ligne meta « ★ note · année · 2 genres max » (anime AniList : « N ép. · format », score /100 ramené /10) au-dessus du titre, sans scale (pattern Jellyfin/Overseerr en grille). Hover implémenté dans `CarouselList.set_card_icon_fn` et câblé sur les 6 sites (catalogue, anime, recherche ×4 dont l'ancien hover-preview R14 intégré : backdrop au hover si préchargé, bibliothèque, filmographie fiche détail). Au repos inchangé : chip qualité + badge année + badges vu/bibliothèque + barre de progression + titre. `card_meta()` lit `extra` (TMDB/anime/dict bibliothèque) ; torrents raw = pas de meta.
- **Recherche de torrents depuis la fiche FILM pertinente (2026-12-13)** — spec : `docs/superpowers/specs/2026-12-13-torrent-search-relevance-design.md`, plan : `docs/superpowers/plans/2026-12-13-torrent-search-relevance.md` : la fiche film lançait une seule recherche texte avec le titre localisé (mesure live : « Operation Kabul » -> 0 résultat en raw, 10 via la route imdb). Désormais `search_movies_progressive` : multi-query (`build_movie_queries` : titre+année, titre seul, variante sans accents, titres alternatifs original/EN lus dans la fiche TMDB) **en parallèle de la route native** `/api/movies/{id}/streams`, fusion dedup + tri de pertinence renforcé (`_title_score` accents-insensible, `_sort_movie_streams` multi-titres + bonus année), émissions progressives. Vérifié live : Operation Kabul -> 10/10 résultats pertinents ; non-régression épisode TLOU S01E01 (10 exacts).

- **Volet latéral des filtres (onglets Films/Séries/Anime)** : tous les filtres (films/séries : genre, année, note min., vu, bibliothèque, tri ; anime : format, statut, année, note, tri, source, pays, tag, durée, épisodes, adulte ; panneau « Avancé » et chips des filtres actifs dans les deux cas) déménagent dans un panneau repliable, ouvert/fermé par le bouton « Filtres » de la barre du haut — qui ne garde plus que la liste, le compteur de titres et le bouton réessayer. Le bouton affiche le nombre de filtres actifs (« Filtres (2) »). Le volet s'ouvre **en surimpression à droite** (ombre portée) : la grille de cards ne bouge pas. Contenu aligné en formulaire : labels à largeur uniforme, contrôles qui s'étirent. Panneau stylé (`QWidget#filterDrawer`) avec scroll vertical, fermé par défaut.
- **Bouton « Vider le cache » dans les paramètres** (section Comportement) : supprime les caches régénérables de l'app — vignettes (`thumbs/`), pochettes anime (`anime/`), sous-titres (`subtitles/`) — après confirmation affichant la taille, et indique l'espace libéré. `daemon/`, `bin/`, `settings.json`, `library.json` et les logs sont conservés. Helpers `app_cache_size()` / `clear_app_cache()` dans `pitare/config.py`.
- **Sidebar refondue (2026-12-13)** — plan : `docs/superpowers/plans/2026-12-13-sidebar-modernisation.md` : plus de doublon logo/nom (identité unique dans la titlebar), label « NAVIGATION » supprimé, **topbar supprimée** — la recherche et la pastille daemon déménagent dans la sidebar (haut / pied de page, +~60 px de hauteur pour le contenu), nav en pilules transparentes sans panneau ni barre gauche, bouton replier plein large centré, rail 64 px propre (recherche en icône, daemon en point coloré).
- **Command palette (Ctrl+K) enrichie (2026-12-13)** — plan : `docs/superpowers/plans/2026-12-13-command-palette.md` : navigation clavier complète depuis le champ (↑/↓ avec wrap-around, Home/End, PgUp/PgDn, 1er résultat auto-sélectionné, survol souris = sélection), lignes enrichies (vignette poster 32 px arrondie ou icône de type, sous-ligne « Film · 2019 » / « 1080p · 42 seeds · 1.4 Go »), header « Résultats », état vide « Aucun résultat », footer d'indices clavier.
- **`scripts/rebuild_all.py`** : rebuild complet en une commande — `py -3.12 scripts/rebuild_all.py [--shots] [--skip-tests] [--force-daemon] [--sync]` — kill des process, vérification/pull du daemon CI patché, build PyInstaller + zip, smoke (l'exe tourne encore à 12 s) + check live du daemon embarqué (`GET /api/movies/discover` → 200), suite pytest en 6 groupes parallèles, captures offscreen en option. Chaque étape est PASS/FAIL, exit 1 si échec.

### Supprimé
- **Header de page « #pageTitle » (2026-12-13)** — spec : `docs/superpowers/specs/2026-12-13-grids-fullwidth-design.md` : supprimé sur toutes les pages principales (la sidebar suffit) — ~32 px de hauteur gagnés par page ; la page détail reste plein écran (marges à 0). Règle QSS `QLabel#pageTitle` retirée.
- **Toast « Reprendre » au lancement** : supprimé — la section **Reprendre** de l'accueil (affichée au démarrage) suffit pour relancer une lecture en cours.
- **Thème clair (2026-12-13)** : supprimé — dark est le seul thème. Plus de combo dans les paramètres, clés i18n retirées, `LIGHT_TOKENS`/`GRAY_LIGHT` et branches light nettoyées (`tokens.py`, `thumbnails.py`, `empty_state.py`), et les anciennes configs `"theme": "light"` sont normalisées à `"dark"` au chargement.

### Ajouté (suite 2026-12-13, thème + fond)
- **Fond de fenêtre en dégradé (2026-12-13)** — spec : `docs/superpowers/specs/2026-12-13-dark-only-gradient-bg-design.md`, plan : `docs/superpowers/plans/2026-12-13-dark-only-gradient-bg.md` : plus de fond gris uni, mais un **dégradé linéaire vertical** `qlineargradient` (haut → bas) — stop haut = gris sombre `GRAY_DARK[900]` **teinté à 14 % avec la couleur d'accent** (indigo par défaut, ou l'accent custom des paramètres), stop bas = quasi-noir `GRAY_DARK[950]`. Peint dans le QSS (`QMainWindow`) ET dans `MainWindow.paintEvent` (c'est lui qui est visible en Mica, le QSS ne peint pas une top-level translucide). **Légère transparence** : alpha **0.92** sur les stops quand Mica est actif (le matériau DWM transparaît à 8 %), fenêtre opaque sinon — alpha jamais 0 (anti click-through DWM). Tokens `win_grad_top`/`win_grad_bottom` ; tests : stops qui suivent l'accent, alpha 0.92/opaque, paintEvent peint le dégradé avec alpha ≥ 1 partout.
- **Colorpicker pour la couleur d'accent (2026-12-13)** : bouton « goutte » (nouvelle icône `drop`) à côté du champ hex + de la pastille d'aperçu dans les paramètres → `QColorDialog` avec la couleur courante présélectionnée ; la hex choisie est écrite dans le champ et suit le circuit existant (pastille + bouton Appliquer via `_on_accent_changed`). Annulation = aucun changement. Champ hex manuel conservé. Test : `test_accent_colorpicker_writes_hex_and_cancel_keeps` (QColorDialog monkeypatché).

### Ajouté (suite 2026-12-13, source TMDB pour l'onglet Anime)
- **Listes d'animés TMDB à côté d'AniList (2026-12-13)** — spec : `docs/superpowers/specs/2026-12-13-anime-tmdb-source-design.md`, plan : `docs/superpowers/plans/2026-12-13-anime-tmdb-source.md` : 4 nouvelles entrées « TMDB · … » dans la combo de l'onglet Anime (Sorties récentes / Populaires / Mieux notés / Films d'animation), alimentées par `/api/{shows,movies}/discover?with_genres=16&with_keywords=210024` (mesuré en live : 4444 séries 100 % japonaises ; « sorties récentes » = `air_date.gte=<today-30>` qui filtre sur la date du **dernier épisode diffusé** — `sort_by=last_air_date.desc` est ignoré par TMDB, mesuré). **Une entrée = une source : AniList et TMDB ne sont jamais mélangés.** En source TMDB, les filtres AniList sont grisés ; les cards ouvrent la fiche détail TMDB standard (recherche d'épisodes native, pas de résolution par titre). Patch daemon **0004** (`patches/elementum/0004-api-discover-keywords-airdate.patch`) : `with_keywords`/`without_keywords` validés, `air_date.*` (shows), `date.*` accepte YYYY-MM-DD, et `GET /api/discover/params` pour détecter un daemon trop ancien (entrées TMDB grisées + tooltip). Client : `discover_params()` + `anime_tmdb_params()`. Capture : `07j-anime-tmdb.png`.

### Ajouté (suite 2026-12-13, sélecteur de genres en chips)

- **GenrePicker : sélection des genres en chips toggle + segmented ET/OU (2026-12-13)** — spec : `docs/superpowers/specs/2026-12-13-genre-picker-chips-design.md`, plan : `docs/superpowers/plans/2026-12-13-genre-picker-chips.md` : nouveau composant `pitare/ui/genre_picker.py` (chips `QPushButton#chipSoft:checked` — style existant testé WCAG AA — dans un `FlowLayout`, + segmented control 2 boutons `#segControl` pour le mode OU/ET ou Inclure/Exclure), qui remplace les `QListWidget` à checkboxes peu lisibles de l'onglet **Anime** (`genre_list`/`genre_mode`) et du panneau avancé **Films/Séries** (`adv_genre_list`/`adv_genre_mode`). Sélection visible en permanence, clic direct, clavier OK. Les requêtes reçoivent exactement les genres cochés (AniList `genre_in`/`genre_not_in`, discover `with_genres` sep OU/ET, TMDB anime `with_genres=16,…`/`without_genres`). Captures : `07i-anime-filter-drawer.png`, `07g-films-advanced.png`, `07j-anime-tmdb.png`.

### Ajouté (suite 2026-12-13, grilles pleine largeur)
- **Grilles de posters pleine largeur + pagination compacte (2026-12-13)** — spec : `docs/superpowers/specs/2026-12-13-grids-fullwidth-design.md`, plan : `docs/superpowers/plans/2026-12-13-grids-fullwidth.md` : les cards sont à **taille dynamique** (200–300 px, ratio 2:3) calculée depuis la largeur de la fenêtre (`CarouselList.set_dynamic_cards(True)` + signal `card_size_changed`) — la grille occupe toute la largeur, plus de vide latéral. `compose_card(size=…)` + `ThumbnailLoader` en résolution originale (les consommateurs scalent au dessin). Recomposition des cards au resize. Actif sur Anime, Films/Séries, la filmographie de la fiche personne, et Recherche/Bibliothèque **en mode grille** (le carrousel horizontal garde la taille fixe 200 px). **Pagination** d'Anime/Catalogue déplacée dans la barre du haut en version compacte (chevrons seuls + « 1 / 3 », clé i18n `pager.page_short`) : la ligne du bas disparaît.

### Ajouté (suite 2026-12-13, filtres actifs en source TMDB)

- **Filtres fonctionnels sur les listes « TMDB · … » de l'onglet Anime (2026-12-13)** — spec : `docs/superpowers/specs/2026-12-13-anime-tmdb-filters-design.md`, plan : `docs/superpowers/plans/2026-12-13-anime-tmdb-filters.md` : en source TMDB, les filtres supportés par `/api/{kind}/discover` (whitelist daemon 0003+0004, **mesuré en live**) sont actifs et filtrent la liste : **année** (`date.gte/lte`, 4444→144 pour 2019), **note min** (`vote_average.gte`), **tri** (combo repeuplée en `sort_by` TMDB), **genre** (exclure → `without_genres` ; inclure → AND `with_genres=16,…`, très restrictif à cause du mot-clé anime, tooltip explicite), **pays** (`with_origin_country`), **langue originale** (nouvelle combo, `with_original_language=ja`). Genres TMDB chargés via `/api/{kind}/genres` (ids en `UserRole`). Restent grisés (pas d'équivalent discover) : recherche texte (la route `/api/shows/search` est en conflit avec `/:tmdbId` → 400, mesuré), format, statut, source, tag, durée, épisodes, adulte. Chips des filtres actifs + compteur « Filtres (n) » en TMDB. Aucun patch daemon. Capture : `07j-anime-tmdb.png` (filtres actifs).

### Correctifs
### Ajouté (suite 2026-12-13, logo + loader)

- **Logo vectoriel embarqué + Loader global (2026-12-13)** — spec : `docs/superpowers/specs/2026-12-13-logo-loader-design.md`, plan : `docs/superpowers/plans/2026-12-13-logo-loader.md` : le `QLabel("P")` de la titlebar et la pastille dessinée du splash sont remplacés par le vrai logo SVG (`assets/logo/pitare-mark.svg`, embarqué dans l'exe via `pitare.spec`), rendu par `QSvgRenderer` à `taille × dpr` et **recoloré selon la couleur d'accent** des paramètres (titlebar + splash + Loader, via `_apply_settings`). `Spinner` est remplacé partout par `Loader` (`pitare/ui/logo.py`) : arc 270° + **traînée conique** sur anneau de fond, `reduce_motion`/offscreen = arc statique sans timer, timer actif seulement quand le widget est visible. Assets générés par `scripts/export_logo_assets.py` : PNG @1x/@2x (16–256 px) + `pitare.ico` multi-résolutions (écrit à la main, sans Pillow). Captures : `00-splash.png`, `16-busy-overlay.png`.

### Correctifs (suite 2026-12-13)
- **Fiche détail : synopsis tronqué + casting illisible** — le hero était en hauteur FIXE 340 px avec le synopsis clampé à 2 lignes (crop sans ellipse) et le casting en `rgba(255,255,255,0.6)`. Le hero a désormais une hauteur **minimale** de 340 px et grandit avec son contenu (la fiche scrolle) : synopsis affiché en entier ; `#heroCast` passe à alpha 0.88 et les liens `<a>` prennent `accent_text` (contraste testé ≥ 4.5:1 sur le scrim sombre), souligné au survol. Tests : `test_hero_overview_not_clipped_hero_grows`, `test_hero_cast_link_color_in_qss`.

- **Command palette : fond transparent sur Win11** — cause racine mesurée sur la plateforme réelle : avec `WA_TranslucentBackground` (posée pour laisser voir le Mica), le QSS ne peint **pas** le fond d'une fenêtre top-level translucide (100 % des pixels alpha=0 sans paintEvent, `WA_StyledBackground` seul ne suffit pas) -> la liste des résultats flottait sur la page derrière. `CommandPalette.paintEvent` peint désormais explicitement fond + bordure + coins arrondis (même pattern que `MainWindow.paintEvent`, 0 % alpha=0 avec). Test de régression : `_paint_background` peint un pixel alpha>0.
- **Fenêtre frameless + Mica : plus aucun pixel alpha=0 dans la fenêtre** — le DWM hit-teste les fenêtres `WS_EX_LAYERED` **pixel par pixel** (alpha 0 = click-through, et ce test prime sur `WM_NCHITTEST`) : le fond Mica était `rgba(...,0)` et le QSS ne peint pas forcément le fond de la fenêtre top-level translucide -> zones "vides" (topbar, marges) laissaient passer la souris jusqu'au bureau. `win_bg` Mica passe à alpha 0.04 (Mica toujours visible à 96 %) + `MainWindow.paintEvent` peint explicitement le fond sur toute la fenêtre avec alpha >= 1 garanti. Vérifié sur la plateforme réelle : 0 pixel alpha=0 / 230400. Tests : alpha `win_bg` mica dans ]0, 0.1].
- **Fenêtre frameless + Mica : clics qui passaient « à travers » la fenêtre jusqu'au bureau** — cause racine : avec Mica, le fond fenêtre est `WS_EX_LAYERED` avec alpha=0 (`win_bg` transparent) et la topbar n'a pas de fond peint ; pour les points `HTCLIENT`, le code laissait `DefWindowProc` répondre à `WM_NCHITTEST`, qui applique le hit-test **par alpha** des fenêtres layered -> pixels alpha=0 = click-through (survol/clic sur les icônes du bureau sous la fenêtre, drag impossible par endroits). `nativeEvent` répond désormais **toujours** lui-même (y compris `HTCLIENT`). Test de régression : `nativeEvent(WM_NCHITTEST)` renvoie `(True, HTCLIENT)`/`(True, HTCAPTION)`.
- **Fenêtre frameless : clics décalés à l'échelle != 100 % (ex. 150 %)** — cause racine mesurée (sonde Win32 sur le HWND réel, DPI fenêtre 144) : `WM_NCHITTEST` envoie `lParam` en **pixels physiques** écran, mais `mapFromGlobal()` en Qt6 attend des coordonnées **logiques** -> tout le hit-test était décalé d'un facteur DPR : à 150 %, le tiers droit/bas de la fenêtre répondait « resize » et les boutons min/max/close étaient incliquables. Conversion `physical_to_logical(x, y, devicePixelRatioF())` avant le hit-test (`pitare/ui/titlebar.py`), tests de régression HiDPI. **Ordre `setWindowFlags` avant `restoreGeometry`** (changer les flags reset la géométrie) + fallback taille par défaut clampée à l'écran si la géométrie sauvée est invalide (hors écran / écran changé) — sinon la fenêtre retombait à 960×600.
- **Volet de filtres invisible dans l'exe réel** (cliquable mais non peint) — cause racine : l'ombre portée `QGraphicsDropShadowEffect` posée sur le volet, un enfant positionné manuellement (hors layout) ; sur la plateforme réelle Windows, ce couple effet+positionnement manuel fait que le widget n'est jamais rendu (reproduit hors PyInstaller, plateforme réelle). L'ombre graphique est supprimée (bordure + surface suffisent) ; test de régression `drawer.graphicsEffect() is None`.
- **Filtre genre vide sur Films/Séries** — cause racine : les genres (`GET /api/{kind}/genres`) n'étaient fetchés qu'au `__init__` du widget catalogue, mais le daemon ne démarre qu'après la construction de la `MainWindow` (`app.py`) -> le 1er fetch échouait, le signal `failed` était avalé et rien ne retentait : la combo restait sur « Tous les genres ». Nouveau `ensure_genres()` idempotent, appelé à chaque ouverture d'onglet (`ensure_loaded`) et quand le daemon devient joignable (`MainWindow._on_daemon_ready`, aussi après un redémarrage depuis les paramètres). Test de régression : client down au démarrage puis up -> la combo se peuple au retry.
- **Fiche détail : contraste du texte sur backdrop clair** — le scrim du hero ne couvrait que le bas (alpha 0 -> 120 -> 248) : sur un backdrop lumineux, le synopsis/casting passait sous 4.5:1 (mesuré 1,29:1 sur fond blanc). Le scrim couvre désormais toute la hauteur avec des paliers renforcés (110/200/240/253) ; test WCAG qui mesure le contraste réel du bloc texte sur backdrop blanc.
- **Fiche détail : bouton retour en icône seule** « ← » à l'extrême gauche du haut du hero, avant le fil d'Ariane (tooltip « Retour aux résultats »), au lieu d'un bouton texte dans la rangée du haut.
- **Fiche détail : alignements du hero + casting en badges + note en double** — la rangée du haut (bouton retour + fil d'Ariane) est pleine largeur et collée à gauche du hero (elle était au-dessus du seul bloc texte, décalée vers le centre) ; le poster est remonté au niveau du titre (colonne dédiée avec stretch sous le poster, au lieu d'un centrage vertical dans le hero) — cause racine d'un décalage de layout : le placeholder du poster était généré à la taille courante du widget (640×480 au 1er paint), ce qui polluait le `sizeHint` du QLabel ; il est désormais généré à la taille fixe 120×180. Le casting « Avec : a, b, c » peu lisible devient des **badges comme les tags** (préfixe « Avec : » + un chip par acteur, lien `person:<id>` cliquable, tooltip personnage). La note ★ apparaissait deux fois (ligne meta + chip) : elle n'est plus que dans la meta. Tests : `test_hero_top_row_left_aligned_and_poster_at_title_level`, QSS `QLabel#chip a`, casting en badges (`test_ui_media_detail`, `test_ui_tabs`).
- **Fiche détail : images (poster/backdrop) qui ne chargeaient plus à la 2e visite** — cause racine : `show_media()` appelait `loader.request()` AVANT le reset placeholder du hero, et un hit **cache disque** émet la vignette en synchrone : le vrai poster/backdrop était posé puis immédiatement écrasé par le reset (la 1re visite passait car le réseau émet en async, après le reset). Le reset est désormais fait avant les requêtes (idem page personne). Autre cause : les fiches sans `tmdb_id` (animés AniList) partageaient toutes la clé `poster:0`/`banner:0` → la 1re vignette téléchargée était ressortie pour tous les autres ; la clé inclut désormais le titre. Le placeholder de backdrop émis sans URL n'a plus d'initiales (N1).
- **Fiche détail : placement des boutons** — le bouton « Retour aux résultats » remonte en haut du hero à côté du fil d'Ariane, et les boutons d'action (favori/suivi/BA/vu/bibliothèque) sont groupés à droite de la rangée du bas (stretch en tête) au lieu d'être répartis sur toute la largeur.
- **Toast de reprise au lancement affiché comme une barre vide** : le fondu (`QGraphicsOpacityEffect`) était créé même fenêtre cachée (splash) → la carte se rendait sans ses enfants. Désormais, pas d'effet/anim tant que la pile n'est pas visible. Second bug révélé au passage : la hauteur de la pile de toasts avait un push de retard (`adjustSize` synchrone sur un sizeHint périmé) → les toasts étaient écrasés à hauteur ~0 ; la hauteur est désormais ajustée au cycle d'events suivant. Captures `17-toasts.png` à jour.
- **Catalogue/Anime : vraies grilles de cards** — les listes de cards (onglets Films/Séries/Anime, mode grille des sections recherche et bibliothèque, filmographie d'une personne) wrappent désormais en lignes avec scroll vertical (`LeftToRight` + wrap), au lieu d'un slider horizontal (`TopToBottom` + wrap rendait une ligne qui déborde en largeur).
- **Catalogue/Anime : barre de filtres sur 2 lignes** — liste + tri + compteur en première ligne, filtres rapides (genre, année, note, vu, bibliothèque / format, statut…) en seconde ; l'interface gagne une ligne verticale.
- **Recherche de torrents des épisodes de séries** : les items TMDB (`/api/search`, listes, discover) n'ont que le titre localisé, donc la recherche d'épisode ne partait qu'avec ce titre — souvent non indexé par les trackers (mesure live : « L'Attaque des Titans S02E03 » -> 0 résultat). La fiche série fournit désormais aussi le **titre original** (`original_title`) et le **titre anglais** (`GET /api/shows/{id}?lang=en`), envoyés comme requêtes alternatives (`alt_titles`) : « Attack on Titan S02E03 » -> résultats. Animés (AniList) et films étaient déjà OK.
- `ElementumClient.show(tmdb_id, lang=None)` : param `lang` optionnel pour surcharger la langue TMDB de la fiche.
- **Épisode suivant automatique** (fallback multi-queries de `main_window._play_next_episode`) : mêmes titres alternatifs envoyés (`alt_titles_for`, helper partagé avec la fiche détail).
- **Navigation des fiches (film/série/anime) fluide** : `cancel_worker()` n'attend plus sur le thread UI (l'ancien `wait(5000)` gelait l'app 5 à 10 s au « précédent » / changement de fiche pendant une recherche de streams, qui peut tourner 180 s) ; la nouvelle fiche réaffiche son header immédiatement (plus de contenu fantôme de la fiche précédente quand elle était en chargement) ; `back()` depuis la racine annule le worker en vol ; les vignettes tardives (`poster:`/`banner:`) et le détail d'une fiche remplacée sont ignorés (gardes de clé/identité) ; le hero met en cache le backdrop scalé par taille (plus de rescale 1920×1080 à chaque repaint pendant le fondu/la barre de progression). Teardown : `closeEvent` draine les graveyards (wait borné) pour garder la garantie « jamais de QThread détruit en vol ».

### Correctifs (suite 2026-12-13, grilles pleine largeur)
- **Grille : colonne perdue à droite quand la scrollbar verticale est cachée** — cause racine mesurée offscreen (balayage fin de la largeur) : `QListView` IconMode wrappe selon `viewport - largeur scrollbar` même quand la scrollbar est **cachée** (policy AsNeeded), soit `cols = (eff - 1) // gridSize.width()` ; le calcul de la taille de card utilisait `viewport` seul -> à certaines largeurs (ex. 2560 px : 9 colonnes au lieu de 10, ~235 px de vide à droite). `CarouselList._effective_width()` réserve désormais la largeur de la scrollbar quand elle est cachée (et rien quand elle est visible, le viewport l'excluant déjà -> pas d'oscillation). Résultat mesuré : remplissage à < 1 cellule près à toutes les largeurs (1920 -> 7 col., 2560 -> 10 col., marge droite ~15-30 px), test de régression `test_dynamic_cards_no_lost_column_when_scrollbar_hidden`. Captures régénérées.

### Correctifs (2026-12-14, refonte CardGrid — grilles vraiment pleine largeur)
- **Grilles de cards refondues from scratch** (`pitare/ui/card_grid.py`, remplace `carousel.py`/CarouselList) : un `QScrollArea` + `QGridLayout` où chaque carte est placée explicitement en (row, col) — plus aucune dépendance au wrap interne de `QListView` (règle implicite `n*cell < viewport - scrollbar` qui faisait perdre une colonne / laissait des marges fantômes selon les largeurs). En mode grille : `cols = max de colonnes tenant dans le viewport`, `card = (avail - (cols-1)*16) // cols` clampée [200, 300] ; **mesuré dans le vrai MainWindow** : 1292 px -> 4 col., 1920 -> 6 col., 2560 -> 8 col., marge gauche 0, marge droite 3-5 px. Reflow au resize + showEvent (+ timer de rattrapage). Mode carrousel (Recherche/Bibliothèque en ligne horizontale) conservé, cards fixes 200 px. `CarouselList` supprimé ; façade compatible (`addItem/item/count/currentItem/clicked/itemActivated/itemClicked/customContextMenuRequested/visualItemRect/flow/isWrapping/dragDropMode/card_size/card_size_changed/set_card_icon_fn`). Tests : `tests/test_ui_card_grid.py` (7 tests dont remplissage exact à 6 largeurs + refit après retour de fiche). Captures régénérées (marge droite ~12 px à 1360).

### Ajouté (2026-12-14, tri « sorties récentes » par épisode — patch daemon 0005)
- **Liste anime « TMDB · Sorties récentes » vraiment triée par sorties d'épisodes** : le preset envoie désormais `sort_by=last_air_date.desc`. **Mesuré live : TMDB `/discover/tv` ignore `sort_by=last_air_date.*`** (même ordre que `popularity.desc`), donc le **patch daemon `0005-api-discover-last-air-date-sort.patch`** fait le tri lui-même : whitelist de `last_air_date.*` (shows uniquement), puis fetch d'un pool de 100 résultats (ordre popularity) dont le `last_air_date` est lu via les détails `/tv/{id}` (les réponses liste `/discover/tv` ne le portent pas — mesuré), pool re-trié côté daemon (`tmdb/discover_lastair.go`, détails `/tv/{id}` cachés, 8 en parallèle) par **`last_episode_to_air.air_date`** (champ alimenté par les épisodes, fiable — `last_air_date` peut être en retard chez TMDB, mesuré sur Dreamland 204084 : air_date=2026-12-12 mais rang 64/114 en tri `last_air_date` car le détail laggait), fallback `last_air_date` ; pagination servie sur ce pool trié. `/api/discover/params` expose désormais les valeurs `sort_by` whitelistées par média (`sort_by.shows` contient `last_air_date.desc`) pour détection client. Combo tri TMDB : nouvelle option **« Dernier épisode »** (`anime.sort.last_air`, fr/en), masquée et remplacée par `popularity.desc` si le daemon est antérieur au patch 0005 (fallback explicite `_fallback_tmdb_sort`). Tests Go (patch) : pool re-trié desc/asc ; tests Python : `test_tmdb_recent_falls_back_to_popularity_without_patch_0005` + assertion `sort_by` dans les tests TMDB existants.

### Ajouté (2026-12-14, pool « anime » TMDB élargi + origines configurables — patch daemon 0006)
- **Listes TMDB anime : plus de filtre `vote_count.gte`** (retiré des presets « Sorties récentes » et « Top » ; le filtre UI « note min » `vote_average.gte` reste disponible).
- **Pool « anime » = `with_keywords=210024` (japonais) OR (genre 16 Animation + `with_origin_country=<origines>`)** — mesuré : Dreamland (tmdb 204084, anime FR 2026) a un épisode dans les 30 derniers jours mais n'a pas le keyword 210024 et a < 5 votes, donc invisible avant. TMDB discover ne sait pas exprimer ce OR : le **patch daemon `0006-api-discover-anime-pool.patch`** fetch deux pools (keyword / genre16+origines, ordre popularity), les fusionne dédupliqués par id, re-trie localement (`SortShowPool`, même code que le tri `last_air_date` du patch 0005) et sert la pagination sur le pool fusionné (`total_results` = taille réelle du pool, pager exact). Param `anime_pool=FR,JP` validé (codes 2 lettres, shows only, exposé dans `/api/discover/params`) ; un daemon plus ancien l'ignore silencieusement (retombe sur le keyword seul).
- **Réglage `anime_tmdb_origins`** (défaut `["FR"]`) dans `settings.json` + section **Anime** des paramètres (cases Japon/France/Chine/Corée/Taïwan) ; l'onglet anime recharge la liste si la valeur change. i18n fr/en.
- Tests Python : presets sans `vote_count.gte`, `anime_pool` dans les params, `set_origins` + reload ; tests Go (patch 0006) : validation `anime_pool`, fusion/dédup/tri du pool.

### Corrigé (2026-12-14, pager anime — la page suivante s'affiche en un seul clic)
- **Bug du bouton « Suivant »** (`anime_tab.py`) : quand la page courante était la dernière chargée et que le serveur avait une suite, le 1er clic fetchait la page suivante mais **restait sur la page courante** (`_on_loaded` appendait sans avancer `self.page`) — il fallait un 2e clic pour la voir, et le label « 1 / 2 » était affiché alors que le contenu était encore la page 1. Désormais la page fetchée est affichée directement (`self.page += 1` dans la branche append). Test de régression `test_tmdb_next_page_displays_fetched_page_directly` + assertion dans le test AniList existant. (Diagnostic posé par analyse agent : Dreamland tmdb 204084 est page 2, 20ᵉ card, total 114 — invisible en page 1 à cause de ce bug de pager.)

### Corrigé (2026-12-14, cards grisées au changement de page)

- **Cause racine** : `CardGrid` enveloppe chaque item dans un proxy dont `setIcon` rafraîchit la `QLabel` Card visible — mais tous les sites (Anime, Catalogue, Recherche, Bibliothèque, filmographie) tiennent l'**item brut** et recomposent via `item.setIcon(...)` (rendu initial, arrivée des vignettes, rethème). Le `setIcon` sur l'item brut ne passait pas par le proxy : la carte restait sur fond gris au repos, et n'affichait le poster qu'au hover (seul chemin par le proxy) ou à un resize. Reproduit en offscreen (pixmap null après `setIcon` sur item brut, OK via proxy).
- **Fix** : nouveau `CardItem(QListWidgetItem)` (`card_grid.py`) dont `setIcon` rafraîchit aussi la carte liée (`addItem` pose le lien, `clear()` le détache) ; les 6 sites de `CardGrid` (anime_tab, catalogue, library_view, search_tab ×2, media_detail_page person_grid) créent désormais des `CardItem`. Test de régression `test_card_item_seticon_sur_item_brut_rafraichit_la_card` ; 132+89 tests UI OK. Captures régénérées.

### Corrigé (2026-12-14, Dreamland — pool anime multi-origines + params de pagination)

- **Cause racine (mesurée, logs GIN + requêtes rejouées)** : avec `anime_tmdb_origins=["JP","FR"]` (settings), l'app envoie `anime_pool=JP,FR` — mais le patch daemon 0006 faisait UN seul appel upstream `with_origin_country=JP,FR`, et TMDB lit la virgule comme un AND (mesuré : `JP,FR` -> 1 résultat, `FR` -> 15, `JP` -> 110). Le côté « origines » du pool était donc vide ; Dreamland (tmdb 204084, anime FR sans keyword 210024) disparaissait de TOUTES les pages (`anime_pool=JP,FR` -> total=100, 204084 absent ; `anime_pool=FR` -> total=114, 204084 page 2 index 19). Le pager n'était pas en cause (pages 1-3 fetchées, HTTP 200, logs `elementum.log`).
- **Patch daemon 0007** (`patches/elementum/0007-api-discover-anime-pool-per-origin.patch`) : `DiscoverShowsAnimePool` fetch désormais **un pool upstream par origine** (un seul code `with_origin_country` par appel) + le pool keyword, fusion dédupliquée, tri local inchangé ; une erreur d'un côté du pool remonte (total < 0) au lieu de réduire silencieusement le pool au seul côté keyword. Test Go : `TestDiscoverShowsAnimePoolPerOrigin` (un appel par code JP et FR, aucun code composé, FR non évincé). `go build ./tmdb/` OK en local ; build daemon complet en CI uniquement.
- **Client** (`anime_tab.py`) : nouvelle méthode `_tmdb_effective_request()` (preset + filtres UI fusionnés) utilisée par `reload()` **et** `_next_page()` — avant, la page 2+ repartait de `_tmdb_request()` seul et perdait les filtres UI actifs (note/tri/pays/langue/année). Tests : `test_tmdb_next_page_keeps_same_params_as_page1`, `test_tmdb_next_page_displays_dreamland_card` (la 20e card de la page 2 porte bien tmdb_id 204084).

## 0.4.1 — 2026-12-12

### Catalogue Films/Séries — exploitation des API daemon TMDB/Trakt
- Métadonnées TMDB **localisées** (`lang` = langue de l'UI, fr/en) sur tous les appels : titres, synopsis, genres
- Listes **trending** TMDB + charts **Trakt** publics (trending/anticipated films, trending/most watched séries) dans les onglets Films/Séries
- Filtres **genre/année côté serveur** (`by_genre`) et **pagination serveur** (`page`/`limit`) au lieu du filtrage local d'une seule page
- **Fiche film complète** (`/api/movies/{id}`) : durée, tagline, casting, images, vidéos — avec bouton **Bande-annonce** (YouTube)
- **Cast cliquable** → page **acteur** (`/people/{id}` + filmographie) avec grille de ses films/séries cliquables
- **Badges « vu » et progression** sur les cartes (état daemon `watched`/`progress`) + marquage vu/non vu daemon (`/api/watched/{movie,show,season,episode}`) : bouton « vu » sur la fiche, menus contextuels saison/épisode
- **Bibliothèque daemon** (`/api/library`) : ajouter/retirer depuis la fiche + badge bookmark sur les cartes (`in_library`)

### Filtres — catalogue, recherche, anime
- **Catalogue** : source stable (la liste choisie ne bascule plus silencieusement), filtres **genre/année/note/vu/bibliothèque côté client**, **pagination exacte** (`total_pages`) + auto-chargement des pages suivantes, panneau **« Découverte avancée »** via TMDB `discover` (patch daemon `0003`) avec **fallback sur `by_genre`** en cas de 404 (daemon non patché), genres et années chargés depuis l'API
- **Recherche** : filtres média **type/note/année/genre** (client-side) + bouton **« Voir plus »** (page TMDB suivante) ; filtres torrents **source / seeders min / taille min (Go) / exclusions de mots**
- **Anime** : **pagination AniList réelle** (`hasNextPage`), **multi-genres** inclure/exclure, **plage d'années** en combo (année exacte, décennies, avant 1990), **tri synchronisé** avec la liste choisie
- **Chips des filtres actifs** sous chaque barre de filtres : un chip par filtre actif (clic = reset de ce filtre) + **« Tout effacer »**
- **Patch daemon `0003`** : `GET /api/{movies|shows}/discover` (TMDB discover paramétrable)
- **Correctifs** : filtre qualité du catalogue supprimé (cassant sur des médias TMDB), rechargement perdu lors d'un changement de filtre pendant un chargement (dernier état gagne), `hasNextPage` AniList mal lu, filtre taille recherche en GiB (1024^3) comme l'affichage, bouton « Réessayer » du catalogue à nouveau visible après un échec

## v0.4.0 — 2026-12-11

222 commits depuis v0.3.0 : refonte visuelle « step up », sous-titres automatiques
fonctionnels (y compris dans l'exe packagé), bibliothèque v2, file d'attente et
lecture automatique de l'épisode suivant.

### UI / expérience
- Palette de commandes **Ctrl+K** (top bar façon Win11) remplaçant la barre de recherche : recherche live debounce 300 ms, actions rapides, transitions de vue 180 ms
- **Hero backdrop 340 px + scrim** sur la fiche détail (pattern Netflix) avec boutons d'action ; badge « dans ma bibliothèque » (favori/suivi/en cours à X %)
- **Sidebar en rail repliable** (64 px, tooltips, état persisté) + badges compteurs (téléchargements actifs, lectures en cours)
- Écran d'accueil recherche (suggestions, tendances, reprendre) + hero « Reprendre » pleine largeur quand une lecture est en cours
- Skeletons shimmer pendant le chargement, **toasts in-app** (pause au survol, toast avec action persistant, toast cliquable), hover poster → backdrop sur les cartes, titres de cartes sur 2 lignes
- Collapse animé des sections, transitions QSS 150 ms sur tous les contrôles, **chrome Windows 11 natif via DWM** (coins arrondis, Mica optionnel désactivé par défaut, setting `win11_mica`)
- Fiche détail non bloquante (header immédiat), lignes riches 64 px pour saisons/épisodes, chips (note, année, genres, saisons, durée, statut) + casting, **colonne Épisode** et résultats partiels visibles pendant la recherche, chips de filtres rapides sur les streams (4K/1080p/720p, seeders ≥ 10)

### Lecture / streams
- Recherche épisodes **multi-queries en parallèle** (SxxEyy + numéro absolu + titres alt AniList), merge et dédup des streams entre providers (info-hash, sinon titre normalisé + taille, `also_on`), tri pertinence : SxxEyy d'abord, packs de saison en dernier ; partiels NDJSON affichés en direct
- Tri **numérique** des colonnes Seeds/Taille (plus de « 97 » > « 864 »)
- **File d'attente** dédiée (lire/retirer/vider) + **lecture automatique de l'épisode suivant** en fin de lecture (≥ 98 %, setting `auto_next_episode`)
- Mini-lecteur enrichi : vitesse 0.5x–2x, plein écran (mpv + VLC) ; overlay de lancement avec stats live (buffer %, vitesse DL, peers, seeds)
- Reprise à la **position réelle** mpv (« Reprendre à MM:SS ») ; plus de fermeture immédiate quand l'épisode était vu à 100 % (reprise seulement entre 2 % et 98 %)
- Repli automatique sur le stream suivant **supprimé**

### Sous-titres
- Recherche par nom d'épisode (**SxxEyy construit depuis la fiche**, fallback sur le titre brut du torrent), sélection par langue prioritaire, `only_one=False`
- Téléchargement du .srt **en parallèle** du démarrage de la lecture, ajout à chaud (`sub-add` mpv) s'il arrive après le start + toast « Sous-titre {lang} activé »
- Choix de la langue au lancement d'un stream (dialogue + « mémoriser » persisté), transmise au lecteur (`--slang` mpv / `--sub-language` VLC)
- Compatibilité **subliminal 2.8** (babelfish, set de langues, `subtitle.content`) et embarquement complet dans l'exe PyInstaller (`collect_submodules`/`collect_data_files` pour subliminal/babelfish/guessit/rebulk + data files babelfish)
- Log fichier DEBUG (`%APPDATA%/pitare/pitare.log`, préfixes `sub:` / `play worker:`) pour diagnostiquer

### Bibliothèque
- **Bibliothèque v2** : sections carrousel repliables (En cours / Favoris / Suivi / Vus / Torrents bruts / Historique groupé), filtre, tri, menus contextuels (épisode suivant, marquer vu, supprimer)
- Favoris/suivi sur la fiche média, épisodes vus (badge + marquer vu/non vu, auto à 98 %), recherche globale incluant la bibliothèque locale

### Correctifs divers
- i18n FR/EN : réparation du double mojibake UTF-8/cp1252, textes en dur remplacés par des clés i18n
- `blocked_providers.json` appliqué au démarrage et embarqué dans l'exe et le .deb
- Sidebar sans overflow horizontal, taille minimale de fenêtre réduite, table des streams sur toute la hauteur de la fiche

### CI / packaging
- Workflow `build-packages.yml` sur tag `v*` : garde-fou tag == version `pyproject.toml`, exe Windows + **.deb amd64 et arm64** (QEMU) + SHA256SUMS, publiés en release GitHub
- **356 tests** passent (`QT_QPA_PLATFORM=offscreen py -3.12 -m pytest -q`)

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
