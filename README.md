# Pitare

Version 0.2.1 — UI v3 (sidebar, listes pro, catalogue filtres/tri/pagination/fiche), lecteur mpv + fallback VLC, Burst auto.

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

- Sidebar de navigation : **Recherche unifiée** (TMDB films/séries + AniList anime + providers de torrents lancés en parallèle ; les sections s'affichent au fur et à mesure des résultats : carte média/anime -> page detail plein ecran film -> streams / serie -> saisons -> episodes -> streams, torrent ou entrée de la bibliothèque -> lecture directe, contenu libre de droits uniquement), **Films** et **Séries** (listes TMDB officielles en grille de cartes, même page detail plein ecran), **Anime**, Telechargements, Historique
- Page detail plein ecran : banniere backdrop, poster, metadonnees, synopsis, fil d'Ariane, Lecture / File d'attente / Favori / copier le magnet
- Mini-lecteur persistant pilote par IPC mpv : pause, seek, volume, episode suivant
- File d'attente, historique avec reprise (--start=%), favoris, marquer vu
- Recherche avancee : filtre SxxEyy, type, qualite, tri
- Selecteur d'episode pour packs/series, sous-titres auto (subliminal) + manuel
- Mode TV (gros caracteres), theme sombre/clair, couleur d'accent et densite configurables, i18n FR/EN
- Providers 100% legaux preinstalles, test de connexion, export JSON, ajout tiers avec avertissement

## Packaging (un seul fichier installable)

Les paquets embarquent **Pitare + le binaire Elementum** de la bonne architecture :
aucune installation manuelle du daemon, et aucun telechargement au premier
lancement si la machine est hors ligne (le binaire embarque sert alors de repli ;
en ligne, la mise a jour auto vers la derniere release reste active).

- **Debian/Ubuntu (amd64, arm64/RPi5)** : `scripts/build_deb.sh` produit
  `pitare_0.2.1_<arch>.deb` (~60 Mo : embarque l'exe PyInstaller `pitare` et le
  binaire `elementum` officiel). Installation : `sudo dpkg -i pitare_0.2.1_arm64.deb`
  (`mpv`, `libgl1`, `libegl1`, `libxkbcommon0` sont tires automatiquement via les
  dependances `apt` declarees). Lancement : `pitare` ou l'entree de bureau.
  Les .deb amd64 et arm64 sont aussi construits automatiquement par la CI
  (`.github/workflows/build-packages.yml`) a chaque push sur `main`.
- **Windows x64** : `scripts/build_windows.bat` produit `pitare-windows-x64.zip`
  contenant un `pitare.exe` autonome (Pitare + Elementum + mpv embarques si
  `build\mpv.exe` est fourni, sinon mpv doit etre installe sur la cible).
- **AppImage** (Linux x86_64 / RPi5) : `scripts/build_appimage.sh` produit le
  binaire autonome dans `dist/` (mpv attendu sur le systeme).

Pour embarquer manuellement le daemon dans un autre paquet :
`python scripts/fetch_elementum.py --platform-key linux_arm64 --dest build/bin`.

## Tests

```bash
pip install -e ".[test]"
pytest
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
| `01-main-window.png` | Fenetre principale (onglet Recherche, etat vide) |
| `02-search-results.png` | Resultats de recherche (onglet Recherche) |
| `03-search-detail.png` | Recherche : panneau droit (streams du film) |
| `04-providers.png` | Providers (sources legales + ajout tiers) |
| `05-settings.png` | Parametres |
| `06-theme-light.png` | Theme clair |
| `07-catalogue.png` | Catalogue (grille de cartes, listes TMDB) |
| `07b-catalogue-seasons.png` | Catalogue : fiche serie -> saisons (panneau droit) |
| `08-episode-picker.png` | Selecteur d'episode (packs/series) |
| `09-search-panel.png` | Onglet Recherche + panneau de detail |
| `10-mini-player.png` | Mini-lecteur (seek, pause, volume, suivant) |
| `11-downloads.png` | Vue Telechargements |
| `12-history.png` | Historique / reprise / favoris |
| `13-tv-accent.png` | Mode TV + accent personnalise |
| `14-catalogue-panel.png` | Catalogue : panneau de navigation (saisons) |
