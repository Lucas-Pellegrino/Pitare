# STEPUP-UI — Recommandations pour un vrai step up visuel de Pitare

Date : 2026-12-11. Méthode : audit des 22 captures (`docs/screenshots/`) + recherche web
de références reconnues (déc. 2025 → 2026) : Stremio, Plex, Netflix, Apple TV, Infuse,
Jellyfin 10.10, Spotify/Apple Music, Linear, Raycast, VS Code, Discord, Windows 11 Fluent,
Material Design 3. Diagnostic ancré dans le code (`main_window.py`, `search_tab.py`,
`media_detail_page.py`, `sidebar.py`, `toasts.py`, `theme.py`).

## 1. Références retenues et ce qu'elles font bien

| Référence | Ce qui marche (constaté) | À reprendre chez Pitare |
|---|---|---|
| **Stremio** (Board) | Home = « Continue Watching » puis **rows horizontales** par catalogue ; page détail avec **liste de streams filtrable/triable** (résolution, seeds, taille, langue) | On a déjà les carrousels ; ajouter le tri/filtres rapides sur la table des streams de la fiche |
| **Netflix** | **Hero backdrop plein écran + scrim dégradé** (linear-gradient, pas de flou) carrying titre/meta/CTA ; rows horizontales ; hover preview prepared frames | Hero backdrop réel sur la fiche détail (on a le backdrop TMDB en extra, juste un placeholder aujourd'hui) |
| **Plex** (home 2025) | Continue Watching scannable, hubs, détail riche (cast, genres, note) | Home avec hero « Reprendre » en grand ; fiche plus dense |
| **Infuse** (Apple TV) | « Premium » = **densité d'info bien hiérarchisée** (métadonnées TMDB/TVDB auto : poster, synopsis, cast, ratings) | Enrichir la fiche : cast, genres, durée, note, saisons en carrousel |
| **Spotify / Apple Music** | **Recherche live as-you-type** (debounce ~300 ms) + état « aucun résultat » avec **suggestions** | Notre recherche globale ne se lance que sur Entrée (`returnPressed`, `main_window.py:128`) |
| **Linear / Raycast** | **Command palette Ctrl+K** : overlay centré, résultats live, clavier-first, actions rapides | Nouveau : palette flottante avec actions (reprendre, naviguer, réglages) |
| **VS Code / Discord** | Sidebar **collapsible en rail d'icônes** (56–72 px) + tooltips, choix persisté ; **badges compteurs** | Notre sidebar est fixe à 200 px, sans badges |
| **Windows 11 Fluent** | Coins arrondis natifs (`DWMWA_WINDOW_CORNER_PREFERENCE`), **Mica sur la title bar**, ombre native, search centrée dans la title bar | Appliquer le chrome natif Win11 à notre fenêtre |
| **Material 3** | Snackbar = toast **avec action** ; **pause de l'auto-dismiss au survol** ; jamais d'action obligatoire dans un toast qui expire | On a le toast avec action (fait) ; ajouter la pause au survol |
| **Guidelines micro-interactions 2026** | Transitions **150–300 ms** pour la réactivité perçue ; animations subtiles, `prefers-reduced-motion` respecté | Nos switches de vue sont brutaux (`stack.setCurrentIndex` sans animation) ; collapse de section instantané |
| **Skeletons (Facebook/LinkedIn/Netflix)** | Shimmer sur des blocs **à la forme du contenu** pendant le chargement, 1.2–1.5 s, couleurs proches du fond | Nos grilles montrent des placeholders statiques en chargement |

## 2. Diagnostic Pitare aujourd'hui

**Déjà bien** (à garder) : carrousels repliables, toasts avec action cliquable, badges « vu »,
barre de progression sur les cartes, focus clavier visible, contrastes WCAG testés,
états vide/erreur conçus, mini-lecteur complet, i18n FR/EN propre (mojibake réparé).

**Écarts qui coûtent le « premium feel »** :
1. Recherche globale = Entrée uniquement, pas de live search.
2. Fiche détail : bannière placeholder sans vrai backdrop + scrim ; switch de vue brutal.
3. Pas de command palette clavier (Ctrl+F existe mais focus champ seul).
4. Sidebar fixe 200 px, pas de rail, pas de badges.
5. Pas de skeletons en chargement ; pas de transitions de navigation.
6. Toasts : auto-dismiss fixe sans pause au survol.
7. Pas de chrome natif Windows 11 (coins arrondis, Mica).

## 3. Recommandations (priorisées)

### Lot 1 — P0 : le step up ressenti immédiatement (1–2 semaines)

| # | Recommandation | Référence | Où | Effort | Vérif |
|---|---|---|---|---|---|
| R1 | **Recherche live as-you-type** : `textChanged` + debounce 300 ms sur la barre globale ; état « aucun résultat » = suggestions (chips home existantes) | Spotify/Apple Music | `main_window.py:128`, `search_tab.py` | S | capture 02, test debounce |
| R2 | **Command palette Ctrl+K** : overlay centré type Raycast — recherche globale + actions rapides (Reprendre la lecture, Aller à Films/Séries/Anime/Téléchargements/Bibliothèque/Paramètres, Vider la file) ; flèches + Entrée, Échap ferme | Linear/Raycast | nouveau `pitare/ui/command_palette.py` | M | nouvelle capture + tests clavier |
| R3 | **Hero backdrop fiche détail** : backdrop TMDB plein largeur en haut, **scrim linear-gradient** (opaque en bas → transparent), titre + année + genres + note + CTA « Lire » par-dessus ; fallback propre (dégradé uni) si pas de backdrop | Netflix/Plex | `media_detail_page.py` (`show_media`, loader `banner:`) | M | captures 03 / 07b |
| R4 | **Transitions de navigation 150–250 ms** : fade/slide entre les vues du `QStackedWidget`, **collapse animé** des sections (QPropertyAnimation sur la hauteur), hover scale 1.02 + ombre sur les cartes | guidelines micro-interactions 2026 | `main_window.py` (stack), `section.py`, `theme.py` | M | captures animées (séquence) |
| R5 | **Micro-interactions** : hover ligne de liste = `surface_2`, boutons : état pressed, focus déjà OK | Material/Fluent | `theme.py` | S | `test_design_tokens` reste vert |

### Lot 2 — P1 : richesse des pages (2–3 semaines)

| # | Recommandation | Référence | Où | Effort |
|---|---|---|---|---|
| R6 | **Home : hero « Reprendre » pleine largeur** avec backdrop + progress + bouton Reprendre, au-dessus des chips (la liste « Reprendre » reste en dessous) | Netflix Continue Watching / Stremio Board | `search_tab._build_home` | M |
| R7 | **Fiche détail « premium »** : cast, genres, durée, note agrégée, synopsis, saisons en carrousel, état bibliothèque (favori/suivi/dernier épisode vu) | Infuse/Plex | `media_detail_page.py` | M |
| R8 | **Streams : tri en un clic + chips rapides** (toutes qualités / 1080p+ / 4K, seeders > 10, taille) + badge « cached » si dispo | Stremio / AIOStreams | `media_detail_page._render_streams_table` | S |
| R9 | **Skeletons shimmer** sur les grilles en chargement (blocs à la forme carte 2:3, shimmer 1.4 s, couleur proche du fond, `prefers-reduced-motion` → pas d'anim) | Facebook/Netflix | `thumbnails.py` + grilles | M |
| R10 | **Toasts : pause de l'auto-dismiss au survol/focus** ; les toasts avec action ne disparaissent pas seuls (Material 3) | Material 3 | `toasts.py` | S |

### Lot 3 — P2 : polish natif Windows (2 semaines, risque build à valider)

| # | Recommandation | Référence | Où | Effort |
|---|---|---|---|---|
| R11 | **Chrome Windows 11** : coins arrondis natifs (`DwmSetWindowAttribute` `DWMWA_WINDOW_CORNER_PREFERENCE`), **Mica subtil** sur top bar/sidebar via DWM, ombre fenêtre native | Windows 11 Fluent | nouveau `pitare/ui/dwm.py` + `main_window.py` | M |
| R12 | **Sidebar collapsible en rail d'icônes** (56–72 px) avec tooltips, choix persisté dans settings | VS Code activity bar / Discord | `sidebar.py`, `config.py` | M |
| R13 | **Badges compteurs** sur la sidebar : « En cours » (nb), « Téléchargements » (actifs) | Discord | `sidebar.py` + refresh depuis `main_window` | S |
| R14 | **Hover preview carte** version cheap : fondu poster → backdrop (déjà en cache) au lieu de vidéo | Netflix hover preview | `thumbnails.py` + grilles | M |

## 4. Roadmap proposée

1. **Lot 1 (P0)** d'abord : c'est ce qui change le ressenti au quotidien (recherche live, palette, hero, transitions). Tests + captures à chaque point, commit par point.
2. **Lot 2 (P1)** ensuite : richesse des pages (home hero, fiche premium, streams, skeletons, toasts).
3. **Lot 3 (P2)** en dernier : chrome natif Win11 à valider dans le build PyInstaller avant merge (risque de rendu selon la version de Windows).

Hors scope volontaire : preview vidéo au hover (coût réseau/CPU), social (AniList/Tract compte), mode TV poussé.
