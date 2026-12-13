# Dark-only + fond dégradé — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Supprimer le thème clair (dark seul) et remplacer le fond uni de la fenêtre par un dégradé linéaire vertical gris sombre teinté accent → quasi-noir, avec alpha 0.92 quand Mica est actif (jamais 0, anti click-through DWM).

**Architecture:** `tokens.py` calcule les nouveaux stops `win_grad_top`/`win_grad_bottom` (top = mix(GRAY_DARK[900], accent, 0.14), bottom = GRAY_DARK[950], alpha 0.92 si mica sinon 1.0) ; `theme.py` peint `QMainWindow` en `qlineargradient` ; `MainWindow.paintEvent` peint le même `QLinearGradient` (visible en Mica car le QSS ne peint pas une top-level translucide). Settings: combo thème supprimée, i18n nettoyé, `load_settings` normalise `theme` à `"dark"`.

**Tech Stack:** PySide6, QSS (qlineargradient), tokens OKLCH existants, pytest offscreen.

**Spec:** `docs/superpowers/specs/2026-12-13-dark-only-gradient-bg-design.md`

## File map
- `pitare/ui/tokens.py` — remove GRAY_LIGHT/LIGHT_TOKENS, dark-only `tokens()`/`derive_accent()`, add `_mix`, `parse_rgba`, `win_grad_top`/`win_grad_bottom`
- `pitare/ui/theme.py:24-29` — QMainWindow background → qlineargradient
- `pitare/ui/main_window.py` `paintEvent` (~425-450) — QLinearGradient fill, alpha ≥ 1
- `pitare/ui/settings_view.py:245-250` + `:667` — combo thème supprimée
- `pitare/i18n.py:375,433-434,813,871-872` — 3 clés × fr/en supprimées
- `pitare/config.py` `load_settings` — normalisation theme → "dark"
- `pitare/ui/empty_state.py:14` — ICON_COLOR GRAY_LIGHT[500] → GRAY_DARK[400]
- `pitare/ui/thumbnails.py:42-44,337-350` — branches light supprimées (dark-only)
- `pitare/ui/main_window.py` `_propagate_theme` — normalise non-dark → "dark"
- Tests: `tests/test_design_tokens.py`, `tests/test_config.py`, `tests/test_i18n.py`, `tests/test_ui_thumbnails.py`, `tests/test_ui_tabs.py:1200`, `tests/test_ui_media_detail.py:425`, `tests/test_ui_hero_banner.py`, `tests/test_ui_toasts.py` (grep "light")

### Task 1: tokens.py dark-only + stops dégradé
- [ ] Remove `GRAY_LIGHT` and `LIGHT_TOKENS`; `tokens(theme="dark", ...)` forces `base = DARK_TOKENS` (param kept, non-dark normalized) and drops the light mica branch; mica keeps surface alphas, sets `win_bg`/stops alpha 0.92
- [ ] `derive_accent(accent, theme="dark")`: drop light branch
- [ ] Add `_mix(hex_a, hex_b, f)` and `parse_rgba(s) -> (r,g,b,a)`; in `tokens()`: `top = _mix(GRAY_DARK[900], merged["accent"], 0.14)`, `bottom = GRAY_DARK[950]`, `alpha = 0.92 if mica else 1.0`, set `win_grad_top`/`win_grad_bottom` = `_rgba(...)`; `win_bg = _rgba(bottom, 0.92) if mica else merged["bg"]`
- [ ] Run `py -3.12 -m pytest tests/test_design_tokens.py -q` (background) — expect failures in light tests → fix in Task 6
- [ ] Commit

### Task 2: theme.py QMainWindow gradient
- [ ] Replace `background: {t['win_bg']};` with `background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 {t['win_grad_top']}, stop:1 {t['win_grad_bottom']});`
- [ ] Quick check: `py -3.12 -c "from pitare.ui.theme import stylesheet; q=stylesheet('dark', mica=True); print('qlineargradient' in q)"`
- [ ] Commit

### Task 3: main_window.py paintEvent gradient
- [ ] In `paintEvent`: build `QLinearGradient(0,0,0,self.height())`, stops from `parse_rgba(t["win_grad_top"/"win_grad_bottom"])` with `setAlpha(max(1, round(a*255)))`, `p.fillRect(self.rect(), g)`
- [ ] Add `theme = "dark" if theme != "dark" else theme` normalization in `_propagate_theme`
- [ ] Commit

### Task 4: settings + i18n + config
- [ ] `settings_view.py`: delete combo creation block and `self.settings.theme = ...` line
- [ ] `i18n.py`: delete `settings.theme`, `settings.theme_dark`, `settings.theme_light` in fr and en dicts
- [ ] `config.py` `load_settings`: after type validation, `if values.get("theme") != "dark": values["theme"] = "dark"` (compat)
- [ ] `empty_state.py`: `ICON_COLOR = GRAY_DARK[400]` + comment ajusté
- [ ] `thumbnails.py`: remove light branches (keep `theme="dark"` param)
- [ ] Commit

### Task 5: tests
- [ ] `test_design_tokens.py`: dark-only loops; mica alpha == 0.92 (>0) sur win_bg + 2 stops; non-mica alpha 1.0 et win_bg == bg; `win_grad_top` teinté (≠ GRAY_DARK[900]) et suit accent custom; QSS QMainWindow contient qlineargradient + stops; supprimer test light derive_accent
- [ ] `test_config.py`: theme "light"/42 → "dark"
- [ ] `test_i18n.py`: aucune référence aux clés supprimées (parité auto)
- [ ] UI tests: remplacer usages "light" (thumbnails, tabs propagate, media_detail loop, hero_banner, toasts) par dark-only
- [ ] Nouveau test paintEvent: grab MainWindow offscreen, alpha ≥ 1 partout + dégradé présent (pixel haut ≠ pixel bas)
- [ ] Run tests in background chunks; all PASS
- [ ] Commit

### Task 6: captures + docs + push + rebuild
- [ ] `QT_QPA_PLATFORM=offscreen QT_QPA_FONTDIR=/c/Windows/Fonts PYTHONPATH=... py -3.12 scripts/capture_screenshots.py` (background) → commit PNG
- [ ] CHANGELOG.md + docs/DESIGN.md (dark-only, dégradé, alpha 0.92 mica)
- [ ] Commit + push
- [ ] `py -3.12 scripts/rebuild_all.py` (background) → TOUT EST VERT
