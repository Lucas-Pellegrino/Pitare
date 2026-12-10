# Pitare

Version 0.3.0 — recherche unifiée (TMDB + AniList + providers) à sections, onglets Films/Séries/Anime, design « Nocturne », lecteur mpv + fallback VLC.

Client desktop **natif** de recherche et lecture de torrents, base sur le daemon
[Elementum](https://github.com/elgatito/elementum) (GPL v3). Aucune web app, aucun
navigateur, aucun Electron : l'interface Qt consomme l'API JSON **locale** du daemon
(`127.0.0.1` uniquement) et lance `mpv` en processus externe pour une lecture
progressive en decodage materiel.

## Avertissement legal

Pitare est **preconfigure uniquement avec des sources de contenu libre de droits**
(Internet Archive, films du domaine public, distributions Linux, podcasts Creative
Commons — voir `pitare/providers/legal_providers.json`). L'ajout de providers tiers
est possible depuis l'ecran « Providers » et se fait **sous la seule responsabilite de
l'utilisateur**. Le logiciel lui-meme reste neutre et ne facilite l'acces a aucune
source de contenu pirate.

## Architecture

```
┌──────────────────────┐   HTTP/JSON (127.0.0.1)   ┌──────────────────────┐
│  Pitare (Qt/PySide6) │ ─────────────────────────> │  daemon Elementum    │
│  recherche/resultats │ <───────────────────────── │  (search, stream,    │
└──────────┬───────────┘   resultats + URL LT2http  │  status)             │
           │ au clic : subprocess mpv URL --sub-file └──────────────────────┘
           v
        mpv (decodage HW : DRM/VAAPI/D3D11)
```

- **Communication** : HTTP/JSON sur `127.0.0.1` uniquement, jamais d'exposition reseau.
- **Lecture** : `mpv` par défaut, **VLC en fallback automatique** s'il est installé (choix forcé possible dans Paramètres → Lecteur : auto / mpv / vlc).
- **Sous-titres** : `subliminal` telecharge automatiquement le meilleur sous-titre
  (langue preferee configurable, repli VO) ; si aucun sous-titre n'est trouve, la
  lecture continue sans sous-titre.

## Installation

Prérequis : Python ≥ 3.10, et le binaire du daemon `elementum` disponible dans
le `PATH` (ou indique dans les parametres). Sous Windows, si `mpv` n'est ni embarque
dans le paquet ni dans le `PATH`, l'app telecharge automatiquement le mpv portable
officiel dans `%APPDATA%\pitare\bin\mpv` (VLC reste le fallback).

```bash
pip install -e .
pitare
```

Le daemon est lance automatiquement au demarrage de l'app s'il n'est pas joignable
(desactivable dans les parametres).

### Mise a jour automatique du daemon (au lancement)

Au demarrage, Pitare interroge les releases officielles
[`elgatito/elementum-binaries`](https://github.com/elgatito/elementum-binaries) et :

1. **installe** le binaire Elementum s'il est absent (asset choisi selon la plateforme :
   `linux arm64` pour RPi5, `linux amd64`, `windows amd64`) ;
2. **met a jour** si la release distante est plus recente que la version installee
   (comparee via un fichier `elementum.version` pose a cote du binaire) ;
3. **lance** ensuite le daemon automatiquement.

Le binaire est installe dans `~/.config/pitare/bin` (repertoire configurable dans
les parametres). En cas d'echec reseau, l'app repli sur un daemon deja present dans
le `PATH`. Tout est desactivable via « Verifier/installer les mises a jour d'Elementum
au lancement » dans les parametres.

## Configuration

Fichier JSON selon la plateforme (`~/.config/pitare/settings.json` sous Linux,
`%APPDATA%\pitare` sous Windows) : port du daemon (7070 par defaut), prefixe d'API,
chemin du cache torrents, chemin du lecteur externe, langue des sous-titres, compte
OpenSubtitles (optionnel), theme sombre/clair, demarrage automatique du daemon.

## Fonctionnalites

- **Recherche unifiée** (onglet Recherche) : TMDB films/séries + AniList anime + providers de torrents lancés **en parallèle** ; les sections (« Ma bibliothèque », « Films & séries », « Anime », « Torrents ») s'affichent au fur et à mesure des résultats, les torrents arrivant provider par provider. Carte média/anime -> page detail plein ecran (film -> streams ; série -> saisons -> episodes -> streams), torrent ou entrée locale -> lecture directe. La barre de recherche globale (haut de fenêtre) lance la même recherche et inclut historique et favoris locaux.
- **Films** et **Séries** : listes TMDB officielles en grille de cartes, filtres (qualité, genre, année, note min.) et tri, chargement à l'ouverture de l'onglet.
- **Anime** : catalogue AniList avec filtres avancés (format, statut, genre, source, pays, tag, durée, épisodes, note min., tri) ; résolution TMDB (cache disque) pour les streams.
- **Page detail plein ecran** : bannière backdrop, poster, métadonnées, synopsis, fil d'Ariane ; retour direct aux résultats. Streams affichés au fur et à mesure (NDJSON), triés par pertinence ; lecture / file d'attente par double-clic ou menu contextuel.
- **Mini-lecteur** persistant (IPC mpv) : pause, seek, volume, **vitesse de lecture (0,5x–2x)**, **plein écran**, file d'attente, épisode suivant.
- **Téléchargements** : suivi des torrents en cours (progression, vitesse, seeds, ETA).
- **Bibliothèque** (onglet dédié) : œuvres suivies au niveau TMDB/AniList — **En cours** (reprise à la position exacte, barre de progression), **Favoris**, **Suivi**, **Historique** ; bouton **« Lire l'épisode suivant »** (épisode non vu calculé depuis les saisons TMDB), épisodes marqués **vus automatiquement à 98 %** de lecture, boutons favori/suivi sur la fiche média.
- **Raccourcis clavier** : Ctrl+F (focus recherche), Ctrl+L / Ctrl+D / Ctrl+H (Recherche / Anime / Téléchargements), Espace (play/pause), Échap (annuler le chargement / arrêter).
- **Notifications toast** non modales (lecture lancée, file d'attente, erreurs, mises à jour).
- **Overlay de chargement** avec stats live pendant le buffering (buffer %, vitesse de téléchargement, peers, seeds).
- Recherche de type `S01E02` comprise ; selecteur d'épisode pour packs/séries ; sous-titres auto (subliminal) + choix de la langue au lancement.
- Mode TV (gros caractères), theme sombre/clair, couleur d'accent et densité configurables, i18n FR/EN.
- Providers 100% legaux préinstallés, activation/désactivation, test de connexion, export JSON, ajout tiers avec avertissement.

## Packaging (un seul fichier installable)

Les paquets embarquent **Pitare + le binaire Elementum** de la bonne architecture :
aucune installation manuelle du daemon, et aucun telechargement au premier
lancement si la machine est hors ligne (le binaire embarque sert alors de repli ;
en ligne, la mise a jour auto vers la derniere release reste active).

- **Debian/Ubuntu (amd64, arm64/RPi5)** : `scripts/build_deb.sh` produit
  `pitare_0.3.0_<arch>.deb` (~60 Mo : embarque l'exe PyInstaller `pitare` et le
  binaire `elementum` officiel, version lue depuis `pyproject.toml`). Installation : `sudo dpkg -i pitare_0.3.0_arm64.deb`
  (`mpv`, `libgl1`, `libegl1`, `libxkbcommon0` sont tires automatiquement via les
  dependances `apt` declarees). Lancement : `pitare` ou l'entree de bureau.
  Les .deb amd64 et arm64 sont aussi construits automatiquement par la CI
  (`.github/workflows/build-packages.yml`) a chaque push sur `main`.
- **Windows x64** : `scripts/build_windows.bat` produit `pitare-windows-x64.zip`
  contenant un `pitare.exe` autonome (Pitare + Elementum + mpv embarques si
  `build\mpv.exe` est fourni, sinon mpv doit etre installe sur la cible).
- **AppImage** (Linux x86_64 / RPi5) : `scripts/build_appimage.sh` produit le
  binaire autonome dans `dist/` (mpv attendu sur le systeme).

Pour embarquer manuellement le daemon dans un autre paquet : récupérer
l'artefact CI `elementum-<plateforme>` du workflow `build-packages` (binaire
buildé depuis `vendor/elementum` + nos patches, seule source avec l'API `/api`).

## Tests

```bash
pip install -e ".[test]"
python -m pytest -q --deselect tests/test_player_ipc.py   # test_player_ipc exige un vrai mpv
```

## Licence

Pitare est distribue sous **GPL v3 ou ulterieure** (voir [LICENSE](LICENSE)) pour rester
coherent avec Elementum : tout code derive du daemon Elementum reste GPL v3 avec
sources publiees.

<!-- CI: build-packages genere les paquets et la release sur les tags v* -->

## Captures d\x27\xc3\xa9cran

Voir [`docs/screenshots/`](docs/screenshots/) — **régénérées automatiquement** par la CI (`.github/workflows/screenshots.yml`) à chaque modification de `pitare/ui/` :

| Capture | Vue |
|---|---|
| `01-main-window.png` | Fenêtre principale (onglet Recherche, état vide) |
| `02-search-results.png` | Recherche unifiée : sections Films & séries + Anime (+ Torrents en dessous) |
| `03-search-detail.png` | Fiche plein écran : streams du film |
| `04-settings.png` | Onglet Paramètres (sections + providers légales/Burst/tiers, bouton Appliquer) |
| `06-theme-light.png` | Thème clair |
| `07-films.png` | Onglet Films (listes TMDB, filtres qualité/genre/année/note/tri) |
| `07e-series.png` | Onglet Séries |
| `07b-catalogue-seasons.png` | Fiche série : saisons |
| `07d-detail-episodes.png` | Fiche série : épisodes |
| `07c-anime.png` | Onglet Anime |
| `08-episode-picker.png` | Sélecteur d'épisode (packs/séries) |
| `09-search-panel.png` | Onglet Recherche (panneau de recherche) |
| `10-mini-player.png` | Mini-lecteur (seek, pause, volume, vitesse, plein écran, file) |
| `11-downloads.png` | Téléchargements |
| `12-library.png` | Bibliothèque (En cours / Favoris / Suivi / Historique) |
| `13-tv-accent.png` | Mode TV + accent personnalisé |
| `14-catalogue-panel.png` | Catalogue : panneau de navigation (saisons) |
| `15-search-raw.png` | Recherche unifiée : section Torrents (table triable/paginée) |
| `16-busy-overlay.png` | Overlay de chargement (spinner + stats live) |
| `17-toasts.png` | Notifications toast |
| `18-anime-advanced.png` | Onglet Anime, filtres avancés ouverts |
| `19-card-hover.png` | Survol d'une carte |
