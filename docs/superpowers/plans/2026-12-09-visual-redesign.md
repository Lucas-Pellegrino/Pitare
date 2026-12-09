# Visual Redesign "Nocturne" — Plan d'implémentation

> **For agentic workers:** exécution en natif (pas de sous-agents), un commit par task,
> tests verts avant chaque push. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Transformer l'interface de Pitare (PySide6/QSS) en un design "studio" — direction
artistique ciné dark premium, finition designer — sans toucher à la logique fonctionnelle.

**Architecture:** Le design vit entièrement dans `pitare/ui/tokens.py` (échelles de tokens v3) +
`pitare/ui/theme.py` (QSS généré) + nouveau `pitare/ui/icons.py` (icônes SVG inline tintables).
Les widgets consomment les tokens via objectName ; aucun hardcode de couleur/taille en dehors.

**Tech Stack:** PySide6 (Qt6, style Fusion), QSS, QPainter/QSvgRenderer, pytest (offscreen),
`scripts/capture_screenshots.py` pour la revue visuelle.

**Skills de référence appliqués** (installés dans `~/.vibe/skills/`) : `refactoring-ui`
(échelles contraintes, profondeur par la lumière), `frontend-design` (direction distincte,
pas de défaut "AI slop", un seul endroit où on dépense le boldness), `better-ui` / `better-interface`
/ `better-typography` (jakubkrehel), `qt-ui-design` (Qt officiel), `visual-design-foundations`,
`ui-ux-design`, `ux-heuristics`, `nielsen-heuristics-audit`, `wcag-accessibility-audit`,
`pyqt6-ui-development-rules`, `ui-design-review`, `frontend-ui-engineering`.
Règles du projet : `AGENTS.md` (plan avant code, boucle capture→critique→correction, CRLF via
`edit`, tests `py -3.12 -m pytest -q --deselect tests/test_player_ipc.py`, captures +
vérif SHA règle #12).

---

## Direction artistique "Nocturne"

**Idée force** : un lecteur vidéo de nuit — fond charbon bleuté profond, surfaces qui
s'éclairissent par paliers (élévation = lumière, pas bordure), un seul accent indigo
réservé aux actions primaires/sélection/focus, typographie système (Segoe UI) sur échelle
fixe, icônes SVG dessinées main. Zéro emoji dans l'UI. Un seul moment "fort" : les
posters des cards.

### Palette (validée WCAG AA par calcul, voir T1)

Échelle de gris bleutés 50→950 + accent indigo + sémantique :

| Token | Dark | Light | Usage |
|---|---|---|---|
| bg | `#0A0C10` (g950) | `#F6F7F9` (g50) | fond fenêtre |
| bg_rail | `#0E1117` (g900) | `#EEF0F4` (g100) | sidebar, mini-player |
| surface | `#1A2030` (g800) | `#FFFFFF` | panneaux, tables, cartes |
| surface_2 | `#232B3D` (g700) | `#EEF0F4` (g100) | hover, inputs |
| input | `#232B3D` (g700) | `#FFFFFF` | champs |
| text | `#F7F9FC` (g50) | `#10131A` (g950) | 18.6:1 / 17.3:1 |
| muted | `#98A3B8` (g300) | `#6B7280` (g500) | 7.4:1 / 4.5:1 |
| faint | `#7C88A1` | `#6B7280` | placeholders, labels |
| border | `rgba(255,255,255,.07)` | `rgba(16,19,26,.08)` | séparateurs |
| accent (bouton) | `#4F46E5` (a600) | `#4338CA` (a600) | blanc dessus 6.3:1 / 7.9:1 |
| accent (texte dark) | `#818CF8` (a400) | `#4338CA` | 6.6:1 / 7.4:1 |
| accent_soft | `rgba(99,102,241,.14)` | `rgba(67,56,202,.10)` | sélection, hover |
| ok | `#34D399` | `#059669` | daemon en ligne |
| danger | `#F87171` | `#DC2626` | stop, supprimer |
| warn | `#FBBF24` | `#D97706` | avertissements |

### Échelles contraintes (refactoring-ui : jamais de valeur ad hoc)

- **Type** : `12, 13, 14, 16, 18, 20, 24, 30` px — poids 400/600/700 uniquement.
  Letter-spacing : `-0.01em` sur titres ≥24px, `+0.06em` sur labels uppercase 11px.
- **Spacing** : `4, 8, 12, 16, 24, 32, 48, 64`.
- **Radii** : `6, 10, 14, 16, 20` — règle d'imbrication : rayon externe = interne + padding.
- **Élévation (ombres, 5 niveaux)** appliquées par `QGraphicsDropShadowEffect` (QSS ne sait
  pas faire d'ombres) : bouton `0 1px 2px a20`, dropdown/menu `0 4px 12px a25`, card hover
  `0 8px 24px a30`, mini-player `0 -4px 24px a35`, dialogue/toast `0 16px 48px a45`.
- **Opacités** fixées : `.07 .14 .45 .72` pour bordures, overlays, désactivés.

---

## Tasks

### Task 1: Tokens v3 + test de contraste AA renforcé

**Files:**
- Modify: `pitare/ui/tokens.py`
- Modify: `tests/test_design_tokens.py`

- [ ] Remplacer `DARK_TOKENS`/`LIGHT_TOKENS` par les palettes ci-dessus + ajouter les
      échelles : `SPACING_SCALE = [4,8,12,16,24,32,48,64]`, `TYPE_SCALE = {"caption":12,"body":13,"subtitle":14,"meta":16,"section":18,"title":24,"hero":30}`,
      `RADII = {"sm":6,"md":10,"lg":14,"card":16,"xl":20}`, `ELEVATIONS` (5 niveaux blur/offset/alpha),
      `OPACITY = {...}`. Garder la signature `tokens(theme, accent)` existante (tests et
      `theme.py` en dépendent).
- [ ] Étendre `tests/test_design_tokens.py` : assert contraste AA **4.5** (et non 3.0) pour
      `faint`, `white/accent >= 4.5`, `accent texte / bg >= 4.5` dans les deux thèmes.
- [ ] Run: `py -3.12 -m pytest tests/test_design_tokens.py -q 2>&1 | tr '\r' '\n' | tail -3`
- [ ] Commit: `git commit -m "feat(ui): tokens v3 — palette Nocturne validée WCAG AA 4.5"`

### Task 2: `icons.py` — set d'icônes SVG inline tintables

**Files:**
- Create: `pitare/ui/icons.py`
- Create: `tests/test_ui_icons.py`

- [ ] ~16 icônes 24x24 viewBox, `stroke="currentColor"` `fill="none"` `stroke-width="1.8"`
      (style Lucide/Feather) : search, film, star, sparkles (anime), download, clock,
      play, pause, skip-back, skip-fwd, stop, volume, maximize, list, settings, x, check,
      alert, info, arrow-left, loader. Fonction `icon(name, size, color) -> QIcon` via
      `QSvgRenderer` + recolor (remplacer `currentColor` par la couleur demandée).
      Exemple de SVG (search) :
      `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"><circle cx="11" cy="11" r="7"/><path d="m20 20-3.5-3.5"/></svg>`
- [ ] Test : rendre chaque icône en 16/24/48px, assert `!pixmap.isNull()` et couleur dominante.
- [ ] Run: `py -3.12 -m pytest tests/test_ui_icons.py -q 2>&1 | tr '\r' '\n' | tail -3`
- [ ] Commit: `git commit -m "feat(ui): set d'icônes SVG inline tintables (icons.py)"`

### Task 3: `theme.py` v3 — QSS premium depuis tokens v3

**Files:**
- Modify: `pitare/ui/theme.py`
- Modify: `tests/test_design_tokens.py` (états QSS)

- [ ] `_qss(t)` regénéré : couleurs 100% depuis tokens ; `QWidget` transparent avant
      `QMainWindow/QDialog` (règle d'ordre conservée) ; bordures réservées aux inputs,
      séparateurs et sélections (better-ui : ombre = élévation, bordure = structure) ;
      focus visible partout : `QLineEdit:focus, QPushButton:focus, ... { border: 1px solid accent; outline: none; }`
      + `QListWidget::item:focus { ... }` ; scrollbars 8px thumb arrondi ; `QTableWidget`
      sans grille verticale, séparateurs horizontaux fins ; `QHeaderView` transparent.
- [ ] `apply_dialog_shadow(dialog, level=4)` paramétré par `ELEVATIONS`.
- [ ] `hover lift` des boutons : `QPushButton:hover` fond accent_hover + ombre niveau 1
      impossible en QSS → rester sur changement de fond + `:pressed` plus sombre.
- [ ] Mettre à jour le test des états QSS (`test_qss_defines_all_states`) avec les nouveaux
      objectNames.
- [ ] Run: `py -3.12 -m pytest tests/test_design_tokens.py tests/test_ui_tabs.py -q 2>&1 | tr '\r' '\n' | tail -3`
- [ ] Commit: `git commit -m "feat(ui): QSS v3 généré depuis tokens Nocturne"`

### Task 4: Shell — sidebar, top bar, empty states vectoriels

**Files:**
- Modify: `pitare/ui/sidebar.py`, `pitare/ui/main_window.py`, `pitare/ui/search_tab.py`
- Modify: `scripts/capture_screenshots.py`

- [ ] Sidebar 224px : logo = pastille accent 36px avec "P" blanc 700 + nom en 18px/700 ;
      items avec `icons.icon(...)` 18px au lieu des emojis ; selected = fond accent_soft +
      barre gauche 3px accent ; label de section en 11px uppercase letter-spacing.
- [ ] Top bar : champ recherche avec icône loupe peinte à gauche (padding-left 34px via
      QSS `QLineEdit#globalSearch { padding-left: 34px; }` + icône en background-image SVG
      data-URI tinté, ou QLabel positionné par-dessus) ; daemon pill = point coloré ok/danger
      + texte, ombre niveau 1, radius 999 (pilule).
- [ ] Empty states : remplacer l'emoji 🔍 par `icons.icon("search", 64, faint)` + titre
      18px/700 + hint muted — dans search_tab, catalogue, anime_tab, history_view, downloads_view.
- [ ] Run tests UI existants ; commit: `feat(ui): shell Nocturne — sidebar icônes SVG, topbar, empty states`

### Task 5: Cards & grilles — `thumbnails.py` compose_card v2

**Files:**
- Modify: `pitare/ui/thumbnails.py`, `pitare/ui/catalogue.py`, `pitare/ui/anime_tab.py`, `pitare/ui/search_tab.py`

- [ ] `compose_card` v2 : poster 2:3, overlay dégradé doux (alpha 0→190, démarrant à 55%),
      titre 12px/600 avec ombre portée texte (QPainter drawText décalé 0,1 en noir a120),
      chip qualité = pilule rgba(10,12,16,.65) + texte 10px/700 blanc en haut-droite,
      rayon 16, bordure 1px rgba(255,255,255,.06) au repos.
- [ ] Hover des cards (QSS `#cardGrid::item:hover`) : bordure 2px accent + fond surface_2.
- [ ] Placeholder : dégradé deux tons depuis le hash + initiales centrées 30px/700 blanc a200
      (déjà le principe, affiner les couleurs pour coller à la nouvelle échelle de gris).
- [ ] Run: `py -3.12 -m pytest -q --deselect tests/test_player_ipc.py 2>&1 | tr '\r' '\n' | tail -1`
- [ ] Commit: `feat(ui): cartes média v2 — overlay doux, chip pilule, hover accent`

### Task 6: Fiche détail, mini-player, toasts, overlay de chargement

**Files:**
- Modify: `pitare/ui/media_detail_page.py`, `pitare/ui/mini_player.py`, `pitare/ui/toasts.py`, `pitare/ui/main_window.py`

- [ ] Fiche détail : bannière radius 16 avec ombre niveau 2, poster radius 12, chips =
      pilules surface_2 + bordure, méta en muted, breadcrumb 13px muted avec `›` accent.
- [ ] Mini-player : barre flottante — fond bg_rail à 92% d'opacité + ombre `0 -4px 24px`
      niveau 3, radius top 16, icônes SVG pour tous les boutons + tooltips systématiques,
      slider groove 6px.
- [ ] Toasts : icône sémantique (ok/danger/info) 18px + texte, fond surface, ombre niveau 4,
      radius 10, fade in/out 200ms via `QGraphicsOpacityEffect` + `QPropertyAnimation`.
- [ ] Busy overlay : fond `rgba(10,12,16,.72)` + carte centrée (pas un label plein écran) :
      spinner animé (QWidget custom paint, rotation QTimer 16ms, 28px, arc accent) + titre
      + stats (déjà là). Nouveau mini-widget `Spinner` dans `pitare/ui/spinner.py`.
- [ ] Run: suite complète ; commit: `feat(ui): détail/mini-player/toasts/overlay — finition Nocturne`

### Task 7: Dialogues + splash

**Files:**
- Modify: `pitare/ui/settings_dialog.py`, `pitare/ui/providers_dialog.py`,
  `pitare/ui/episode_dialog.py`, `pitare/ui/subtitle_dialog.py`, `pitare/ui/splash.py`

- [ ] Tous les dialogues : radius 20, ombre niveau 5, marges internes 24, titre 18px/700 en
      haut + séparateur fin, boutons OK/Cancel avec accent sur OK.
- [ ] Splash : aligné sur Nocturne (dégradé g950→g900, pastille accent600, titre 24px/700,
      sous-titre muted, barre de progression fine accent en bas au lieu du texte seul).
- [ ] Run: suite complète ; commit: `feat(ui): dialogues et splash Nocturne`

### Task 8: Captures, revue visuelle itérative, qualité finale

**Files:**
- Modify: `scripts/capture_screenshots.py` (thème dark par défaut + une passe light)
- Modify: `docs/screenshots/*.png` (régénérées)

- [ ] `QT_QPA_FONTDIR=/c/Windows/Fonts py -3.12 scripts/capture_screenshots.py` — capture dark
      + light de chaque écran (main, search, détail, catalogue, anime, downloads, history,
      mini-player, settings, providers, splash).
- [ ] **Boucle AGENTS.md #4** : je regarde chaque PNG, je critique (miroir : retirer un
      accessoire), je corrige, je re-capture — au moins 2 passes par écran principal.
- [ ] Vérifier règle #12 : après push, `gh run list --workflow screenshots.yml` — dernier run
      sur docs/screenshots doit être au SHA courant.
- [ ] Suite complète verte: `py -3.12 -m pytest -q --deselect tests/test_player_ipc.py 2>&1 | tr '\r' '\n' | tail -1`
- [ ] Rebuild exe (UI modifiée) : `py -3.12 -m PyInstaller --onefile --windowed --name pitare --add-data "pitare\providers\legal_providers.json;pitare\providers" --add-data "pitare\providers\blocked_providers.json;pitare\providers" --add-data "pitare\daemon\elementum_default_settings.json;pitare\daemon" --add-binary "build\bin\elementum.exe;." main.py`
      puis zip dans `dist/`.
- [ ] Commit final + push: `docs: plan + captures Nocturne` et résumé des commits.

---

## Hors scope

- Aucun changement fonctionnel (pas de feature, pas de fix de bug — l'audit `docs/AUDIT-UIUX.md`
  reste en liste d'attente séparée).
- Pas de nouvelle dépendance (icônes = SVG inline, pas de bibliothèque d'icônes).
- Pas de sous-agents ; exécution en natif.

## Critères d'acceptation

- [ ] `tests/test_design_tokens.py` au vert avec seuils AA 4.5 renforcés.
- [ ] Suite complète verte (173+ tests).
- [ ] 10+ captures `docs/screenshots/` régénérées, revues visuellement par moi en 2 passes minimum.
- [ ] Zéro emoji dans `pitare/ui/*.py` (grep `\\U0001F` = 0 hit hors commentaires).
- [ ] Exe rebuildé dans `dist/` + zip.
