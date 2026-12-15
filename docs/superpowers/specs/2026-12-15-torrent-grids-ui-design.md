# Design — Amélioration des grilles de résultats torrents (2026-12-15)

> Spec validée oralement par l'utilisateur le 2026-12-15 (« On peut tout traiter non ? » → « vas y »).
> Périmètre : table des streams de la fiche détail + lignes de résultats torrents de l'onglet recherche.

## Objectif

Rendre les grilles de résultats torrents plus lisibles (scan rapide de la qualité/seeders),
plus actionnables (actions inline, menu enrichi), mieux filtrées (filtre texte + combinables),
et avec des états loading/empty explicites.

## Principes hérités (docs/DESIGN.md)

- Tokens uniquement (`tokens.py`, aucun hex en dur dans les vues), grille 4px, rayons imbriqués.
- Chips existants (`QLabel#chip`, `QPushButton#chipSoft` dans `theme.py`) réutilisés pour les badges qualité.
- i18n `tr()` fr + en, parité testée ; pas de « (s) » (clés `_plural`).
- `tests/test_design_tokens.py` (contrastes WCAG) doit rester vert.
- Captures `scripts/capture_screenshots.py` régénérées et commitées après modif UI.
- pytest par chunks uniquement (jamais de run full en local).

## Lot A — Lisibilité immédiate

1. **Badge qualité** : cellule qualité = chip coloré — 4K/2160p accent plein, 1080p accent soft, 720p neutre, inconnu « - ». Implémentation : `QTableWidgetItem` avec fond/bordure peints via `setBackground`/`setForeground` + coins arrondis non possibles en item natif → utiliser un `QLabel#chip` en `setItemWidget` OU texte avec couleur sémantique. **Arbitrage retenu** : `setItemWidget` avec `QLabel` objectName `chip` + property dynamique (`quality="4k"|"1080p"|"720p"|"other"`) stylé dans `theme.py`.
2. **Seeders visuels** : pastille 3 états à côté du chiffre — ≥100 `ok` (vert), ≥10 `warn` (ambre), sinon neutre ; seuils alignés avec le chip filtre « Seeders ≥ 10 » existant. Colonne = item widget (pastille + chiffre) ou deux colonnes ; retenu : **une colonne, item widget `QLabel` avec pastille peinte en background via property `seeds="high"|"mid"|"low"`**.
3. **Health seeders/Go** : fonction pure `seeders_per_go(seeders, size_bytes) -> float` dans `pitare/ui/rows.py` (testable), affichée en tooltip de la cellule seeds : « 53 seeds / 553 Mo ≈ 96 seeds/Go ».
4. **Ligne recommandée** : première ligne post-filtre (déjà triée par pertinence) reçoit bordure gauche accent 3px (role/`setData` + delegate ou property `recommended="true"` sur tous les items de la ligne, stylé QSS `#streamsTable::item[recommended="true"]` avec `border-left`) + badge « Recommandé » dans la colonne rang (colonne 6 actuellement cachée → la réafficher uniquement quand pertinent, ou badge dans la colonne provider). **Retenu** : property sur les items de la ligne + label « ★ » en colonne épisode/rang.

## Lot B — Actions & filtrage

5. **Actions inline au hover** : deux `QToolButton` (play ▶, queue ＋) en `setItemWidget` sur une nouvelle colonne « actions » (dernière, largeur fixe ~72px), visibles au hover de la ligne (`QSS #streamsTable::item:hover` ne couvre pas les widgets → `setCellWidget` + eventFilter sur la table pour show/hide, ou visibilité permanente à faible opacité). **Retenu** : colonne actions avec boutons toujours présents mais `QSS` opacité 0.35, hover ligne → 1.0 (via `setRowHidden`/stylesheet `:hover` sur la table ne marche pas pour widgets enfants → eventFilter `HoverEnter/HoverLeave` sur le viewport). Double-clic et menu contextuel existants conservés.
6. **Menu contextuel enrichi** (`_on_streams_context_menu`) : Lire / Ajouter à la file / **Copier le magnet** (QGuiApplication.clipboard) / **Copier le titre** / **Ouvrir la page du provider** (QDesktopServices, URL provider du stream si dispo) / **Exclure ce provider** (réutilise `pitare/providers/policy.py` : marquer `disabled` + persistance, cohérent avec l'UI settings providers). Nouvelles clés i18n `ctx.*`.
7. **Filtres combinables** au-dessus de la table (barre existante `streams_filters` étendue) :
   - champ texte « Filtrer… » (filtre sur le titre, insensible casse/accents via `fold_ascii`) ;
   - taille min/max (deux champs ou combo « < 1 Go / 1–5 Go / > 5 Go ») — retenu : **combo tailles prédéfinies** ;
   - multi-select providers via menu à cases (QComboBox non natif → `QPushButton` + `QMenu` à coches, pattern chips) ;
   - champ « Exclure » : mots séparés par espaces, exclus du titre (ex. `VOSTFR pack`).
   - Toute la logique dans une fonction pure `filter_streams(streams, text="", exclude="", size_bucket=None, providers=None, quality=None, min_seeders=None)` dans `pitare/ui/rows.py` ou `media_detail_page.py` — testable sans UI. `_filtered_streams()` l'appelle.
8. **États de la grille** : pendant la recherche progressive, N lignes skeleton (items grisés, opacité pulsée via `motion.py` si dispo sinon statique) ; à la fin, si 0 résultat et providers en échec connus (signal `providers` existant + `providers_cb`), état vide « N sources indisponibles » + liste des ids en échec + CTA « Réessayer » (réémet la recherche). Pattern état vide existant (icône 48 + titre + indice + CTA).

## Lot C — Structure

9. **Groupage pliable par provider** quand > 15 résultats ET > 2 providers distincts : lignes de groupe insérées dans la `QTableWidget` existante (item non sélectionnable, fond `surface_2`, texte « LimeTorrents (12) », clic = pli/dépli via `setRowHidden`). **Arbitrage retenu** (vs QTreeWidget) : pas de changement de widget, tri par colonne conservé dans chaque groupe. Logique pure `group_streams_by_provider(streams) -> list[(provider, [streams])]` testable ; le regroupement ne s'applique PAS si l'utilisateur a trié sur une autre colonne que le rang (détection via `horizontalHeader().sortIndicatorSection()`).
10. **Colonnes masquables** : clic droit sur l'en-tête → menu « Colonnes » à coches (Épisode, Qualité, Taille, Seeds, Provider) ; persistance via `pitare/config.py` (`Settings` dataclass + `load_settings`/`save_settings`, nouvelle clé `streams_columns: list[str]` avec défaut = état actuel). Colonnes 0 (titre) et actions non masquables.

## Fichiers touchés

- `pitare/ui/rows.py` : `seeders_per_go()`, `filter_streams()`, `group_streams_by_provider()` (purs, testés).
- `pitare/ui/media_detail_page.py` : `_render_streams_table` (badges, pastilles, ligne recommandée, colonne actions), `_on_streams_context_menu` (nouvelles actions), `_filtered_streams` (appelle `filter_streams`), barre de filtres étendue, skeletons, groupage, colonnes masquables.
- `pitare/ui/search_tab.py` : applique `filter_streams` + badges sur les lignes de résultats torrents (réutilise `RowWidget` étendu ou badges meta).
- `pitare/ui/theme.py` : styles `QLabel#chip[quality=…]`, pastille seeds, `border-left` recommandé, opacité actions au hover.
- `pitare/config.py` : clé `streams_columns`.
- `pitare/i18n.py` : nouvelles clés fr+en (`streams.filter.*`, `ctx.copy_magnet`, `ctx.copy_title`, `ctx.open_provider`, `ctx.exclude_provider`, `streams.empty_providers*`, `streams.recommended`, `streams.columns`, `streams.group_count`…).
- `tests/` : `test_ui_streams_filters.py` (nouveau, fonctions pures), `test_ui_media_detail.py` (rendu table, menu via helper), `test_design_tokens.py` (vert), i18n parité.
- `docs/screenshots/` : captures régénérées.

## Ordre d'implémentation (commit par lot)

Lot A → Lot B → Lot C. Chaque lot : tests en échec d'abord (TDD), implémentation, tests au vert, commit.

## Hors périmètre

- Pas de changement daemon/Go. Pas de nouveau provider. Tri par défaut inchangé (pertinence).
