# Design — Taille de texte configurable (slider)

Branche : `feat/text-scale-slider` — 2026-12-16

## Objectif

Rendre la taille des textes de l'UI configurable via un slider dans
Paramètres > Apparence, utile notamment pour un affichage sur TV.
Plage validée : **80–200 %, pas de 10, défaut 100 %** (100 % = tailles actuelles).
Application **immédiate au relâchement du slider** (pas besoin du bouton Appliquer
pour ce réglage) ; le label de valeur se met à jour en direct pendant le drag.

## Stockage

- `pitare/config.py` : nouveau champ `Settings.text_scale: int = 100` (pourcentage).
- `load_settings` : clamp dans [80, 200] + coercion int (le mécanisme de validation
  existant gère déjà le type ; ajouter un clamp explicite après validation).
- Persisté dans `settings.json` comme les autres champs.

## Moteur de rendu (QSS)

- `pitare/ui/theme.py` : `stylesheet(...)` et `_qss(...)` gagnent un paramètre
  `text_scale: int = 100`.
- Mise à l'échelle **uniforme et post-génération** : après `_qss()` (et avant/après
  `_scaled` selon l'ordre choisi), une regex remplace chaque
  `font-size: (\d+)px` par `round(n * text_scale / 100)`. Cela couvre l'échelle
  `TYPE` (tokens.py) ET les tailles en dur du QSS (hero 24px, logo 17px,
  badges 11px, etc.) sans toucher chaque règle.
- Le mode TV (`tv_mode`) reste un cran fixe par-dessus (comportement inchangé) ;
  il se combine avec `text_scale` (scale proportionnel appliqué en plus).
- `reduce_motion` continue de s'appliquer après, inchangé.

## UI (Paramètres > Apparence)

- `pitare/ui/settings_view.py`, section Apparence, après la densité :
  - ligne `settings.text_size` : `QSlider` horizontal, range 80–200, singleStep 10,
    pageStep 20, valeur initiale `settings.text_scale`, orientation horizontale ;
    un `QLabel` à droite affiche « {n} % ».
  - `valueChanged` → mise à jour du label (aperçu chiffré pendant le drag).
  - `sliderReleased` → `settings.text_scale = valeur`, `save_settings(...)`,
    émission de `settings_applied` (réapplique le stylesheet à la volée via
    `MainWindow._apply_settings`, déjà câblé).
  - `_on_apply` lit aussi le slider (comme les autres champs) pour rester cohérent
    si l'utilisateur clique Appliquer après avoir bougé le slider.
- Le QSS des `QSlider` existe déjà (groove/handle/sub-page + focus clavier),
  aucune nouvelle règle nécessaire.

## App propagation

- `pitare/app.py` (`build_app`) et `pitare/ui/main_window.py` (`_apply_settings`)
  passent `text_scale=settings.text_scale` à `stylesheet(...)`.

## i18n

- Nouvelles clés fr + en (parité testée par `test_i18n.py`) :
  - `settings.text_size` : « Taille du texte : » / "Text size:"
  - `settings.text_size.hint` : « 100 % = taille par défaut ; utile pour un affichage TV. » /
    "100% = default size; useful for TV displays."

## Tests

- `tests/test_config.py` : round-trip `text_scale` (défaut 100, valeur lue, clamp hors plage).
- `tests/test_design_tokens.py` (ou nouveau test thème) : `stylesheet("dark", text_scale=150)`
  produit des `font-size` strictement supérieures au scale 100 sur toutes les règles
  `font-size: Npx` ; scale 100 = QSS inchangé (identité).
- `tests/test_ui_settings_view.py` : le slider existe avec range 80–200, valeur initiale
  depuis settings, `_on_apply` persiste `text_scale`, `sliderReleased` émet
  `settings_applied` et sauvegarde.
- `tests/test_i18n.py` : parité fr/en couvre les nouvelles clés automatiquement.

## Hors scope

- Pas de scale des icônes/images (seuls les textes sont concernés).
- Pas de persistance séparée du slider : même `settings.json`.
- `tv_mode` inchangé (cran fixe combiné au scale).

## Vérification

- `pytest` (runs chunkés en background selon AGENTS.md) : config, design tokens,
  settings view, i18n.
- Captures d'écran : `QT_QPA_PLATFORM=offscreen QT_QPA_FONTDIR=/c/Windows/Fonts
  py -3.12 scripts/capture_screenshots.py` puis commit des PNG regenerés.
