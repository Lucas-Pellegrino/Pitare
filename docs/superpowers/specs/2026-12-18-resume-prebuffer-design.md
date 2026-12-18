# Spec — prébuffer de reprise et préchargement mpv

- Date : 2026-12-18
- Statut : validée par l’utilisateur le 2026-12-18
- Approche retenue : **B — prébuffer daemon ciblé + démarrage mpv en pause**
- Contraintes : `vendor/elementum` pristine, aucun build/test des packages daemon en local (helper pur isolé accepté), aucun push sans accord explicite

## 1. Constat et preuve

La lecture de Behemoth FLUX à 28,3 % demande la pièce 331 alors que le prébuffer initial couvre les pièces 212–238. Les attentes mesurées sont de 32,55 s pour la pièce 331, puis 5,95 s, 9,45 s et 9,80 s pour les pièces suivantes.

Pendant l’attente de la pièce 335 (15:35:28 → 15:35:38), les captures `window` restent strictement identiques pendant 6,593 s. `time-pos` avance de 512,6 à 514,16 s au début de l’intervalle, puis se fige. La cause immédiate du freeze visible est donc la famine de pièces, pas un défaut de décodage mpv démontré.

Facteurs aggravants certains :

- la reprise est hors de la zone prébufferisée ;
- les seeds sont faibles et variables pendant les runs.

Leur contribution respective n’est pas isolée. Le correctif ne promet pas de rendre lisible un torrent durablement sous-alimenté.

## 2. Objectifs

1. Transmettre au daemon la même position de reprise que celle utilisée par mpv.
2. Prébufferiser une zone contenant la cible, avec une marge pour les fichiers à débit variable.
3. Ne pas faire avancer l’horloge mpv tant que le cache cible n’est pas prêt.
4. En cas de réseau insuffisant, afficher un timeout explicite au lieu d’un freeze silencieux.
5. Aucune progression n’est enregistrée et aucun marquage « vu » ou auto-next n’est déclenché pendant le préchargement.

## 3. Non-objectifs

- Ne pas modifier `vendor/elementum` dans le repo Pitare.
- Ne pas builder ou tester les packages du daemon localement. Seul le helper arithmétique isolé peut être testé avec `go test prebuffer.go prebuffer_test.go` en file-list, sans imports Elementum/cgo ; intégration et build en CI.
- Ne pas changer le réglage `buffer_size` (20 par défaut, 100 pour l’expérimentation actuelle).
- Ne pas changer le comportement de lecture à 0 %.
- Ne pas ajouter de préchargement spécifique à VLC.
- Ne pas push de branche ou de `main` sans accord séparé.

## 4. Approches examinées

| Approche | Décision | Raison |
|---|---|---|
| A. Prébuffer ciblé seul | Rejetée | Plus compacte, mais l’estimation temps → octets et le réseau peuvent encore produire un freeze initial |
| **B. Prébuffer ciblé + pause mpv** | **Retenue** | Traite la zone prébufferisée et le symptôme « temps qui avance / image figée » |
| C. Préchargement en pause app seul | Rejetée pour cette passe | Les Range requests donnent les pièces exactes, mais la stratégie initiale du daemon reste incorrecte |

## 5. Contrat API

Ajouter à `PlaybackRequest` un champ optionnel :

```yaml
start_percent:
  type: number
  format: double
  minimum: 0
  maximum: 100
  description: Position de reprise en pourcentage, utilisée pour le prébuffer initial.
```

- Absent ou `0` : comportement actuel, prébuffer depuis le début.
- Valeurs hors `[0, 100]` : erreur 400 avant tout travail torrent.
- `api/json/api.gen.go` est régénéré depuis `openapi.yaml` avec `go generate ./api/json/...` dans une copie temporaire, jamais en compilant le daemon.
- Un ancien daemon ignore ce champ JSON inconnu ; le préchargement app reste alors le fallback par Range requests.

## 6. Calcul du prébuffer daemon

Conserver `Torrent.Buffer` comme wrapper compatible et ajouter un chemin `BufferAt` recevant `*float64`. Le calcul est isolé dans le helper pur `prebufferRange(fileSize, pieceLength, startBufferSize, startPercent)`, sans imports Elementum/cgo.

Pour `start_percent > 0` :

```text
target   = clamp(floor(file.Size * start_percent / 100), 0, file.Size)
pre_roll = min(startBufferSize, max(4 * pieceLength, floor(file.Size / 100)))
off      = max(0, target - pre_roll)
length   = min(startBufferSize + pre_roll, file.Size - off)
```

Puis appeler le `getBufferSize(file.Offset, off, length)` existant. Le post-buffer de fin de fichier reste inchangé.

Pour `start_percent` absent ou égal à `0` : `off = 0`, `length = startBufferSize`, strictement comme aujourd’hui.

La marge couvre au moins quatre pièces et 1 % du fichier, plafonnée à la taille du buffer courant. Elle absorbe les écarts temps/octets des fichiers à débit variable. Compromis à valider : le prébuffer initial peut aller jusqu’à deux fois la taille actuelle, avec un temps d’attente initial potentiellement plus long.

## 7. Chaîne applicative

1. Résoudre `start_percent` **une seule fois** dans `_start_play_worker`, avant le POST, avec le `resume_percent` existant.
2. Passer cette valeur à `ElementumClient.play`, qui l’ajoute au JSON `start_percent` uniquement si elle est strictement positive.
3. Conserver la même valeur dans le callback pour le lancement mpv ; ne plus la recalculer dans `_on_play_done`.
4. Lancer mpv avec `--start=X%` et `--pause` uniquement si :
   - `start_percent > 0` ;
   - le player expose `supports_resume_preheat = True`.
5. `Player.play` reçoit un nouvel argument optionnel `start_paused=False` en fin de signature. `VlcPlayer` et les appels existants conservent leur comportement.
6. Réutiliser le même assistant de lancement pour une réouverture de session. Dans ce cas, le préchargement app par Range requests sert de fallback si la nouvelle cible n’était pas dans le prébuffer initial.

## 8. Machine à états du préchargement

Constantes proposées dans `main_window.py` :

```python
RESUME_PREHEAT_CACHE_SECONDS = 30.0
RESUME_PREHEAT_TIMEOUT_SECONDS = 120.0
```

États : `idle → preheating → playing`, ou `preheating → error`.

Pendant `preheating` :

- le busy overlay existant reste visible avec les messages fr/en `play.preheating` et le cache courant ;
- le poll daemon continue pour keepalive ;
- les réponses avec un `sid` périmé sont ignorées comme aujourd’hui ;
- aucune progression `library.record_play`, aucun marquage vu et aucun auto-next ;
- les erreurs IPC de cache sont loguées sans dépauser mpv.

Transition vers `playing` uniquement si :

```text
demuxer-cache-duration >= 30 s ET demuxer-cache-state.underrun == false
```

Alors : `player.pause(False)`, masquage du busy overlay, reprise du traitement de progression normal.

Transition vers `error` si le deadline de 120 s est atteint :

- arrêt du player et de la session daemon ;
- purge de l’état de préchargement ;
- message fr/en `play.preheat_timeout` uniquement pour ce deadline ;
- aucune progression enregistrée.

La mort du player suit le nettoyage d’erreur existant. L’annulation utilisateur suit le chemin d’annulation existant, sans message de timeout. Le toast `toast.play_started` et le statut « Lecture » ne sont émis qu’après la transition vers `playing`.

Si le player ne supporte pas les propriétés de cache (VLC), ne pas activer ce mécanisme : comportement actuel conservé.

## 9. Fichiers concernés

Application :

- `pitare/daemon/client.py`
- `pitare/ui/main_window.py`
- `pitare/player.py`
- `pitare/i18n.py`
- `tests/test_daemon_client.py`
- `tests/test_ui_main_playback.py`
- `tests/test_player_vlc.py` et tests player mpv existants

Daemon, uniquement dans `patches/elementum/0011-resume-prebuffer.patch` :

- `api/json/openapi.yaml`
- `api/json/api.gen.go` (généré)
- `api/json/playback.go`
- `api/json/playback_test.go`
- `bittorrent/player.go`
- `bittorrent/torrent.go`
- `bittorrent/prebuffer.go`
- `bittorrent/prebuffer_test.go`

Documentation et identité de build :

- `patches/elementum/README.md`
- `pitare/_buildinfo.py` via le script existant, pas d’édition manuelle du digest

## 10. Vérification

### Tests Python, rouge puis vert

- payload `start_percent` présent seulement pour une reprise positive ;
- valeur résolue une fois et identique POST / mpv ;
- `--pause` présent seulement pour le préchargement mpv ;
- pas de déblocage avant 30 s de cache ou si `underrun=true` ;
- déblocage au seuil valide ;
- timeout à 120 s avec nettoyage et message fr/en ;
- aucune progression pendant le préchargement ;
- `sid` périmé ignoré ;
- fallback VLC et lecture à 0 % inchangés ;
- parité fr/en.

### Tests Go

- En local, uniquement en file-list pure : calcul du range pour absent, 0, 24,8, 28,3 et 100 %, avec clamping début/fin, sans imports Elementum/cgo.
- En CI : validation 400 hors `[0,100]`, compatibilité du wrapper `Torrent.Buffer` existant, tests d’intégration et génération OpenAPI à jour (`go generate` puis diff vide).

### Patch et build

- patches 0001→0010 appliqués dans une copie temporaire avant création du 0011 ;
- `git apply --check` cumulatif 0001→0011 ;
- `git status --porcelain vendor/elementum` vide dans le repo ;
- `gofmt` et génération OpenAPI sans build daemon local ;
- `daemon-tests` puis build CI après accord de push ;
- pull de l’artefact et rebuild local de `dist/pitare.exe`.

### Preuve live attendue

Sur le même Behemoth à 24,8 % puis 28,3 % :

- le log `Buffer` contient la pièce cible dans sa plage ;
- mpv reste en pause jusqu’au cache seuil ;
- les captures `window` bougent après déblocage ;
- aucune progression n’est écrite pendant l’attente ;
- le timeout est vérifié par un test déterministe à deadline courte ; en live, tout timeout naturel est consigné sans coupure du réseau utilisateur.

Le témoin The Man with the Bag à 0 % doit conserver son comportement actuel.
