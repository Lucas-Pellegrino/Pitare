# Design — Grilles pleine largeur, suppression du header de page, pagination compacte (2026-12-13)

## Contexte
Capture de l'onglet Anime : la grille de cards (`CarouselList`, `CARD_SIZE = 200×267`, spacing 16)
est centrée avec un large vide à gauche et à droite ; le header `#pageTitle` (« Anime », 24 px)
mange ~32 px de hauteur ; la pagination « ‹ Précédent | Page 1 / 3 | Suivant › » occupe toute une
ligne en bas. Objectif : occuper toute la largeur, gagner de la hauteur, compacter la pagination.

## Décisions (validées avec l'utilisateur)

1. **Périmètre des grilles** : toutes les grilles de posters — Recherche (résultats + tendances),
   Catalogue (Films/Séries), Anime, Bibliothèque, et la grille des acteurs de la fiche détail.
2. **Remplissage** : cards à taille dynamique (pas d'espacement extensible, pas de taille fixe).
3. **Header** : supprimé sur toutes les pages principales (la sidebar suffit), page détail inchangée.
4. **Pagination** : déplacée dans la barre supérieure à droite, version compacte.

## 1. Cards à taille dynamique

- `pitare/ui/thumbnails.py` : `compose_card(...)` gagne un paramètre `size: QSize = CARD_SIZE`,
  propagé à toutes les utilisations internes (`QPixmap(size)`, `placeholder_pixmap(title, size, ...)`,
  `poster.scaled(size, ...)`, calculs de layout `size.width()/size.height()`). Idem pour
  `placeholder_for` (ligne ~91 : `pix.scaled(CARD_SIZE, ...)` → `pix.scaled(size, ...)`).
  `CARD_SIZE` reste la valeur par défaut et la taille minimale.
- `pitare/ui/carousel.py` (`CarouselList`) :
  - Constantes `CARD_MIN_W = 200`, `CARD_MAX_W = 300` (hauteur = ratio 2:3, arrondie).
  - Au resize (et à l'apparition de la scrollbar verticale), calculer depuis `viewport().width()` :
    `cols = max(1, (w + spacing) // (CARD_MIN_W + spacing))`, puis si la card calculée dépasse
    `CARD_MAX_W`, augmenter `cols` (`cols = max(cols, ceil((w + spacing) / (CARD_MAX_W + spacing)))`) ;
    `card_w = (w - (cols-1) * spacing) // cols` ; `card = QSize(card_w, round(card_w * 267 / 200))` ;
    `setIconSize(card)` (avec `ResizeMode.Adjust`, le QListWidget relayout automatiquement).
  - Émettre un signal `card_size_changed(QSize)` ; les propriétaires reconnectent en bouclant
    sur leurs `_thumb_items` avec `_card_icon(item)` (même pattern que le rethème existant,
    ex. `catalogue.py:869-871`). La pixmap source est relue via `ThumbnailLoader.get(title)`,
    donc aucune pixmap n'a besoin d'être stockée pour le resize.
  - `minimumSizeHint()` continue de se baser sur `iconSize()`.
- Owners (`anime_tab.py`, `catalogue.py`, `library_view.py`, `search_tab.py`, `media_detail_page.py`) :
  - `item.setSizeHint(current_card_size + QSize(4, 4))` au lieu de `CARD_SIZE + QSize(4, 4)`
    (la taille courante est exposée par la grille, ex. `grid.card_size()`).
  - Connexion du signal `card_size_changed` → recomposition de toutes les cards visibles.
- Détection du resize effectif : `resizeEvent` du `CarouselList` + `rangeChanged` de la scrollbar
  verticale (le viewport rétrécit quand la scrollbar apparaît sans resize du widget).

## 2. Suppression du header de page

- `pitare/ui/main_window.py` : supprimer la création de `page_header_row` / `page_title`
  (lignes ~195-202). `_sync_page_header` ne gère plus que les marges de `content_layout`
  (pages normales : `setContentsMargins(16, 12, 16, 0)` ; page détail index 6 : `(0, 0, 0, 0)`).
- `tests/test_ui_tabs.py:1116-1139` : tests du header à réécrire (header absent des pages principales,
  marges conservées, page détail plein écran inchangée).

## 3. Pagination compacte dans la barre du haut

- `anime_tab.py` et `catalogue.py` : supprimer le layout `pager` du bas (stretch + prev + label + next + stretch).
- Dans la barre du haut, après `filters_btn`/`retry_btn` : `prev_btn` et `next_btn` en **icônes seules**
  (texte vide, `setIcon` chevron 14 px conservé, tooltips/accessibilité conservés via les clés
  `pager.prev`/`pager.next` existantes), et `page_label` au nouveau format court.
- Nouvelle clé i18n `pager.page_short` : fr `"{cur} / {total}"`, en `"{cur} / {total}"` (parité fr+en testée).
  `pager.page` reste pour d'éventuels autres usages.
- Attributs `prev_btn`/`next_btn`/`page_label` conservés (les tests existants continuent de cibler les mêmes objets).

## Hors scope
- Pas de changement de `PAGE_SIZE`, de la logique de fetch/pagination serveur, ni du drawer de filtres.
- Pas de modification du daemon (aucun patch 0005 dans ce chantier).

## Vérification
- Tests unitaires : calcul de colonnes/taille (min, max, largeurs intermédiaires), signal émis au resize,
  recomposition des cards, header absent, pager dans la barre du haut avec `pager.page_short`,
  parité i18n fr/en. Tests existants mis à jour.
- `tests/test_design_tokens.py` (contrastes/états QSS) au vert.
- Captures offscreen régénérées (`scripts/capture_screenshots.py`) et commitées après la modif de `pitare/ui/**`.
- Rebuild exe local (`py -3.12 scripts/rebuild_all.py`) → TOUT EST VERT, smoke `timeout 12 ./dist/pitare.exe`.
