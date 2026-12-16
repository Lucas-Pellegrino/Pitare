# Plan — Slider taille de texte (80–200 %)

> Spec associée : `docs/superpowers/specs/2026-12-16-text-scale-slider-design.md` (validée).

**Goal:** Rendre la taille des textes de l'UI configurable via un slider dans Paramètres > Apparence (80–200 %, pas de 10, défaut 100 %), appliqué immédiatement au relâchement du slider.

**Architecture:** `Settings.text_scale` (int, %) persisté dans settings.json → `theme.stylesheet(..., text_scale=...)` scale uniformément tous les `font-size: Npx` du QSS par regex post-génération → `SettingsView` affiche un QSlider + label %, persiste et émet `settings_applied` au `sliderReleased` → `MainWindow._apply_settings` réapplique le stylesheet à la volée (câblage existant).

**Tech Stack:** PySide6, QSS généré (tokens.py/theme.py), pytest offscreen, i18n fr/en.

## Task 1 — Config `text_scale`

**Files:** Modify `pitare/config.py`, Test `tests/test_config.py`

- Ajouter dans `Settings` (après `tv_mode`) : `text_scale: int = 100  # taille des textes en % (slider 80-200)`.
- Dans `load_settings`, après la validation de type (avant le thème) :
  `values["text_scale"] = max(80, min(200, values["text_scale"]))` si présent (clamp de toute valeur chargée hors plage).
- Tests : défaut 100 ; round-trip 150 ; clamp 500 → 200 et 10 → 80 ; mauvaise type ("abc") → défaut 100 (la validation existante retire la valeur, le défaut s'applique).

## Task 2 — Thème : scale uniforme du QSS

**Files:** Modify `pitare/ui/theme.py`, Test `tests/test_design_tokens.py`

- Nouvelle fonction :
  ```python
  def _apply_text_scale(qss: str, text_scale: int) -> str:
      """Scale uniforme de TOUTES les tailles de police du QSS (échelle TYPE
      + tailles en dur : hero 24px, logo 17px...) : font-size: Npx -> round(N*scale/100)."""
      f = max(1, int(text_scale)) / 100.0
      return re.sub(r"font-size:\s*(\d+)px", lambda m: f"font-size: {max(1, round(int(m.group(1)) * f))}px", qss)
  ```
- `stylesheet(theme, accent=None, density="comfortable", tv=False, reduce_motion=False, mica=False, text_scale=100)` :
  `qss = _apply_text_scale(_scaled(_qss(tokens(theme, accent, mica=mica)), density, tv), text_scale)` puis reduce_motion inchangé. (Le cran fixe du mode TV est donc lui aussi mis à l'échelle — cohérent visuellement.)
- Tests dans `test_design_tokens.py` :
  - `stylesheet("dark") == stylesheet("dark", text_scale=100)` (identité à 100 %).
  - à 150 %, chaque `font-size: Npx` vaut `round(N*1.5)` ; aucun `font-size` non scalé ne subsiste ; plage de tailles strictement supérieure à celle à 100 %.

## Task 3 — Câblage app

**Files:** Modify `pitare/app.py:128`, `pitare/ui/main_window.py:1296`

- `app.py` : `stylesheet(settings.theme, settings.accent_color, settings.density, settings.tv_mode, reduce_motion=settings.reduce_motion, mica=mica_enabled(settings), text_scale=settings.text_scale)`.
- `main_window.py` `_apply_settings` : idem avec `text_scale=self.settings.text_scale`.

## Task 4 — UI slider + i18n

**Files:** Modify `pitare/ui/settings_view.py`, `pitare/i18n.py`, Test `tests/test_ui_settings_view.py`

- i18n fr : `"settings.text_size": "Taille du texte :"`, `"settings.text_size.hint": "100 % = taille par défaut ; utile pour un affichage sur TV."` ; en : `"Text size:"`, `"100% = default size; useful for TV displays."` (parité testée).
- `settings_view.py`, section Apparence, après la ligne densité :
  - `self.text_scale = QSlider(Qt.Orientation.Horizontal)` ; `setRange(80, 200)`, `setSingleStep(10)`, `setPageStep(20)`, `setValue(settings.text_scale)`, `setTracking(True)`.
  - ligne = QWidget + QHBoxLayout : slider (stretch 1) + `self.text_scale_value = QLabel(f"{settings.text_scale} %")` (objectName "subtitle").
  - `form.addRow(tr("settings.text_size"), row)` ; hint en dessous : `form.addRow("", hint_label)` avec wordWrap, comme origins_hint.
  - `self.text_scale.valueChanged.connect(lambda v: self.text_scale_value.setText(f"{v} %"))`.
  - `self.text_scale.sliderReleased.connect(self._on_text_scale_released)` avec :
    ```python
    def _on_text_scale_released(self) -> None:
        """Applique immédiatement (sans attendre le bouton Appliquer) et persiste."""
        self.settings.text_scale = self.text_scale.value()
        save_settings(self.settings, default_config_dir() / "settings.json")
        self.settings_applied.emit()
    ```
  - `_on_apply` : ajouter `self.settings.text_scale = self.text_scale.value()`.
  - import QSlider dans la liste PySide6.QtWidgets.
- Tests `test_ui_settings_view.py` (pattern fixture `app` + FakeClient + monkeypatch default_config_dir) :
  - slider existe, range (80, 200), step 10, valeur initiale = settings.text_scale (défaut 100), label "100 %".
  - `view.text_scale.setValue(150)` → label "150 %" ; `view.text_scale.sliderReleased.emit()` → `settings.text_scale == 150`, `settings_applied` émis, settings.json contient 150.
  - `_on_apply` persiste aussi `text_scale` (setValue(120) puis `_on_apply()` → 120 dans settings et JSON).

## Task 5 — Vérification globale

- pytest ciblé en background chunké (logs `C:\Users\hz230\.vibe\tmp\*.log`) : `tests/test_config.py tests/test_design_tokens.py tests/test_i18n.py tests/test_ui_settings_view.py` (+ `tests/test_app.py` si touché par le câblage).
- Captures : `QT_QPA_PLATFORM=offscreen QT_QPA_FONTDIR=/c/Windows/Fonts py -3.12 scripts/capture_screenshots.py` → commit des PNG régénérés.
- CHANGELOG : entrée sous la version en cours de dev (voir convention du fichier).
