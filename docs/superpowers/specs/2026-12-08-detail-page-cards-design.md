# Design : page détail plein écran + recherche en cartes (2026-12-08)

Approuvé verbalement par Lucas le 2026-12-08 après présentation des options.

## Contexte (faits vérifiés)

- L'ancien volet `MediaDetailPanel` (280–340 px fixe, pile interne + bouton Retour)
  rendait la navigation difficile (remonté par l'utilisateur).
- Le daemon renvoie déjà dans `/api/search` les posters en URL complète
  (`poster` w342, `backdrop` w1280) et le synopsis (`overview`) — vérifié en live
  sur `http://127.0.0.1:65220/api/search?query=dune&type=movie`.
- Le Catalogue utilisait déjà une grille de cartes (`QListWidget` IconMode +
  `compose_card` + `ThumbnailLoader` avec cache disque) ; la Recherche utilisait
  un `QTableWidget` sans images.

## Décisions

1. **Navigation** : plus de volet latéral. Chaque onglet (Recherche, Catalogue)
   bascule en plein écran vers une page détail via un `QStackedWidget`
   (page résultats ↔ page détail). Bouton « ← Retour aux résultats » ;
   la pile interne (fiche → saisons → épisodes → streams) est conservée mais
   rendue en pleine largeur avec fil d'Ariane.
2. **Recherche en cartes** : le `QTableWidget` est remplacé par la même grille
   de cartes que le Catalogue (poster TMDB async, titre en overlay, chip année/type).
3. Composant partagé : `MediaDetailPage` (`pitare/ui/media_detail_page.py`),
   utilisé par les deux onglets. `MediaDetailPanel` supprimé.

## Fichiers

- Nouveau : `pitare/ui/media_detail_page.py` (page détail : bannière backdrop,
  poster, titre, meta, synopsis, liste seasons/episodes/streams, états
  loading/error+Réessayer, `_FetchWorker` QThread conservé).
- Modifiés : `pitare/ui/search_tab.py` (grille cartes + stack), `pitare/ui/catalogue.py`
  (splitter → stack), `pitare/i18n.py` (clés `detail.back`, `detail.seasons`,
  `detail.episodes`), `tests/test_ui_tabs.py`.
- Supprimé : `pitare/ui/media_detail_panel.py`.
