# Design — Mini-barre 3 boutons, vue Téléchargements enrichie, picker de sous-titres au lancement

Date : 2026-12-17
Statut : design présenté et approuvé par l'utilisateur (2026-12-17)

## Objectif

Revoir l'état de l'app pendant la lecture d'un stream :

1. Remplacer le mini-lecteur complet (dont la plupart des contrôles ne servaient
   à rien en lecture réelle) par une **mini-barre à 3 boutons** : Réouvrir le
   lecteur, Kill le lecteur, Infos.
2. Faire de la **vue Téléchargements** le centre de contrôle de la lecture :
   ligne « en lecture » avec actions + panneau détail (buffer, réseau, position,
   sous-titres).
3. **Fin de la sélection automatique de sous-titres** : au lancement du stream,
   proposer les sous-titres trouvés, triés par pertinence, et laisser
   l'utilisateur choisir.

## Décisions utilisateur (2026-12-17)

- Approche **B** retenue : mini-barre 3 boutons conservée, pas de suppression
  totale du mini-lecteur ; le détail vit dans la vue Téléchargements.
- Picker de sous-titres : **auto-sélection si un seul résultat**, picker
  sinon. Toujours jamais de choix automatique silencieux quand plusieurs
  résultats existent.
- Langues de recherche : **primary + fallback** des réglages (inchangé).
- La file d'attente (auparavant ancrée au mini-lecteur) déménage dans la vue
  Téléchargements.

## Faits techniques actés (vérifiés dans le code)

- `/api/torrents` (daemon) expose chaque torrent avec `has_player: true` quand
  un lecteur y est attaché, plus `progress`, `download_rate`, `upload_rate`,
  `peers`, `seeds`, `state`, `info_hash`, `name` (`vendor/elementum/api/json/api.gen.go`).
- `/api/playback/{id}` fournit `stream_url` (lien signé, valide tant que la
  session tourne), `buffer_progress`, `download_rate`, `peers`, `seeds`, `state`.
  Tant que la session daemon est vivante, « Réouvrir le lecteur » = relancer
  `player.play(stream_url, start_percent=pos/dur*100)`.
- « Kill le lecteur » = `player.stop()` seul (mpv fermé, session daemon
  vivante, réouvrable). « Arrêter » = `stop_playback(session_id)` + `player.stop()`.
- Le mécanisme `sub-add` à chaud existe déjà (`_poll_subtitle`) : un sous-titre
  choisi après le lancement du lecteur se branche sans attendre.
- subliminal 2.8 (installé) expose `core.list_subtitles(provider, video, languages)`
  (liste sans télécharger) et `core.download_subtitles` (télécharge un choix).
- Le modèle `PlaybackSession` du daemon n'a **aucun champ sous-titre** : toute
  la visibilité sous-titres est côté app.

## Changement 1 — Mini-lecteur -> mini-barre 3 boutons

`pitare/ui/mini_player.py` est réduit à :

- vignette 56x32 + titre du média en cours ;
- bouton **Réouvrir le lecteur** : si le process mpv est mort mais la session
  daemon vivante, relancer `player.play(stream_url, sub_path, start_percent=pos/dur*100)` ;
  bouton désactivé sinon ;
- bouton **Kill le lecteur** : `player.stop()` seul (session daemon conservée) ;
- bouton **Infos** : bascule sur l'onglet Téléchargements et sélectionne la
  ligne du torrent en lecture.

Supprimés : prev/next, play/pause, seek, volume, vitesse, plein écran, file
d'attente, temps/% (mpv les gère nativement via OSD/clavier). Les signaux et
slots correspondants sont retirés de `main_window.py`.

`main_window.py` : suppression du câblage des signaux retirés
(`play_pause_clicked`, `seeked`, `volume_changed`, `speed_changed`, etc.)
et des appels `mini.set_progress/set_position/set_time/set_playing/set_queue_count`.

## Changement 2 — Vue Téléchargements enrichie

`pitare/ui/downloads_view.py` :

- La ligne avec `has_player: true` (ou `info_hash` == média en cours) reçoit
  l'état traduit **« ▶ En lecture »** et des actions contextuelles :
  Réouvrir le lecteur, Kill le lecteur, Arrêter (stop daemon + mpv),
  Pause/Reprendre (inchangé).
- **Panneau détail** de la ligne en lecture (sélection) : position de lecture
  `pos/dur` (IPC mpv quand le process tourne, sinon « lecteur fermé »),
  buffer %, ↓/↑ Mo/s, peers/seeds, état daemon (`state == "error"` -> toast),
  et bloc **Sous-titres** : état courant (recherche… / langue active /
  aucun trouvé / désactivé) + bouton « Choisir les sous-titres » qui rouvre
  le picker à la demande.
- **File d'attente** : le `QueuePanel` y est intégré en section au-dessus de la
  liste des torrents (remplace l'ancrage au mini-lecteur).

## Changement 3 — Picker de sous-titres au lancement

`pitare/subtitles.py` :

- Nouveau `search_subtitles(video_name, languages, cache_dir, creds, search_name)`
  basé sur `subliminal.core.list_subtitles` : retourne la liste des candidats
  (langue, provider, score, hearing_impaired, id) **sans télécharger**,
  sur les noms d'essai existants (search_name propre puis titre brut).
- Nouveau `download_chosen(subtitle, video_name, cache_dir) -> Path` basé sur
  `core.download_subtitles`.
- `pick_subtitle` (sélection automatique) et `SubtitleDialog` (choix de langue)
  sont supprimés.

`pitare/ui/subtitle_dialog.py` -> `SubtitlePickerDialog` :

- Liste des résultats **triés par score décroissant**, colonnes : langue,
  provider, score, malentendants ; pré-sélection du meilleur score ;
  option « Aucun sous-titre » ; case « Ne plus proposer au lancement »
  (écrit `settings.ask_subtitle_language = false`).

Flux au lancement (`main_window._play` / `_start_play_worker`) :

1. La recherche `search_subtitles` démarre en parallèle du handshake play
   (thread existant `_sub_thread`, langues = primary + fallback).
2. Résultats : **0** -> toast « Aucun sous-titre trouvé » ; **1** ->
   téléchargement direct + toast « Sous-titre XX ajouté » (pas de picker) ;
   **2+** -> `SubtitlePickerDialog` (résultats triés) -> téléchargement du choix.
3. Le `.srt` est passé en `--sub-file` si le lecteur démarre après le choix,
   sinon ajouté à chaud via `sub-add` (`_poll_subtitle`, mécanisme existant).

Le setting `ask_subtitle_language` change de sens : « proposer les sous-titres
au lancement » (oui/non). Quand non, aucun téléchargement (équivalent de
l'ancien « Sans sous-titres » mémorisé).

## Fichiers touchés

- `pitare/ui/mini_player.py` — réduit à la mini-barre 3 boutons.
- `pitare/ui/main_window.py` — câblage mini-barre, flux sous-titres, déplacement file d'attente.
- `pitare/ui/downloads_view.py` — ligne « en lecture », actions, panneau détail, section file d'attente.
- `pitare/ui/subtitle_dialog.py` — `SubtitlePickerDialog`.
- `pitare/subtitles.py` — `search_subtitles`, `download_chosen` ; suppression `pick_subtitle`.
- `pitare/ui/queue_panel.py` — réancré dans la vue téléchargements.
- i18n fr + en (parité testée) ; clés obsolètes supprimées des deux fichiers.

## Tests & vérification

- `tests/test_ui_mini_player.py` réécrit pour la mini-barre 3 boutons.
- Nouveaux tests : picker sous-titres (tri par score, auto si 1 résultat,
  0 résultat, « ne plus demander »), vue téléchargements (état « en lecture »,
  actions réouvrir/kill/arrêter, panneau détail).
- Parité i18n fr/en, `tests/test_design_tokens.py` au vert.
- Captures offscreen régénérées (`scripts/capture_screenshots.py`) si la modif
  touche le rendu ; pytest en background chunkés (watchdog).

## Hors scope

- Sous-titres embarqués dans le torrent : non exposés par le daemon
  (`PlaybackSession` sans champ subtitle) — nécessiterait un patch Elementum,
  hors périmètre de cette spec.
- Changement de position/volume depuis l'app : abandonné au profit des
  contrôles natifs de mpv.
