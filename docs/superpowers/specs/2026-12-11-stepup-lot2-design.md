# Design — STEPUP Lot 2 (P1) : richesse des pages

Date : 2026-12-11. Base : `docs/STEPUP-UI.md` (R6–R10). Lot 1 (P0) livré (`10d8ef1`).

## R6 — Home : hero « Reprendre » pleine largeur

Si `library.resumable_entries()` non vide, la home affiche en haut (avant les chips) un
**hero de reprise** pleine largeur, hauteur ~260 px : backdrop du média (ThumbnailLoader,
clé `resume:{work_key}`) + scrim sombre (même pattern que la fiche, `HeroBanner` réutilisé
en hauteur réduite ou widget dédié) + titre + « {pct}% » + bouton primaire « Reprendre »
→ `play_requested`. La liste « Reprendre la lecture » (top 4) reste en dessous.
Si rien à reprendre : pas de hero (home inchangée).
Fichier : `pitare/ui/search_tab.py` (`_build_home`, `_load_resume`).

## R7 — Fiche détail « premium » (Infuse/Plex)

Le hero a déjà poster/titre/meta/chips/synopsis/cast. Compléter dans `_populate_header` :
durée (min), note ★ agrégée, nombre de saisons/épisodes, statut, genres (chips) —
vérifier que tout ça s'affiche quand les données existent (daemon `show()` renvoie genres,
cast, episode_runtime, number_of_seasons...). + badge « Dans ma bibliothèque » (favori/suivi/
en cours) dans le hero. Saisons : la vue saisons reste une liste de lignes enrichies
(nom, nb épisodes, air date) — pas de carrousel ici.
Fichier : `pitare/ui/media_detail_page.py`.

## R8 — Streams : chips de filtres rapides + tri en un clic

Au-dessus de `streams_table` (fiche détail), une rangée de chips : **Toutes / 4K / 1080p /
720p** + **seeders ≥ 10** (toggle). Filtre client-side immédiat (re-render table).
Le tri par en-tête existe déjà (`sortingEnabled`). Badge « cached » si le stream a
`extra.cached` (daemon) dans la colonne source. La section Torrents de la recherche a déjà
ses filtres (qualité/seeders) — on harmonise juste le style chips.
Fichier : `pitare/ui/media_detail_page.py` (`_render_streams_table` + header row).

## R9 — Skeletons shimmer en chargement

Nouveau `pitare/ui/skeleton.py` : `ShimmerCard(QWidget)` — carte 2:3 (CARD_SIZE) gris
arrondie avec un dégradé mobile animé en boucle (QPropertyAnimation sur une propriété
`phase` custom, 1.4 s, loop). `skeleton_row(n)` retourne un layout horizontal de n skeletons.
Affiché pendant le chargement dans : grilles de la recherche (`_set_loading`), catalogue,
anime, home tendances, bibliothèque, et la `list_area` de la fiche (lignes 64px).
`prefers-reduced-motion` / offscreen : pas d'anim (phase fixe).
Fichiers : `pitare/ui/skeleton.py` (nouveau), hooks dans `search_tab.py`, `catalogue.py`,
`anime_tab.py`, `library_view.py`, `media_detail_page.py`.

## R10 — Toasts : pause au survol, pas d'auto-dismiss avec action

`ToastStack.push` : le timer d'auto-dismiss devient un QTimer persistent par toast ;
`enterEvent`/`leaveEvent` sur le wrapper → pause/reprise. Si `action` est fourni :
`timeout_ms=0` (ne disparaît pas seul). Fichier : `pitare/ui/toasts.py`.

## Tests & vérif

- Nouveaux tests : hero home (présent si resumable, absent sinon, clic → play), chips
  streams (filtre), skeleton (présent en chargement, absent après), toasts (pause hover,
  action = pas d'auto-dismiss). i18n FR/EN pour les nouvelles clés.
- Captures revues : 01 (home hero), 03 (fiche), 02 (skeletons en chargement — scène dédiée),
  17 (toasts).
