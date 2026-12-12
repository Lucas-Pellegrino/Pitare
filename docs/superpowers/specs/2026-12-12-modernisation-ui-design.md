# 2026-12-12 — Modernisation drastique de l'UI : démarche complète (spec)

Demande : rechercher les bonnes pratiques UI desktop 2025-2026, les traduire pour Pitare,
proposer une démarche de modernisation complète. **Aucune implémentation avant validation.**

## 1. Recherches effectuées (sources, juin 2025 → 2026)

- **Matériaux translucides** : Windows 11 Fluent = Mica (opaque teinté wallpaper, coût nul,
  pour les fonds d'app) vs Acrylic (translucide + blur, pour UI transitoire : menus, palettes,
  toasts) — `DwmSetWindowAttribute` DWMWA_SYSTEMBACKDROP_TYPE (38) : 2=Mica, 3=Acrylic,
  faisable en PySide6 via ctypes. Apple 2025 = « Liquid Glass » (matériau translucide flottant).
  Côté Qt : pas de blur natif in-app ; la méthode sûre = fenêtre Mica + fonds de widgets en
  rgba (le Mica transparaît à travers) — **éviter QGraphicsBlurEffect sur enfants positionnés
  manuellement** (bug connu : jamais peint sur plateforme réelle, cf. fix volet filtres 6fa0e2f).
- **Dark mode** : jamais de noir pur (halation) ; base gris foncé élevé (#0f172a–#121212),
  élévation par surfaces **plus claires** (pas par ombres), bordures 1px rgba 5–10 %,
  accent désaturé en dark, texte blanc cassé. WCAG 2.2 AA (obligatoire UE depuis juin 2025,
  European Accessibility Act). WCAG 2.2 : 2.4.11 Focus Not Obscured (AA), 2.4.13 Focus
  Appearance (AAA, contraste 3:1, périmètre 2px).
- **Couleur** : OKLCH (espace perceptuellement uniforme, W3C Design Tokens v1 stable oct. 2025)
  pour les échelles tonales ; tokens sémantiques en 3 niveaux (primitives → sémantique →
  composant) ; hover/active dérivés automatiquement de la base.
- **Typographie** : Segoe UI Variable (font système Win11, axes wght + opsz auto) ; échelle
  canonique tokenisée ; SF Pro / Dynamic Type côté Apple.
- **Motion** : micro-interactions 150–300 ms, ease-out à l'entrée / ease-in à la sortie,
  popovers en scale(0.96)+opacity 220 ms in / 160 ms out ; toasts 4–6 s (8–10 s avec action),
  barre de progression + pause au survol/focus ; **respecter prefers-reduced-motion** ;
  skeletons shimmer 1,5–2 s. (QSS ne gère que la durée, pas l'easing → easing en code via
  QPropertyAnimation pour les apparitions, QSS pour les hovers couleur.)
- **Navigation** : sidebar collapsible en rail d'icônes 60–65 px **persistant** (pas caché),
  tooltips, raccourci clavier, état persisté — déjà en place chez nous (RAIL_W=64, tooltips).
- **Command palette** : standard 2026 (Linear/Raycast/VSCode) — déjà en place (Ctrl+K).
- **Apps média** : fond sombre, hero en haut, « Continuer à regarder » en premier,
  4–5 destinations max, posters 2:3, hover carte = lift + ombre, skeletons shimmer.
- **Élévation** : 3–4 niveaux max, ombres **layered** (serrée + douce), jamais neumorphisme ;
  en dark : surface + claire + highlight de bord supérieur ; combiner couleur + bordure
  (malvoyants).
- **Icônes** : un seul poids de trait (1,5–2 px sur grille 24), caps/joins arrondis,
  taille optique alignée (Segoe Fluent Icons / SF Symbols).
- **Settings** : plein écran scrollable, largeur max ~1000–1100 px, sections groupées avec
  titres BodyStrong, libellés en clair, **champ de recherche** quand beaucoup d'options.
- **États vides** : illustration + explication + CTA principal, whitespace généreux.

## 2. État actuel de Pitare (audit) → cible

| Domaine | Aujourd'hui | Cible 2026 |
|---|---|---|
| Tokens | v3.1 hex (gris 50→950, accent indigo), échelle 4px, 5 niveaux d'élévation | v4 : échelles OKLCH, tokens sémantiques 3 niveaux, `MOTION` (durées/easings), élévation 4 niveaux + highlight bord haut en dark, accent désaturé auto en dark |
| Fenêtre | coins arrondis DWM ✓, Mica dispo mais off (fond opaque) | Mica ON par défaut sur Win11 (fond fenêtre translucide + surfaces rgba), fallback opaque propre hors Win11 |
| Fonds de panneaux | opaques | rgba translucides (Mica visible à travers) pour sidebar/topbar/drawer/menus/palette/toasts |
| Police | "Segoe UI" statique | "Segoe UI Variable" en tête de pile + fallback |
| Motion | transitions QSS 150 ms uniformes | durées tokenisées ; apparitions drawer/palette/toasts en fade+scale (QPropertyAnimation) ; **setting réduire les animations** |
| Cartes | hover = bordure accent | hover = bordure accent + surface éclaircie (+ lift léger si sûr) |
| Toasts | pause au survol ✓ | + barre de progression fine qui se déplete |
| Skeletons | shimmer ✓ | garder, cycle 1,5–2 s, off si reduced motion |
| Sidebar | rail 64 px + tooltips ✓ | + raccourci Ctrl+B documenté |
| Settings | sections groupées, pas de recherche, pleine largeur | + recherche filtrage + largeur max ~1080 centrée |
| Palette de commandes | Ctrl+K ✓ | + actions récentes |
| Focus/a11y | focus 2px accent ✓, contrastes testés ✓ | + vérif 2.4.11 (aucun élément focus caché par barre sticky), cibles ≥ 24 px |
| Icônes | SVG custom | audit poids de trait uniforme 1,5–2 px, caps arrondis |

## 3. Approches proposées — **choix utilisateur : C (Maximal, validé le 2026-12-12)**

- **A — « Fluent 2026 »** : tokens v4 + Mica par défaut + fonds rgba des
  panneaux + motion tokenisée + polish composants. Sans titlebar custom frameless.
- **B — « Tokens + motion » conservateur** : tokens v4 + motion + hovers, sans matériaux
  translucides. Risque faible, impact moindre.
- **C — « Maximal » ✅ VALIDÉ** : A + fenêtre frameless custom (titlebar avec zone drag
  HTCAPTION, boutons min/max/close stylés, resize natif via WM_NCHITTEST, coins DWM,
  snap layouts). Risque élevé mais géré : hit-test factorisé en fonction pure testée,
  frameless uniquement sur win32, fallback barre native ailleurs.

## 4. Démarche proposée (phases, chacune avec porte de vérification)

Chaque phase : branche dédiée, tests design-tokens + suite UI chunkés verts, captures
`docs/screenshots` régénérées et commitées, `rebuild_all.py` RC=0, commit par phase.

1. **Fondations (tokens v4)** : OKLCH pour les dérivés d'accent (hover/soft/text, désaturation
   auto en dark), `MOTION` (fast 120 / base 180 / slow 260 ms + ease-out/ease-in), élévation
   4 niveaux + highlight bord haut, police « Segoe UI Variable », bg dark légèrement relevé.
   Gate : `tests/test_design_tokens.py` verts (contrastes recalculés, y compris composite
   sur fond Mica simulé), captures.
2. **Matériaux** : Mica ON par défaut Win11 (dwm.py déjà prêt : `win11_mica`), fenêtre
   translucide + `QWidget#...` surfaces en rgba (sidebar, topbar, drawer, menus, palette,
   toasts, dialogues) ; **pas de QGraphicsBlurEffect** sur enfants positionnés manuellement.
   Gate : smoke réel (l'exe tourne, daemon live), captures offscreen (Mica no-op offscreen,
   documenté), contrastes OK sur composite.
3. **Motion** : apparitions drawer/palette/toasts/dialogues en fade+scale via
   QPropertyAnimation (220/160 ms) ; setting « Réduire les animations » (QSS transition none
   + skip animations) ; toast = barre de progression + pause survol (déjà) .
4. **Composants** : hover cartes (bordure + surface + lift si validé), settings recherche +
   max-width, palette actions récentes, audit icônes (stroke uniforme), focus 2.4.11.
5. **Vérification globale** : suite complète 6 groupes, 30 captures, rebuild_all, revue design
   (skills better-interface/better-ui) sur captures finales.

## 5. Risques & garde-fous

- Mica + fond translucide : contraste texte dépend du wallpaper → scrim sous le texte du hero
  (déjà) et tests de contraste sur composite rgba ; Mica reste OFF hors Win11 et en offscreen.
- Leçon 6fa0e2f : jamais de QGraphicsEffect sur un enfant positionné hors layout.
- QSS ne fait pas l'easing : easing uniquement en code (QPropertyAnimation).
- i18n fr+en pour tout nouveau texte ; parité testée.
- Ne jamais modifier `vendor/elementum/` ; daemon pullé de la CI.

## 6. Non-buts (YAGNI)

Pas de thème clair « glass » agressif ; pas d'animations de page entières ; pas de blur
QGraphicsBlurEffect sur enfants positionnés manuellement (bug 6fa0e2f). La titlebar custom
frameless fait partie du périmètre (choix C) mais **uniquement sur win32** — barre native
sur macOS/Linux et en test offscreen.
