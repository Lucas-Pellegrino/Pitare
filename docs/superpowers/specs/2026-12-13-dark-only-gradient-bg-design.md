# Spec — Thème clair supprimé + fond fenêtre en dégradé (2026-12-13)

> Design approuvé en session (texte) le 2026-12-13 : suppression complète du thème
> clair ; fond UI en dégradé linéaire vertical gris sombre → quasi-noir avec teinte
> de la couleur d'accent en haut ; alpha 0.92 avec Mica uniquement.

## Objectifs

1. **Thème clair supprimé** : dark est le seul thème. L'option disparaît des
   paramètres, le code light est nettoyé, les anciens fichiers de config
   (`"theme": "light"`) sont normalisés à `"dark"` au chargement.
2. **Fond de l'UI en dégradé** au lieu du gris uni : linéaire vertical
   (haut → bas), stop haut = gris sombre `GRAY_DARK[900]` mélangé à ~14 % avec la
   couleur d'accent (indigo par défaut, accent custom sinon), stop bas = quasi-noir
   `GRAY_DARK[950]`. La couleur d'accent custom (`settings.accent_color`) est donc
   prise en compte dans le fond.
3. **Légère transparence de la fenêtre** : alpha **0.92** sur les stops du dégradé
   quand Mica est actif (Win11 réel uniquement) — le matériau DWM / le bureau
   transparaît à 8 %. Sans Mica : fenêtre opaque (alpha 1.0). **Alpha jamais 0**
   (fenêtre `WS_EX_LAYERED` hit-testée pixel par pixel par le DWM : alpha 0 =
   click-through vers le bureau — bug acté, test de non-régression existant).

## Portée

### Dans le scope
- `pitare/ui/tokens.py` : supprimer `GRAY_LIGHT` + `LIGHT_TOKENS` ; `tokens()` et
  `derive_accent()` dark-only (paramètre `theme` conservé dans les signatures car
  câblé dans ~15 sites, seule valeur effective `"dark"`) ; nouveaux tokens
  `win_grad_top` / `win_grad_bottom` (rgba) ; `win_bg` conservé (= stop bas) pour
  compatibilité/tests ; helper `parse_rgba()`.
- `pitare/ui/theme.py` : règle `QMainWindow` en
  `qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 win_grad_top, stop:1 win_grad_bottom)`.
- `pitare/ui/main_window.py` `paintEvent` : peindre le même `QLinearGradient`
  (0,0 → 0,height) avec alpha clampé ≥ 1 — c'est ce paint qui est visible en Mica
  (le QSS ne peint pas le fond d'une top-level translucide).
- `pitare/ui/settings_view.py` : combo Thème supprimée (création + sauvegarde).
- `pitare/i18n.py` : clés `settings.theme`, `settings.theme_dark`,
  `settings.theme_light` supprimées en fr + en (parité testée).
- `pitare/config.py` : `Settings.theme` conservé (compat fichiers existants),
  normalisé à `"dark"` dans `load_settings` si valeur inconnue.
- Tests : `test_design_tokens.py` (dark-only, alpha Mica 0.92, stops dégradé,
  contraste), `test_config.py` (normalisation), `test_i18n.py` (parité),
  tests UI référençant `"light"` (hero_banner, media_detail, tabs, thumbnails,
  toasts, app…) passés en dark-only.
- Captures offscreen régénérées (Mica inactif offscreen → dégradé opaque, stable).

### Hors scope
- Les paramètres `theme` des widgets (placeholders, toasts, `set_theme`…) restent
  dans les signatures mais ne reçoivent plus que `"dark"` — les supprimer toucherait
  10+ fichiers pour aucun bénéfice utilisateur.
- Surfaces (sidebar, panneaux, dialogues) : inchangées, posées par-dessus le dégradé.
- Pas de transparence hors Mica (pas de `WA_TranslucentBackground` permanent :
  risqué hors Win11, click-through).

## Détails techniques

### Tokens du dégradé (`tokens.py`)
```python
def _mix(hex_a, hex_b, f):  # lerp RGB, f = part de b
    ...
# dans tokens(), après merged.update(derive_accent(...)) :
top = _mix(GRAY_DARK[900], merged["accent"], 0.14)   # gris sombre teinté accent
bottom = GRAY_DARK[950]                               # quasi-noir
alpha = 0.92 if mica else 1.0
merged["win_grad_top"] = _rgba(top, alpha)
merged["win_grad_bottom"] = _rgba(bottom, alpha)
merged["win_bg"] = _rgba(bottom, alpha) if mica else merged["bg"]
```
- Mica : surfaces gardent leurs alphas actuels (0.72–0.90), seul le fond fenêtre
  passe à 0.92 ("un tout petit peu" de transparence, Mica visible à 8 %).
- `parse_rgba("rgba(r,g,b,a)") -> (r, g, b, a)` ajouté pour paintEvent + tests.

### QSS (`theme.py`)
```css
QMainWindow {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 {t['win_grad_top']}, stop:1 {t['win_grad_bottom']});
    color: {t['text']};
}
```
(En non-Mica le QSS peint ce dégradé opaque ; en Mica le QSS top-level n'est pas
peint → `paintEvent` prend le relais.)

### paintEvent (`main_window.py`)
```python
g = QLinearGradient(0, 0, 0, self.height())
for pos, key in ((0.0, "win_grad_top"), (1.0, "win_grad_bottom")):
    r, gg, b, a = parse_rgba(t[key])
    g.setColorAt(pos, QColor(r, gg, b, max(1, int(round(a * 255)))))
p.fillRect(self.rect(), g)
```

### Tests clés
- `test_design_tokens` : mica → alpha des 2 stops == 0.92 (jamais 0) ; non-mica →
  alpha 1.0 et `win_bg == bg` ; `win_grad_top` != `GRAY_DARK[900]` (teinte accent
  présente) et avec accent custom la teinte suit l'accent ; contraste texte
  inchangé (dark-only) ; QSS `QMainWindow` contient `qlineargradient` + les 2 stops.
- `main_window.paintEvent` : dégradé peint sur toute la rect, alpha ≥ 1 partout
  (parse le QImage du grab).
- `test_config` : `{"theme": "light"}` → `"dark"` ; `theme: 42` → `"dark"`.
- `test_i18n` : parité fr/en après suppression des 3 clés.

## Vérification
- `py -3.12 -m pytest` en groupes background (jamais de run full synchrone).
- Captures : `QT_QPA_PLATFORM=offscreen ... py -3.12 scripts/capture_screenshots.py`
  puis commit des PNG.
- Rebuild exe : `py -3.12 scripts/rebuild_all.py` → TOUT EST VERT.
- Live Win11 (à confirmer visuellement par l'utilisateur) : Mica à 8 %,
  dégradé visible, aucun click-through.
