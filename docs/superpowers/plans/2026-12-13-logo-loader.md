# Logo vectoriel embarqué + Loader global — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Remplacer le `QLabel("P")` de la titlebar et la pastille dessinée du splash par le vrai logo SVG embarqué (`assets/logo/pitare-mark.svg`, recoloré selon `settings.accent_color` au runtime), et remplacer l'unique `Spinner` par un `Loader` animé global (arc 270° + traînée conique), avec tests, captures et rebuild exe.

**Architecture:** Nouveau module `pitare/ui/logo.py` : `logo_svg()` lit le SVG embarqué et remplace les stops du dégradé (`#8B5CF6` → accent, `#38BDF8` → accent éclairci via `_shade`), `logo_pixmap()` rend via `QSvgRenderer` dans un `QPixmap(size×dpr)`, `LogoWidget` affiche le logo (titlebar/splash), `Loader` remplace `Spinner` (API identique, drop-in). Assets PNG/ICO générés par `scripts/export_logo_assets.py` (PySide6 seul, ICO écrit à la main). Le SVG est embarqué via `pitare.spec` `datas` et résolu par `logo_svg_path()` (`bundled_resource` + fallback racine du repo). Propagation de l'accent via `MainWindow._apply_settings()` / `_propagate_theme()`.

**Tech Stack:** Python 3.12 (`py -3.12`, jamais `python3`), PySide6 ≥ 6.5 (Qt 6 — `QSvgRenderer` supporte SVG 1.1/Tiny 1.2), pytest en offscreen (`QT_QPA_PLATFORM=offscreen`), PyInstaller onefile (`pitare.spec`). Fichiers repo en CRLF (le warning « LF will be replaced by CRLF » est bénin). Gros fichiers écrits via write_file (heredoc bash limité ~10-16k). **Tests, captures et rebuild UNIQUEMENT en background** : `nohup ... > /c/Users/hz230/.vibe/tmp/<nom>.log 2>&1 & disown`, puis lire le log — verdict attendu « N passed » / « TOUT EST VERT ». Ne jamais tuer de process python globalement (tuer par PID).

**Spec de référence :** `docs/superpowers/specs/2026-12-13-logo-loader-design.md` (commit `7916d4e`, approuvée).

## File map

- Move: `pitare-mark.svg`, `pitare-mark-mono.svg`, `pitare-lockup.svg` (racine) → `assets/logo/`
- Create: `scripts/export_logo_assets.py`, `pitare/ui/logo.py`, `tests/test_logo.py`
- Generate + commit: `assets/logo/png/pitare-mark_*px*.png`, `assets/logo/pitare.ico`, `docs/screenshots/*.png`
- Modify: `pitare/ui/titlebar.py`, `pitare/ui/splash.py`, `pitare/ui/main_window.py`, `pitare.spec`, `tests/test_ui_titlebar.py`, `scripts/capture_screenshots.py`, `CHANGELOG.md`
- Delete: `pitare/ui/spinner.py`

Conventions de test UI (pattern existant `tests/test_ui_titlebar.py`) : fixture module `app` avec `os.environ["QT_QPA_PLATFORM"] = "offscreen"`, `QApplication.instance() or QApplication([])`.

---

### Task 1: Assets — déplacer les SVG racine, script d'export, génération PNG + ICO

**Files:**
- Move: `pitare-mark.svg`, `pitare-mark-mono.svg`, `pitare-lockup.svg` → `assets/logo/`
- Create: `scripts/export_logo_assets.py`
- Generate: `assets/logo/png/*.png`, `assets/logo/pitare.ico`

- [ ] **Step 1: Déplacer les SVG**

```bash
cd /c/Users/hz230/dev/Pitare && mkdir -p assets/logo && git mv pitare-mark.svg pitare-mark-mono.svg pitare-lockup.svg assets/logo/ && ls assets/logo/
```

Expected: les 3 SVG listés dans `assets/logo/`.

- [ ] **Step 2: Créer `scripts/export_logo_assets.py`** (code complet, PySide6 uniquement — Pillow n'est PAS installé et ne doit pas le devenir ; le `.ico` est écrit à la main avec des PNG embarqués, lisibles par Qt 6 et Windows 11) :

```python
"""Genere les assets raster du logo Pitare a partir des SVG d'assets/logo/.

Lancer depuis n'importe où : py -3.12 scripts/export_logo_assets.py
- PNG transparents @1x/@2x (16..256 px) dans assets/logo/png/
- pitare.ico multi-resolutions (16..256, PNG embarques, ecrit a la main)
PySide6 seul, aucune autre dependance.
"""
from __future__ import annotations

import os
import struct
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QBuffer, QIODevice, QRectF, QSize, Qt
from PySide6.QtGui import QImage, QPainter
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import QApplication

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LOGO_DIR = os.path.join(ROOT, "assets", "logo")
SIZES = [16, 20, 24, 32, 48, 64, 96, 128, 256]


def render_png(svg_path: str, px: int) -> bytes:
    """Rend le SVG dans un carre px x px (targetRect explicite : le mark remplit
    tout le carre meme si le rendu preserve sinon le ratio du viewBox)."""
    renderer = QSvgRenderer(svg_path)
    img = QImage(QSize(px, px), QImage.Format.Format_ARGB32_Premultiplied)
    img.fill(Qt.GlobalColor.transparent)
    p = QPainter(img)
    renderer.render(p, QRectF(0, 0, px, px))
    p.end()
    buf = QBuffer()
    buf.open(QIODevice.OpenModeFlag.ReadWrite)
    img.save(buf, "PNG")
    return bytes(buf.data())


def write_ico(ico_path: str, pngs: dict[int, bytes]) -> None:
    """ICO avec PNG embarques (Qt6 / Win11 les lisent, notamment le 256 px)."""
    sizes = sorted(pngs)
    header = struct.pack("<HHH", 0, 1, len(sizes))
    offset = 6 + 16 * len(sizes)
    entries = b""
    data = b""
    for size in sizes:
        png = pngs[size]
        w = 0 if size >= 256 else size  # 0 signifie 256 dans une ICONDIRENTRY
        entries += struct.pack("<BBBBHHII", w, w, 0, 0, 1, 32, len(png), offset)
        data += png
        offset += len(png)
    with open(ico_path, "wb") as f:
        f.write(header + entries + data)


def main() -> int:
    QApplication.instance() or QApplication([])
    png_dir = os.path.join(LOGO_DIR, "png")
    os.makedirs(png_dir, exist_ok=True)
    mark = os.path.join(LOGO_DIR, "pitare-mark.svg")
    pngs: dict[int, bytes] = {}
    for size in SIZES:
        for scale in (1, 2):
            px = size * scale
            png = render_png(mark, px)
            suffix = "" if scale == 1 else "@2x"
            rel = os.path.join("assets", "logo", "png", f"pitare-mark_{size}px{suffix}.png")
            with open(os.path.join(ROOT, rel), "wb") as f:
                f.write(png)
            if scale == 1:
                pngs[size] = png
            print("ecrit", rel)
    write_ico(os.path.join(LOGO_DIR, "pitare.ico"), pngs)
    print("ecrit", os.path.join("assets", "logo", "pitare.ico"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
```

- [ ] **Step 3: Générer et vérifier**

```bash
cd /c/Users/hz230/dev/Pitare && py -3.12 scripts/export_logo_assets.py && ls assets/logo/png/ | wc -l && ls -la assets/logo/pitare.ico
```

Expected: 18 lignes de PNG (9 tailles × @1x/@2x) + `pitare.ico` non vide (~quelques dizaines de ko).

- [ ] **Step 4: Commit**

```bash
git add assets/ scripts/export_logo_assets.py && git commit -m "feat(assets): logo SVG dans assets/logo + export PNG @1x/@2x et ICO multi-tailles

Generated by Mistral Vibe.
Co-Authored-By: Mistral Vibe <vibe@mistral.ai>"
```

---

### Task 2: `pitare/ui/logo.py` — logo_svg / logo_pixmap / LogoWidget (TDD)

**Files:**
- Create: `tests/test_logo.py` (partie logo), `pitare/ui/logo.py` (partie logo, sans Loader)

- [ ] **Step 1: Écrire les tests (failing)** — créer `tests/test_logo.py` avec ce contenu (la partie Loader sera ajoutée en Task 3) :

```python
"""Tests du logo vectoriel embarque et du Loader global (pitare/ui/logo.py) — offscreen."""

import importlib
import os

import pytest
from PySide6.QtWidgets import QApplication

from pitare.ui.logo import LogoWidget, logo_pixmap, logo_svg, logo_svg_path


@pytest.fixture(scope="module")
def app():
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
    application = QApplication.instance() or QApplication([])
    os.environ.pop("QT_QPA_PLATFORM", None)
    yield application
    application.quit()


def test_logo_svg_path_resout_mode_source():
    p = logo_svg_path()
    assert os.path.exists(p)
    assert p.replace("\\", "/").endswith("assets/logo/pitare-mark.svg")


def test_logo_svg_injecte_accent_et_accent_light():
    svg = logo_svg("#12AB34")
    assert 'stop-color="#12AB34"' in svg                      # stop primaire remplace
    assert "#8B5CF6" not in svg and "#38BDF8" not in svg      # plus de couleurs fixes
    svg2 = logo_svg("#12AB34", "#AABBCC")
    assert 'stop-color="#AABBCC"' in svg2                   # accent_light explicite


def test_logo_pixmap_taille_dpr_non_null(app):
    pm = logo_pixmap(24, "#4F46E5", dpr=2.0)
    assert not pm.isNull()
    assert (pm.width(), pm.height()) == (48, 48)
    assert pm.devicePixelRatio() == 2.0


def test_logo_widget_affiche_et_recolore(app):
    w = LogoWidget(size=20, accent="#4F46E5")
    assert w.accent() == "#4F46E5"
    assert w.pixmap() is not None and not w.pixmap().isNull()
    w.set_accent("#00AA00")
    assert w.accent() == "#00AA00"
```

- [ ] **Step 2: Run -> fail**

```bash
cd /c/Users/hz230/dev/Pitare && nohup py -3.12 -m pytest tests/test_logo.py -q > /c/Users/hz230/.vibe/tmp/t_logo2.log 2>&1 & disown
sleep 20; cat /c/Users/hz230/.vibe/tmp/t_logo2.log | tail -5
```

Expected: `ModuleNotFoundError: No module named 'pitare.ui.logo'` (ou 5 failed / errors).

- [ ] **Step 3: Implémenter `pitare/ui/logo.py`** (partie logo ; le `Loader` arrive en Task 3 — ne pas l'inclure ici) :

```python
"""Logo vectoriel Pitare embarque (SVG) + Loader anime global.

Le logo est lu depuis assets/logo/pitare-mark.svg (embarque dans l'exe via pitare.spec),
les stops de son degrade sont remplaces au runtime par la couleur d'accent :
un seul point de verite pour la couleur. Rendu via QSvgRenderer a taille x dpr (HiDPI).
"""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from PySide6.QtCore import QByteArray, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import QHBoxLayout, QLabel, QWidget

from ..i18n import tr
from ..resources import bundled_resource
from .tokens import ACCENT, _shade

_REPO_ROOT = Path(__file__).resolve().parents[2]
_MARK_REL = "assets/logo/pitare-mark.svg"
# stops du degrade dans pitare-mark.svg (ids accentStopPrimary / accentStopLight)
_PRIMARY_FIXED = "#8B5CF6"
_LIGHT_FIXED = "#38BDF8"


def logo_svg_path() -> str:
    """Chemin du SVG du mark : sys._MEIPASS (exe PyInstaller) ou racine du repo (source)."""
    bundled = bundled_resource(_MARK_REL)
    if bundled:
        return bundled
    return str(_REPO_ROOT / _MARK_REL)


@lru_cache(maxsize=16)
def logo_svg(accent: str, accent_light: str | None = None) -> str:
    """SVG du mark avec la couleur d'accent injectee dans le degrade."""
    if accent_light is None:
        accent_light = _shade(accent, 0.35)
    with open(logo_svg_path(), encoding="utf-8") as f:
        svg = f.read()
    return svg.replace(_PRIMARY_FIXED, accent).replace(_LIGHT_FIXED, accent_light)


def logo_pixmap(size: int, accent: str, dpr: float = 1.0) -> QPixmap:
    """Logo rendu dans un QPixmap de size*dpr pixels (devicePixelRatio = dpr)."""
    renderer = QSvgRenderer(QByteArray(logo_svg(accent).encode("utf-8")))
    pm = QPixmap(int(round(size * dpr)), int(round(size * dpr)))
    pm.setDevicePixelRatio(dpr)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    renderer.render(p, QRectF(0, 0, size, size))
    p.end()
    return pm


class LogoWidget(QWidget):
    """Logo Pitare (mark SVG) a taille fixe, recolorable via set_accent().

    with_wordmark=True ajoute le nom en texte a cote (tr('app.title'), Segoe UI
    Variable Bold, letter-spacing via QFont.setLetterSpacing — le QSS ne le gere pas).
    """

    def __init__(self, size: int = 24, accent: str = ACCENT[600],
                 with_wordmark: bool = False, parent=None) -> None:
        super().__init__(parent)
        self._size = size
        self._accent = accent
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(8)
        self._label = QLabel(self)
        lay.addWidget(self._label)
        if with_wordmark:
            wm = QLabel(tr("app.title"), self)
            f = wm.font()
            f.setFamily("Segoe UI Variable")
            f.setBold(True)
            f.setPixelSize(max(8, int(size * 0.55)))
            f.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 0.5)
            wm.setFont(f)
            lay.addWidget(wm)
        self.setFixedHeight(size)
        self._render()

    def _render(self) -> None:
        dpr = self.devicePixelRatioF() or 1.0
        self._label.setPixmap(logo_pixmap(self._size, self._accent, dpr))
        self.setFixedSize(self._label.pixmap().size() / (self.devicePixelRatioF() or 1.0)
                          if False else self._label.sizeHint().width() or self._size, self._size)

    def set_accent(self, hex_color: str) -> None:
        self._accent = hex_color
        self._render()

    def accent(self) -> str:
        return self._accent

    def pixmap(self):
        return self._label.pixmap()
```

Note d'implémentation pour `_render` : simplifier — `self._label.setPixmap(logo_pixmap(...))` puis `self.setFixedSize(self._label.sizeHint().width(), self._size)` (ne PAS garder le `if False` du brouillon ci-dessus ; écrire directement la version propre).

- [ ] **Step 4: Run -> pass**

```bash
cd /c/Users/hz230/dev/Pitare && nohup py -3.12 -m pytest tests/test_logo.py -q > /c/Users/hz230/.vibe/tmp/t_logo4.log 2>&1 & disown
sleep 20; tail -3 /c/Users/hz230/.vibe/tmp/t_logo4.log
```

Expected: `5 passed`.

- [ ] **Step 5: Commit**

```bash
git add pitare/ui/logo.py tests/test_logo.py && git commit -m "feat(ui): logo SVG embarque recolorable (logo_svg/logo_pixmap/LogoWidget)

Generated by Mistral Vibe.
Co-Authored-By: Mistral Vibe <vibe@mistral.ai>"
```

---

### Task 3: `Loader` (remplace Spinner) + main_window busy overlay + suppression de spinner.py

**Files:**
- Modify: `pitare/ui/logo.py` (ajouter `Loader`), `tests/test_logo.py` (ajouter tests Loader + spinner supprimé), `pitare/ui/main_window.py:308-310`
- Delete: `pitare/ui/spinner.py`

- [ ] **Step 1: Ajouter les tests (failing)** à `tests/test_logo.py` :

```python
def test_loader_offscreen_arc_statique_sans_timer(app):
    from pitare.ui.logo import Loader
    ld = Loader(36, "#4F46E5")
    ld.show()
    assert not ld._timer.isActive()   # offscreen -> animations_enabled() False -> pas de timer
    ld.repaint()                       # paintEvent (arc statique) ne plante pas
    ld.hide()


def test_loader_set_color(app):
    from pitare.ui.logo import Loader
    ld = Loader(36, "#4F46E5")
    ld.set_color("#00AA00")
    assert ld.color() == "#00AA00"


def test_spinner_module_supprime():
    with pytest.raises(ImportError):
        importlib.import_module("pitare.ui.spinner")
```

- [ ] **Step 2: Run -> fail** (même commande que Step 2 de la Task 2, log `t_logo3.log`). Expected: échec sur `Loader` (ImportError depuis logo) et `pitare.ui.spinner` existe encore.

- [ ] **Step 3: Ajouter `Loader` à la fin de `pitare/ui/logo.py`** :

```python
class Loader(QWidget):
    """Loader global : arc de 270° tournant avec traînee conique (remplace Spinner).

    API identique a l'ancien Spinner (drop-in) : Loader(size, color, parent), set_color().
    Si animations_enabled() est False (reduce_motion OU plateforme offscreen) : aucun
    QTimer n'est lance, paintEvent dessine un arc statique — tests/captures deterministes.
    Le timer ne tourne que tant que le widget est visible (showEvent/hideEvent).
    """

    def __init__(self, size: int = 36, color: str = ACCENT[400],
                 thickness: float = 3.0, parent=None) -> None:
        super().__init__(parent)
        self._color = QColor(color)
        self._thickness = thickness
        self._angle = 0
        self.setFixedSize(size, size)
        self._timer = QTimer(self)
        self._timer.setInterval(16)  # ~60 fps
        self._timer.timeout.connect(self._tick)

    def set_color(self, hex_color: str) -> None:
        self._color = QColor(hex_color)
        self.update()

    def color(self) -> str:
        return self._color.name()

    def _tick(self) -> None:
        self._angle = (self._angle + 6) % 360
        self.update()

    def showEvent(self, event) -> None:
        if animations_enabled() and not self._timer.isActive():
            self._timer.start()
        super().showEvent(event)

    def hideEvent(self, event) -> None:
        self._timer.stop()
        super().hideEvent(event)

    def paintEvent(self, event) -> None:
        from .motion import animations_enabled
        from .tokens import tokens
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        t = tokens("dark", self._color.name())
        m = self._thickness / 2 + 2
        rect = QRectF(m, m, self.width() - 2 * m, self.height() - 2 * m)
        # 1. anneau de fond subtil
        p.setPen(QPen(QColor(t["surface_2"]), self._thickness))
        p.drawEllipse(rect)
        # 2. arc avec traînee conique (statique en haut si animations off)
        angle = self._angle if animations_enabled() else -90
        grad = QConicalGradient(rect.center(), -angle)
        transparent = QColor(self._color)
        transparent.setAlpha(0)
        grad.setColorAt(0.0, self._color)
        grad.setColorAt(0.75, transparent)
        grad.setColorAt(1.0, transparent)
        pen = QPen(grad, self._thickness)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        p.setPen(pen)
        p.drawArc(rect, -angle * 16, 270 * 16)
        p.end()
```

(En haut du fichier, ajouter les imports manquants : `QTimer`, `QConicalGradient`, `QPen` — `animations_enabled` et `tokens` peuvent rester importés localement dans `paintEvent` comme ci-dessus, ou en haut ; choisir une seule fois.)

- [ ] **Step 4: Modifier `pitare/ui/main_window.py:308-310`** — remplacer :

```python
        from .spinner import Spinner

        self.busy_spinner = Spinner(36, tokens(settings.theme)["accent_text"], self.busy_card)
```

par :

```python
        from .logo import Loader

        self.busy_spinner = Loader(36, tokens(settings.theme, settings.accent_color)["accent_text"], self.busy_card)
```

- [ ] **Step 5: Supprimer le spinner**

```bash
cd /c/Users/hz230/dev/Pitare && git rm pitare/ui/spinner.py && grep -rn "spinner import\|from .spinner" pitare/ tests/ || echo "plus aucun import de spinner"
```

- [ ] **Step 6: Run -> pass**

```bash
cd /c/Users/hz230/dev/Pitare && nohup py -3.12 -m pytest tests/test_logo.py tests/test_ui_titlebar.py -q > /c/Users/hz230/.vibe/tmp/t_logo6.log 2>&1 & disown
sleep 30; tail -3 /c/Users/hz230/.vibe/tmp/t_logo6.log
```

Expected: `8 passed` (5 logo + 3 nouveaux, + titlebar existants non cassés — vérifier le total réel dans le log).

- [ ] **Step 7: Commit**

```bash
git add -A && git commit -m "feat(ui): Loader global (trainee conique, respecte reduce_motion/offscreen) remplace Spinner

Generated by Mistral Vibe.
Co-Authored-By: Mistral Vibe <vibe@mistral.ai>"
```

---

### Task 4: Intégrations titlebar + splash

**Files:**
- Modify: `pitare/ui/titlebar.py`, `pitare/ui/splash.py`, `tests/test_ui_titlebar.py`

- [ ] **Step 1: Test (failing)** — ajouter à `tests/test_ui_titlebar.py` :

```python
def test_titlebar_logo_widget(app):
    from pitare.i18n import tr
    from pitare.ui.logo import LogoWidget
    win = QMainWindow()
    tb = TitleBar(win, tr)
    logo = tb.findChild(LogoWidget, "titleLogo")
    assert logo is not None                      # plus de QLabel("P")
    assert logo.pixmap() is not None and not logo.pixmap().isNull()
    tb.set_theme("dark", "#00AA00")              # signature etendue avec accent
    assert logo.accent() == "#00AA00"
    win.close()
    win.deleteLater()
```

- [ ] **Step 2: Run -> fail** (log `t_logo_tb.log`) : `LogoWidget` introuvable / signature `set_theme` sans accent.

- [ ] **Step 3: Modifier `pitare/ui/titlebar.py`**

(a) import : ajouter `from .logo import LogoWidget` après `from . import icons as ui_icons`.

(b) remplacer (lignes ~89-91) :

```python
        logo = QLabel("P")
        logo.setObjectName("titleLogo")
        lay.addWidget(logo)
```

par :

```python
        self.logo = LogoWidget(size=20, accent=tokens(self._theme)["accent"], parent=self)
        self.logo.setObjectName("titleLogo")
        lay.addWidget(self.logo)
```

(c) `set_theme` — signature étendue (rétrocompatible : `accent=None` → accent du thème) :

```python
    def set_theme(self, theme: str, accent: str | None = None) -> None:
        """Recolore les icônes et le logo au changement de thème / d'accent."""
        self._theme = theme
        c = self._icon_color()
        self.min_btn.setIcon(ui_icons.icon("minimize", 16, c))
        self.max_btn.setIcon(ui_icons.icon("restore" if self._window.isMaximized() else "maximize", 16, c))
        self.close_btn.setIcon(ui_icons.icon("x", 16, c))
        self.logo.set_accent(accent or tokens(theme)["accent"])
```

- [ ] **Step 4: Modifier `pitare/ui/splash.py`** — dans `_splash_pixmap`, remplacer le bloc pastille (lignes ~31-43 : `p.setPen(Qt.PenStyle.NoPen)` … `p.drawText(... "P")`) par :

```python
    # logo vectoriel embarque, 68 px logiques, rendu en dpr 2 pour le HiDPI
    from .logo import logo_pixmap
    logo = logo_pixmap(68, accent, dpr=2.0)
    p.drawPixmap(w // 2 - 34, 56, logo)  # QPainter suit le devicePixelRatio du pixmap
```

(Ajuster `p.setOpacity` si besoin : le halo doux autour du logo peut être conservé en dessinant un `drawRoundedRect` translucide derrière, comme avant, avec la couleur accent à 0.25.)

- [ ] **Step 5: Run -> pass**

```bash
cd /c/Users/hz230/dev/Pitare && nohup py -3.12 -m pytest tests/test_logo.py tests/test_ui_titlebar.py tests/test_app.py -q > /c/Users/hz230/.vibe/tmp/t_logo7.log 2>&1 & disown
sleep 40; tail -3 /c/Users/hz230/.vibe/tmp/t_logo7.log
```

Expected: tous les tests passent (vérifier le total dans le log ; `test_app.py` couvre le splash).

- [ ] **Step 6: Commit**

```bash
git add -A && git commit -m "feat(ui): logo SVG dans la titlebar et le splash (remplace QLabel('P') et pastille QPainter)

Generated by Mistral Vibe.
Co-Authored-By: Mistral Vibe <vibe@mistral.ai>"
```

---

### Task 5: Propagation de la couleur d'accent (settings -> titlebar + Loader)

**Files:**
- Modify: `pitare/ui/main_window.py` (`_propagate_theme` ligne 1163 et `_apply_settings` ligne 1181, init ligne 341), `tests/test_logo.py` (test d'intégration)

- [ ] **Step 1: Test (failing)** — ajouter à `tests/test_logo.py` (utiliser le helper existant `tests/test_ui_tabs.py::_make_main_window`) :

```python
def test_apply_settings_propage_accent_au_logo_et_au_loader(app):
    from test_ui_tabs import _close_window, _make_main_window
    from pitare.ui.tokens import tokens
    window = _make_main_window()
    window.settings.accent_color = "#00AA00"
    window._apply_settings()
    assert window.titlebar.logo.accent() == "#00AA00"
    assert window.busy_spinner.color() == tokens("dark", "#00AA00")["accent_text"]
    _close_window(window)
```

- [ ] **Step 2: Run -> fail** (log `t_logo5.log`).

- [ ] **Step 3: Modifier `main_window.py`**

(a) `_propagate_theme` (ligne 1163) — accepter et propager l'accent :

```python
    def _propagate_theme(self, theme: str, accent: str | None = None) -> None:
        """Propage le theme (et l'accent) a chaque widget qui peint des pixmaps."""
        if theme != "dark":
            theme = "dark"
        self.sidebar.set_theme(theme)
        if self.titlebar is not None:
            self.titlebar.set_theme(theme, accent)
        ...  # reste identique
```

(b) appel init (ligne 341) : `self._propagate_theme(settings.theme)` → `self._propagate_theme(settings.theme, settings.accent_color)`

(c) `_apply_settings` (ligne 1196) : `self._propagate_theme(self.settings.theme)` → `self._propagate_theme(self.settings.theme, self.settings.accent_color)`, et après le `setStyleSheet` ajouter :

```python
        self.busy_spinner.set_color(tokens(self.settings.theme, self.settings.accent_color)["accent_text"])
```

(`tokens` est déjà importé dans main_window — vérifier l'import existant en haut du fichier.)

- [ ] **Step 4: Run -> pass** (mêmes fichiers que Task 4, log `t_logo8.log`).

- [ ] **Step 5: Commit**

```bash
git add -A && git commit -m "feat(ui): la couleur d'accent recolorise aussi le logo titlebar et le Loader (via _apply_settings)

Generated by Mistral Vibe.
Co-Authored-By: Mistral Vibe <vibe@mistral.ai>"
```

---

### Task 6: Embarquement du SVG dans l'exe (pitare.spec)

**Files:**
- Modify: `pitare.spec` (ligne 65, `datas=`)

- [ ] **Step 1: Ajouter les SVG aux datas** — ligne 65 :

```python
    datas=[('pitare/providers/legal_providers.json', 'pitare/providers'), ('pitare/providers/blocked_providers.json', 'pitare/providers'), ('pitare/daemon/elementum_default_settings.json', 'pitare/daemon'),
           ('assets/logo/pitare-mark.svg', 'assets/logo'), ('assets/logo/pitare-mark-mono.svg', 'assets/logo'), ('assets/logo/pitare-lockup.svg', 'assets/logo')] + sub_datas,
```

- [ ] **Step 2: Test statique** — ajouter à `tests/test_logo.py` :

```python
def test_spec_embarque_les_svg_du_logo():
    spec = open("pitare.spec", encoding="utf-8").read()
    assert "assets/logo/pitare-mark.svg" in spec
```

- [ ] **Step 3: Run**

```bash
cd /c/Users/hz230/dev/Pitare && nohup py -3.12 -m pytest tests/test_logo.py -q > /c/Users/hz230/.vibe/tmp/t_logo9.log 2>&1 & disown
sleep 20; tail -3 /c/Users/hz230/.vibe/tmp/t_logo9.log
```

Expected: tous passed. Commit :

```bash
git add -A && git commit -m "build: embarque assets/logo/*.svg dans l'exe PyInstaller (datas)

Generated by Mistral Vibe.
Co-Authored-By: Mistral Vibe <vibe@mistral.ai>"
```

---

### Task 7: Captures d'écran + rebuild exe + CHANGELOG + push

**Files:**
- Modify: `scripts/capture_screenshots.py` (ajouter une capture du splash), `CHANGELOG.md`
- Regenerate + commit: `docs/screenshots/*.png`

- [ ] **Step 1: Ajouter une capture splash** dans `scripts/capture_screenshots.py` `main()` (suivre le pattern existant ; la capture `16-busy-overlay.png` existe déjà ligne 482 et montrera le Loader, arc statique en offscreen) :

```python
    # 00-splash : pixmap du splash avec le logo vectoriel embarque
    from pitare.ui.splash import _splash_pixmap
    _splash_pixmap("#4F46E5").save(str(OUT / "00-splash.png"))
```

- [ ] **Step 2: Lancer les captures en background** :

```bash
cd /c/Users/hz230/dev/Pitare && QT_QPA_PLATFORM=offscreen QT_QPA_FONTDIR=/c/Windows/Fonts PYTHONPATH=/c/Users/hz230/dev/Pitare nohup py -3.12 scripts/capture_screenshots.py > /c/Users/hz230/.vibe/tmp/captures_logo.log 2>&1 & disown
```

Attendre la fin (lire le log jusqu'à ce qu'il se termine), puis vérifier : `ls docs/screenshots/00-splash.png docs/screenshots/16-busy-overlay.png docs/screenshots/01-main-window.png` et **lire visuellement** `00-splash.png` et `16-busy-overlay.png` (read_file sur le PNG) : logo présent, pas de régression.

- [ ] **Step 3: Suite de tests complète en background chunkée** (ne JAMAIS lancer un run full en direct — watchdog) :

```bash
cd /c/Users/hz230/dev/Pitare && nohup py -3.12 -m pytest tests/test_logo.py tests/test_ui_titlebar.py tests/test_app.py tests/test_design_tokens.py tests/test_resources.py -q > /c/Users/hz230/.vibe/tmp/t_logo_final.log 2>&1 & disown
sleep 60; tail -3 /c/Users/hz230/.vibe/tmp/t_logo_final.log
```

Expected: `N passed`, 0 failed. `test_design_tokens.py` doit rester vert (aucun token modifié).

- [ ] **Step 4: Rebuild exe en background**

```bash
cd /c/Users/hz230/dev/Pitare && nohup py -3.12 scripts/rebuild_all.py > /c/Users/hz230/.vibe/tmp/rebuild_logo.log 2>&1 & disown
```

Attendre la fin du log ; verdict attendu : **TOUT EST VERT**. Preuve que le SVG est embarqué : lancer l'exe et vérifier que la titlebar affiche le logo — ou plus simple, extraire le TOC PyInstaller :

```bash
printf 'l\nq\n' | py -3.12 -m PyInstaller.utils.cliutils.archive_viewer dist/pitare.exe | grep -i 'pitare-mark' 
```

Expected: `assets/logo/pitare-mark.svg` listé.

- [ ] **Step 5: CHANGELOG** — ajouter une entrée en tête de `CHANGELOG.md` (style existant) : logo vectoriel embarqué recoloré selon l'accent (titlebar, splash), Loader global à traînée conique remplaçant le Spinner, assets PNG/ICO générés.

- [ ] **Step 6: Commit + push**

```bash
git add -A && git commit -m "feat(ui): logo + loader 2026 — captures, CHANGELOG, rebuild exe vert

Generated by Mistral Vibe.
Co-Authored-By: Mistral Vibe <vibe@mistral.ai>" && git push
```

---

## Self-review (à re-vérifier en relisant le plan)

1. **Couverture spec** : assets/packaging → Task 1+6 ; `logo.py` API → Task 2+3 ; titlebar/splash/busy → Task 3+4 ; data flow accent → Task 5 ; tests/captures/rebuild → Task 7. Tout est couvert.
2. **Placeholders** : aucun TBD ; tout le code des fichiers créés est donné en entier ; les diffs des fichiers modifiés sont des blocs old→new exacts.
3. **Cohérence des signatures** : `logo_svg(accent, accent_light=None)`, `logo_pixmap(size, accent, dpr=1.0)`, `LogoWidget(size, accent, with_wordmark, parent)` avec `set_accent`/`accent`/`pixmap`, `Loader(size, color, thickness, parent)` avec `set_color`/`color`/`_timer` — identiques dans toutes les tasks. `TitleBar.set_theme(theme, accent=None)` rétrocompatible avec l'appel existant `set_theme(theme)`.
