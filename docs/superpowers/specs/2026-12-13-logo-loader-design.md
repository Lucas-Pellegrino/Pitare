# Spec — Logo vectoriel embarqué + Loader global (2026-12-13)

## Contexte
L'app affiche un simple `QLabel("P")` dans la titlebar (`pitare/ui/titlebar.py:89`) et une
pastille "P" dessinée à la main dans le splash (`pitare/ui/splash.py`). Le seul indicateur de
chargement animé est `Spinner` (`pitare/ui/spinner.py`), utilisé une seule fois (overlay busy,
`pitare/ui/main_window.py:310`). La couleur d'accent est réglable (`settings.accent_color`,
colorpicker dans `settings_view.py`) mais le logo ne la suit pas.

Objectif : un vrai logo vectoriel (mark "P + play" en dégradé d'accent, SVG) affiché partout
(titlebar, splash, à terme à propos), recoloré live quand l'accent change, et un loader animé
unique (arc + traînée conique) qui remplace tous les spinners.

Approche retenue : **A** (SVG embarqué rendu via QSvgRenderer + Loader QPainter unifié),
approuvée le 2026-12-13. Le splash reste un `QSplashScreen` statique avec le logo en pixmap
(pas de fenêtre custom animée).

## Assets & packaging
- `git mv` les 3 SVG de la racine du repo vers `assets/logo/` :
  `pitare-mark.svg`, `pitare-mark-mono.svg`, `pitare-lockup.svg`.
- `scripts/export_logo_assets.py` (PySide6, lancé avec `py -3.12`) :
  - PNG transparents `assets/logo/png/pitare-mark_{16,20,24,32,48,64,96,128,256}px[@2x].png`
    rendus par QSvgRenderer dans un QImage ARGB32 premultiplied avec
    `renderer.render(painter, QRectF(0, 0, px, px))` (targetRect explicite : le mark remplit
    le carré même si le viewBox n'est pas carré) ;
  - `assets/logo/pitare.ico` multi-résolutions (16, 32, 48, 64, 128, 256) écrit **à la main**
    (header ICONDIR + entrées + données PNG embarquées — Qt 6 / Windows 11 les lisent) :
    Pillow n'est pas installé et ne doit pas devenir une dépendance.
- `pitare.spec` : `datas` += les SVG de `assets/logo/` (liste explicite ou glob) vers
  `assets/logo`, pour qu'ils soient extraits dans `sys._MEIPASS`.
- Runtime : lecture du SVG via `pitare/resources.py` (`bundled_resource`) avec fallback
  mode source vers `<repo>/assets/logo/...` (helper `logo_svg_path()` dans `logo.py`).
- Dans l'UI on utilise **le SVG** (net en HiDPI, recolorable) ; les PNG servent à l'ICO, la
  taskbar et les previews — pas au rendu in-app.

## Module `pitare/ui/logo.py`
API figée :

```python
def logo_svg(accent: str, accent_light: str | None = None) -> str
    # lit assets/logo/pitare-mark.svg, injecte l'accent (currentColor / stops du dégradé),
    # accent_light par défaut dérivé de accent via _shade/_mix de tokens.py ; cache par couleur.

def logo_pixmap(size: int, accent: str, dpr: float = 1.0) -> QPixmap
    # QSvgRenderer sur le SVG tinté -> QPixmap(size*dpr) avec setDevicePixelRatio(dpr).

class LogoWidget(QWidget):
    def __init__(self, size: int = 24, accent: str = ACCENT[600],
                 with_wordmark: bool = False, parent=None)
    def set_accent(self, hex_color: str) -> None   # re-rend le logo
    # with_wordmark=True : mark + QLabel(tr("app.title")), police Segoe UI Variable Bold,
    # letter-spacing via QFont.setLetterSpacing (le QSS ne supporte pas letter-spacing).

class Loader(QWidget):
    # Remplace Spinner, API identique (drop-in) :
    def __init__(self, size: int = 36, color: str = ACCENT[400],
                 thickness: float = 3.0, parent=None)
    def set_color(self, hex_color: str) -> None
```

`Loader` : arc de 270° tournant (QTimer 16 ms, angle += 6) avec traînée lumineuse
(`QConicalGradient`, couleur accent → transparent) sur anneau de fond `surface_2`,
`RoundCap`, antialiasing. **HiDPI** : le backing store Qt gère déjà le dpr pour un widget.
**reduce_motion / offscreen** : si `motion.animations_enabled()` est False, aucun QTimer n'est
lancé et le paintEvent dessine un arc statique (angle fixe) — tests et captures déterministes.
Le timer démarre au premier `showEvent` et s'arrête au `hideEvent` (le Spinner actuel
laissait tourner un timer sur un overlay caché).

## Intégrations
- `titlebar.py:89` : `QLabel("P")` -> `LogoWidget(size=20, accent=...)` ; re-rendu via
  `set_accent()` là où les icônes sont déjà rafraîchies (`_icon_color`).
- `splash.py::_splash_pixmap(accent)` : la pastille QPainter "P" est remplacée par
  `logo_pixmap(68, accent, dpr=<dpr écran>)` ; `QSplashScreen` + `showMessage` inchangés.
- `main_window.py:310` : `Spinner(...)` -> `Loader(...)` (unique usage = remplacement
  global). `pitare/ui/spinner.py` est **supprimé** (0 usage restant, 0 test).
- `main_window.py::_apply_settings()` (ligne 1181) : en plus du stylesheet existant, propage
  `settings.accent_color` au Loader (`set_color(tokens(...)['accent_text'])`) et au logo de la
  titlebar (`set_accent(...)`).

## Data flow couleur d'accent
`settings.accent_color` -> signal `settings_applied` -> `MainWindow._apply_settings()` ->
stylesheet (existant) + `Loader.set_color` + `LogoWidget.set_accent`. Point unique, pas de
nouveau signal.

## Tests & captures
- `tests/test_logo.py` :
  - `logo_svg("#12AB34")` contient `#12AB34` (et l'`accent_light` dérivé) ;
  - `logo_pixmap(24, accent, dpr=2)` : largeur 48, `devicePixelRatio() == 2`, non null ;
  - Loader en offscreen : timer inactif, `paintEvent` ne plante pas (arc statique) ;
  - `set_color` / `set_accent` mettent à jour la couleur et re-rendent ;
  - la titlebar contient un `LogoWidget` ;
  - assets présents : `logo_svg_path()` résout, `assets/logo/pitare.ico` et le PNG
    `256px@2x` existent ;
  - `import pitare.ui.spinner` lève `ImportError` (module supprimé).
- `tests/test_design_tokens.py` inchangé, toujours vert. i18n : aucune clé nouvelle
  (`app.title` existe déjà, fr + en).
- Captures : `QT_QPA_PLATFORM=offscreen ... py -3.12 scripts/capture_screenshots.py` régénère
  les vues titlebar / splash / busy overlay avec logo + Loader ; PNG commités dans
  `docs/screenshots/`.
- Rebuild exe local (`py -3.12 scripts/rebuild_all.py`) : TOUT EST VERT.

## Hors scope
Skeletons shimmer (pas des spinners), icône `loader` d'`icons.py` laissée telle quelle, fenêtre
de splash custom animée, thème clair (supprimé), assets animés (gif/apng), aucun asset tiers
non libre de droits (GPL v3).

## Critères d'acceptation
1. Tests verts (lancés en background chunkés, logs dans `C:\Users\hz230\.vibe\tmp\`).
2. Captures offscreen commitées montrant le logo dans la titlebar et le splash, et le Loader
   dans le busy overlay.
3. Changement d'accent dans les réglages -> logo titlebar + Loader recolorés (test + vérif).
4. Exe rebuildé TOUT EST VERT, logo embarqué résolu depuis `sys._MEIPASS`.
