# Design — STEPUP Lot 1 (P0) : ressenti immédiat

Date : 2026-12-11. Base : `docs/STEPUP-UI.md` (recos R1–R5). Lot 1 = R1 recherche live,
R2 command palette, R3 hero backdrop fiche, R4 transitions, R5 micro-interactions.

**Décisions utilisateur :**
- La **command palette remplace la barre de recherche du haut** : la top bar garde logo + nom
  à gauche, état daemon à droite, et une **zone centrale cliquable « Rechercher… (Ctrl+K) »**
  (style Windows 11). Ctrl+K ou clic ouvre la palette.
- **Hero fiche = ~340 px avec scrim dégradé** (linear-gradient, pas de flou), pattern Netflix.

## R2 + R1 — Command palette (remplace la barre globale)

- Nouveau `pitare/ui/command_palette.py` : `CommandPalette(QDialog)` frameless, modal, centrée,
  largeur ~640 px. En haut un `QLineEdit` (placeholder `palette.placeholder` = « Rechercher un
  film, une série, un anime, un torrent… »), en dessous une `QListWidget` de résultats.
- **Live search** : `textChanged` → debounce 300 ms → même pipeline que la recherche globale
  (`client.search` + `search_anime` + `search_torrents` + local) dans des workers existants de
  `SearchTab` ; la palette réutilise `SearchTab.run_search` puis lit les résultats, OU lance ses
  propres workers. Décision : la palette appelle `search_tab.run_search(query)` (qui peuple les
  sections) et affiche en parallèle un résumé « voir tous les résultats dans Recherche » ;
  la sélection d'un média ouvre sa fiche (`open_media`) ou lance la lecture (`play_requested`).
- **Actions rapides** (quand la query est vide ou en complément, section « Actions ») :
  Reprendre la lecture (si `resumable_entries`), Aller à Recherche/Films/Séries/Anime/
  Téléchargements/Bibliothèque/Paramètres, Vider la file d'attente, Ouvrir les paramètres daemon.
  Navigation clavier : ↑/↓ + Entrée, Échap ferme.
- Entrée sur « Voir tous les résultats » → ferme la palette, `sidebar` row 0, la recherche est
  déjà lancée (résultats visibles).
- `main_window.py` : `self.global_search` (QLineEdit) est **remplacé** par un `QPushButton`
  objectName `topSearch` (« Rechercher…  Ctrl+K ») centré dans la top bar. Raccourcis :
  Ctrl+K et Ctrl+F ouvrent la palette. `_on_global_search(query)` prend désormais la query en
  paramètre (les tests seront adaptés).
- i18n : clés `palette.*` (placeholder, actions.*, voir tous les résultats, section actions,
  section résultats, vide = « Aucun résultat — essaie un autre titre »).

## R3 — Hero backdrop sur la fiche détail (~340 px + scrim)

- `media_detail_page.py` : remplacer la bannière placeholder par un **HeroBanner(QWidget)** custom
  hauteur fixe 340 px, `paintEvent` : backdrop (pixmap chargée via le ThumbnailLoader existant,
  clé `banner:{tmdb_id}`) couvrant en KeepAspectRatioByExpanding, puis **scrim =
  QLinearGradient vertical** (transparent en haut → `bg` opaque en bas, ~70 %), puis par-dessus
  (widgets enfants ou paint) : titre (24 px bold), meta chips (année, kind, note ★, durée, genres),
  synopsis (2 lignes max, elidé), et la rangée de boutons (Retour, Lire, Favori, Suivi) **dans le
  hero** en bas à gauche. Le contenu (streams/épisodes/saisons) reste en dessous sur fond `bg`.
- Fallback si pas de backdrop : dégradé uni sobre (deux couleurs du thème) + même scrim.
- Le poster 2:3 reste affiché à gauche du hero ? Non — le hero remplace la bannière ; le poster
  passe en petit (120 px) flottant à gauche dans le hero, chevauchant la jonction hero/contenu
  (pattern Plex/Netflix) — optionnel, on garde le poster dans le hero à gauche, taille 120x180.
- i18n : clés existantes réutilisées (detail.*) + `detail.play` existe.

## R4 — Transitions de navigation (150–250 ms)

- `main_window._switch_stack(index)` : fade 180 ms entre les vues du `QStackedWidget`
  (QGraphicsOpacityEffect + QPropertyAnimation sur l'opacité du widget entrant ; l'ancien
  reste visible dessous pendant le fade). Remplace tous les `stack.setCurrentIndex(...)`.
- `section.py` : collapse **animé** — `QPropertyAnimation` sur `maximumHeight` du `body`
  (0 ↔ sizeHint, 200 ms, easing OutCubic). Le header reste visible pendant l'anim.
- Hover cartes : bordure accent existante + **transition QSS 150 ms** sur la bordure/couleur
  (voir R5). Pas de scale (les items QListWidget ne sont pas des widgets scalables simplement).

## R5 — Micro-interactions QSS (theme.py)

- Ajouter `transition: 150ms;` (ou 180ms) sur les sélecteurs interactifs : boutons primaires/
  secondaires/danger, `#sidebar::item`, `#cardGrid::item`, tabs, checkbox indicator, chips,
  lignes de liste, `#sectionChevron/#sectionGridBtn`, inputs focus. Qt QSS anime les changements
  de couleur/fond/bordure avec `transition`.
- `test_design_tokens.py` doit rester vert (les états :hover/:focus existent déjà).

## Fichiers touchés (Lot 1)

- Créer : `pitare/ui/command_palette.py`, `pitare/ui/hero_banner.py`
- Modifier : `main_window.py` (top bar, Ctrl+K, `_switch_stack`, `_on_global_search(query)`),
  `media_detail_page.py` (hero), `section.py` (collapse animé), `theme.py` (transitions + hero +
  palette), `search_tab.py` (run_search réutilisé, inchangé sinon), `i18n.py` (clés palette/hero FR/EN)
- Tests : nouveau `tests/test_ui_command_palette.py`, `tests/test_ui_hero.py` ; adapter
  `test_ui_tabs.py` / `test_ui_shortcuts.py` (global_search supprimé → palette), `test_design_tokens.py` doit passer.

## Critères de succès

- 323+ tests verts ; captures revues : `01` (top bar nouvelle), `02` (résultats), `03`/`07b`
  (hero backdrop + scrim), nouvelle capture palette, `12` (collapse animé — vérifié en test).
- Ctrl+K ouvre la palette partout ; recherche live visible (debounce 300 ms) ; Échap ferme.
- Hero : backdrop + scrim lisible (contraste titre ≥ 4.5:1 grâce au scrim).
