# Pitare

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
- **Lecture** : `mpv <url-du-flux> --hwdec=auto [--sub-file=...]`.
- **Sous-titres** : `subliminal` telecharge automatiquement le meilleur sous-titre
  (langue preferee configurable, repli VO) ; si aucun sous-titre n'est trouve, la
  lecture continue sans sous-titre.

## Installation

Prérequis : Python ≥ 3.10, `mpv`, et le binaire du daemon `elementum` disponible dans
le `PATH` (ou indique dans les parametres).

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

## Packaging

- Linux x86_64 / Raspberry Pi 5 : `scripts/build_appimage.sh` (AppImage via PyInstaller)
- Debian/Ubuntu : `scripts/build_deb.sh`
- Windows x64 : `scripts/build_windows.bat`

## Tests

```bash
pip install -e ".[test]"
pytest
```

## Licence

Pitare est distribue sous **GPL v3 ou ulterieure** (voir [LICENSE](LICENSE)) pour rester
coherent avec Elementum : tout code derive du daemon Elementum reste GPL v3 avec
sources publiees.
