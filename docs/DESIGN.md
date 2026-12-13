# Pitare — Design System

## Principes
1. **Contraste d'abord** (WCAG AA) : texte principal ≥ 4.5:1 sur fond, muted ≥ 4.5:1, non-texte ≥ 3:1
2. **Grille 4px** : tous les espacements/paddings/marges sont des multiples de 4
   (échelle `SPACING_SCALE` / constantes `SPACE` dans `pitare/ui/tokens.py`) — plus de valeur magique hors grille
3. **Hiérarchie stricte** : 1 titre de page (24px/700) / labels de section en capitales 12px / corps 13px
4. **Surfaces en couches** : fond < sidebar < surface < surface surélevée, séparées par la lumière (pas seulement des bordures)
5. **Un accent, utilisé avec parcimonie** : CTA primaire, sélection, focus — jamais ailleurs
6. **États explicites** : chaque vue a un état vide, chargement et erreur conçus, pas un écran blanc ; chaque contrôle interactif a hover + focus + checked/disabled visibles (WCAG 2.4.7)

## Palette (dark, seul thème depuis 2026-12-13 — `tokens.py` DARK_TOKENS ; le thème clair est supprimé)
| Token | Valeur | Usage |
|---|---|---|
| bg | #0A0C10 (gray-950) | fond fenêtre (stop bas du dégradé) |
| win_grad_top | gray-900 teinté à 14 % avec l'accent (ex. indigo → #171834) | stop HAUT du dégradé de fond fenêtre |
| win_grad_bottom | #0A0C10 (gray-950) | stop BAS du dégradé de fond fenêtre |

**Fond fenêtre = dégradé linéaire vertical** (`qlineargradient` haut→bas dans le QSS `QMainWindow`, peint aussi par `MainWindow.paintEvent` — visible en Mica car le QSS ne peint pas une top-level translucide). Alpha des stops : **0.92 si Mica actif** (8 % de transparence, matériau DWM visible), 1.0 sinon — **jamais 0** (click-through DWM des fenêtres `WS_EX_LAYERED`). La teinte du haut suit la couleur d'accent choisie dans les paramètres.
| bg_rail | #0E1117 (gray-900) | sidebar / mini-lecteur |
| surface | #1A2030 (gray-800) | panneaux, tableaux |
| surface_2 | #232B3D (gray-700) | survol, cartes au repos |
| input | #232B3D (gray-700) | champs |
| border | rgba(255,255,255,0.07) | séparateurs |
| text | #F7F9FC (gray-50) | texte principal |
| muted | #98A3B8 (gray-300) | texte secondaire |
| faint | #7C88A1 (gray-400) | placeholders |
| accent | #4F46E5 (indigo-600, configurable) | CTA, sélection, focus |
| accent_text | #818CF8 (indigo-400) | texte accent sur fond sombre |
| danger | #DC2626 | stop, supprimer |
| ok | #34D399 | daemon en ligne |
| warn | #FBBF24 | avertissements |

Règle : aucun hex en dur dans les vues — tout passe par `tokens(theme)` / `GRAY_*` / `ACCENT`.

## Typographie
- Famille : police système (Segoe UI / DejaVu Sans)
- Échelle (`TYPE` dans tokens.py) : 12 caption/capitales, 13 corps, 14 sous-titre, 16 méta, 18 section, 24 titre page, 30 hero
- Poids : 400 corps, 600 navigation/boutons/chips, 700 titres, 800 logo
- Les tailles de police des widgets viennent du QSS (objectNames), jamais d'un `setStyleSheet` inline dans les vues

## Rayons
- sm 6 (inputs, chips), md 10 (listes, panneaux), lg 14 (cartes), xl 18 (dialogues)
- Règle d'imbrication : rayon externe = rayon interne + padding + bordure

## Composants
- **Sidebar** (224 px dépliée, rail 64 px) : identité (logo + nom) dans la **titlebar uniquement** ; recherche en haut (plein large, icône seule en rail), nav en pilules transparentes (pas de panneau, item actif = pilule accent soft **sans barre gauche**), pied de page = pastille daemon (point coloré en rail) + bouton replier plein large centré
- **Top bar** : supprimée — recherche + état daemon vivent dans la sidebar (le contenu gagne ~60 px de hauteur)
- **Carte média** (partout : catalogue, anime, recherche, bibliothèque, fiche détail) : poster 2:3 **plein cadre (rayon 0)**, overlay dégradé en bas avec titre peint SUR l'image, chip qualité + badge année en haut à droite, badges vu/bibliothèque. **Hover = overlay qui remonte à 30 % + ligne meta** « ★ note · année · 2 genres max » (anime : « N ép. · format ») au-dessus du titre + bordure accent (QSS) — pattern Jellyfin/Overseerr en grille, **pas de scale** (reflow). `compose_card(..., radius=0, hover=True, meta=card_meta(r))`, hover géré par `CarouselList.set_card_icon_fn` ; en recherche, le backdrop préchargé remplace le poster au hover (R14)
- **Ligne de résultat** : vignette 56x32 + titre + source, colonnes qualité/taille/seeders alignées droite, hauteur 44
- **Panneau détails** (360px) : poster 2:3, titre, chips méta, synopsis, actions empilées (Lecture pleine largeur, secondaires en ligne)
- **Hero fiche détail** : rangée du haut **pleine largeur collée à gauche** (bouton retour + fil d'Ariane, badge bibliothèque à droite) ; en dessous, poster 120×180 en colonne dédiée (stretch sous le poster → **haut du poster = haut du titre**) + bloc texte (titre, meta « Série · ★ 8.6 », chips tags **sans la note** — elle est déjà en meta, synopsis entier, casting en **badges** « Avec : » + chip/acteur lien `person:<id>`, actions). Le placeholder du poster est généré à la taille fixe 120×180 (jamais la taille courante du widget) pour ne pas polluer le `sizeHint` du QLabel dans le layout
- **Mini-lecteur** : 3 zones — média (vignette+titre), contrôles+progression avec temps, volume
- **États** : vide = icône 48px + titre + indice + CTA ; chargement = skeletons gris pulsés ; erreur = bandeau + bouton Réessayer

## Modernisation 2026 (v4)
- **Tokens v4** : OKLCH pour les dérivés d'accent custom, `MOTION` (durées d'anim), `surface_highlight` (bord haut des panneaux surélevés), police « Segoe UI Variable » en tête de pile. Voir `pitare/ui/tokens.py`.
- **Fenêtre** : frameless + titlebar custom sur win32 (`pitare/ui/titlebar.py`, hit-test `WM_NCHITTEST` pur + testé) ; coins arrondis DWM ; **Mica** (`win11_mica`) = fond translucide + surfaces rgba, `DWMWA_USE_IMMERSIVE_DARK_MODE` en dark. Jamais actif offscreen/hors win32.
- **Motion** : `pitare/ui/motion.py` — animations coupées si `reduce_motion` ou offscreen ; slides en `geometry` uniquement (pas de `QGraphicsEffect` sur enfant positionné hors layout) ; toasts = fade + barre de progression.
- **Composants 2026** : recherche dans les paramètres (max-width 1080), actions récentes de la palette, hover carte = bordure + surface, icônes stroke 1.8 uniforme.

## Vues couvertes
Recherche, résultats, catalogue, détails, téléchargements, historique, mini-lecteur, paramètres, providers, sélecteur d'épisodes, thème clair, mode TV, titlebar custom Win11.
