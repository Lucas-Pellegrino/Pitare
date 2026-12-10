# Handoff â reprise du projet Pitare en CLI local (machine Windows)

> Prompt a copier dans Vibe CLI sur la machine cible. Voir aussi `AGENTS.md`
> (regles de travail) et `README.md` a la racine.

Tu travailles maintenant en local sur la machine Windows de l'utilisateur.
Projet : **Pitare**, client desktop natif (PySide6) de recherche/lecture de
torrents base sur le daemon Elementum (GPL v3). Repo : `Lucas-Pellegrino/Pitare`.

## 1. Setup machine (a faire une fois)

```powershell
winget install Git.Git                      # git
# OpenSSH client : Parametres > Applications > Fonctionnalites facultatives > OpenSSH Client
# (ou: Add-WindowsCapability -Online -Name OpenSSH.Client~~~~0.0.1.0)
ssh-keygen -t ed25519 -C "pitare-local"
# copier ~/.ssh/id_ed25519.pub et l'ajouter sur GitHub : Settings > SSH and GPG keys
ssh -T git@github.com                        # doit repondre "Hi <user>!"
git clone git@github.com:Lucas-Pellegrino/Pitare.git
cd Pitare && git checkout main
```

## 2. Lire d'abord

- `AGENTS.md` (regles imposées : plan avant code, jamais "termine" sans
  verification, captures d'ecran relues, ne pas deviner le besoin reel)
- `README.md`, `docs/DESIGN.md`
- `pyproject.toml` (deps : PySide6, requests, subliminal)

## 3. Environnement de dev

```powershell
winget install Python.Python.3.12
pip install -e ".[test]"
QT_QPA_PLATFORM=offscreen python -m pytest -q   # 305 tests, 100 % offline
python main.py                               # lance l'app en mode dev
```

Pour tester la version packagee : telecharger `pitare-windows-x64.zip` dans la
release v0.2.0 (https://github.com/Lucas-Pellegrino/Pitare/releases/tag/v0.2.0),
dezipper, lancer `pitare.exe`.

**Daemon de test en mode dev** : l'app packagee embarque un `elementum.exe`
buildé depuis master (seule version avec l'API `/api`). En dev, recuperer ce
binaire via l'artefact CI du dernier run :
`gh run list --workflow build-packages` puis `gh run download <id> -n elementum-windows-x64`,
copier `elementum.exe` dans `%APPDATA%\pitare\bin\`. Plus de mise à jour automatique du daemon : les binaires officiels publiés (v0.1.x) n'ont pas l'API `/api`.

## 4. Etat actuel (v0.3.0)

Fonctionnel : lancement exe, daemon auto (master embarque, settings.json
auto-genere/repare avec 264 defaults, port 65220, `-localHost=127.0.0.1`),
recherche TMDB (`/api/search`), streams (`/api/movies/{id}/streams`), activation
providers Burst (`PUT /api/providers/{id}`), pastille daemon avec re-ping 5 s,
acces Parametres (bouton en pied de sidebar) puis "Gerer les providers".

**Bug ouvert** : lancer un torrent -> session `/api/playback` en erreur, message
generique "the torrent could not be played". Cause probable restante a
confirmer dans `%APPDATA%\pitare\daemon\elementum.log` (buffering, peers,
chemin de telechargement...). Tu peux maintenant lire ce log directement.

## 5. Regles strictes

- Communication app <-> daemon : `127.0.0.1` uniquement, jamais d'exposition reseau.
- Providers preconfigures = contenu libre de droits uniquement ; providers tiers
  (Burst) uniquement via le bouton avec avertissement de responsabilite, liste
  jamais heignee dans le repo.
- Licence GPL v3. Pas de web app / Electron / navigateur.
- Releases GitHub : **zip Windows uniquement** pour l'instant (les .deb sont
  buildes en CI mais exclus des releases â voir `.github/workflows/build-packages.yml`).
- Ne jamais committer de secrets. La cle SSH reste sur la machine locale.

## 6. Workflow git

Push direct sur `main` (branche de l'utilisateur). Un tag `v*` declenche la CI
complete (daemon-windows build depuis master epingle, exe-windows, release).

## 7. Premier objectif suggere

Reproduire le bug de lecture : lancer l'app, chercher un titre, ouvrir les
streams, lancer un torrent, puis lire `%APPDATA%\pitare\daemon\elementum.log`
autour du `POST /api/playback` et corriger la cause racine dans
`pitare/daemon/client.py` / `pitare/ui/main_window.py`.
