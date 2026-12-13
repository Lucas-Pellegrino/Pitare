# Spec — Sélecteur de genres en chips (remplace les QListWidget à checkboxes) (2026-12-13)

## Contexte / problème
Deux sélecteurs de genres multi-sélection utilisent une `QListWidget` à checkboxes, peu
pratique (captures user) : cases carrées noires peu visibles, liste étroite scrollable
(120–150 × 230 px), texte tronqué (« Comedy »), gros bord violet au focus :
- `pitare/ui/anime_tab.py` : `genre_list` + combo `genre_mode` « Inclure/Exclure » (onglet Anime)
- `pitare/ui/catalogue.py:256-264` : `adv_genre_list` + combo `adv_genre_mode` « OU/ET »
  (panneau avancé des onglets Films/Séries)

## Design retenu (approuvé 2026-12-13 : approche A, portée = les deux endroits, mode en segmented)

### Nouveau composant `pitare/ui/genre_picker.py` : `GenrePicker(QWidget)`
API figée :

```python
class GenrePicker(QWidget):
    changed = Signal()  # émis sur toggle de chip ou changement de mode (PAS sur set_genres/set_checked)

    def __init__(self, label_key: str, modes: list[tuple[str, str]], parent=None)
        # modes = [(clé i18n, valeur), ...] — 2 modes :
        #   catalogue : [("catalog.adv.mode.or", "|"), ("catalog.adv.mode.and", ",")]
        #   anime     : [("anime.filter.genre.mode.include", "in"), ("anime.filter.genre.mode.exclude", "not")]

    def set_genres(self, items: list[tuple[str, object]]) -> None
        # (label, value) ; value = id TMDB (int) ou nom AniList (str). Repeuple les chips
        # sans émettre changed (blockSignals interne).

    def checked(self) -> list          # values cochées, dans l'ordre d'affichage
    def set_checked(self, values: list) -> None   # programmatique, sans signal
    def mode(self) -> str              # valeur du mode courant ("|" / "," / "in" / "not")
    def set_mode(self, value: str) -> None
```

UI interne :
- Ligne du haut : `filter_pair(tr(label_key) + " :", segControl)` (même helper que les autres filtres).
- `segControl` : `QWidget#segControl` + `QHBoxLayout` margins 0 + 2 `QPushButton` checkable
  `objectName="segBtn"` dans un `QButtonGroup` exclusif → vrai segmented control 2 boutons.
- Corps : `FlowLayout` (existant) de chips `QPushButton` checkable `objectName="chipSoft"`,
  `property("genreValue", value)` — **style `chipSoft` déjà existant et testé WCAG AA**
  (`theme.py:156-173` : `:checked` fond `accent_soft` + bordure + `accent_text`).
  Un clic toggle la chip et émet `changed`.

### QSS ajouté dans `theme.py` (seulement le segmented ; chipSoft existe déjà)
```
QWidget#segControl { background: {t['input']}; border: 1px solid {t['border']}; border-radius: 8px; }
QWidget#segControl QPushButton { background: transparent; border: none; padding: 4px 10px; border-radius: 7px; color: {t['muted']}; }
QWidget#segControl QPushButton:hover { color: {t['text']}; }
QWidget#segControl QPushButton:checked { background: {t['accent_soft']}; color: {t['accent_text']}; }
QWidget#segControl QPushButton:focus { border: 2px solid {t['accent_text']}; }
```
`test_design_tokens.py` reste vert (ajout de règles ; `chipSoft` déjà couvert par
`test_chipsoft_accent_text_on_accent_soft_aa_both_themes`).

### Intégration anime (`pitare/ui/anime_tab.py`)
- Remplacer `genre_mode` (QComboBox) + `genre_list` (QListWidget) par
  `self.genre_picker = GenrePicker("anime.filter.genre",
      [("anime.filter.genre.mode.include", "in"), ("anime.filter.genre.mode.exclude", "not")])`
  dans le panneau avancé ; `genre_picker.changed.connect(self.reload)`.
- Lectures à rerouter vers le picker : `_collect_filters` (noms cochés → `genre_in`/`genre_not_in`),
  `_tmdb_collect_filters` (ids cochés → `with_genres`/`without_genres`),
  `_update_chips` (chip genres), `_tmdb_on_widgets` (`genre_picker` au lieu de `genre_mode`/`genre_list`),
  tooltip « in restrictif » sur le picker (setToolTip sur le segControl ou le label).
- `_on_genres` → `genre_picker.set_genres([(name, id or name), ...])` (AniList : value = nom ; TMDB : value = id).
- `_set_checked_genres(names, exclude=False)` (wrapper gardé pour compatibilité tests/appels externes) →
  `genre_picker.set_mode("not" if exclude else "in")` + création à la volée des genres absents
  (comportement existant préservé, test `test_multi_genre_include_and_exclude`) + `set_checked(names)` + `reload()`.
  `set_checked` seul ignore les valeurs absentes (pas de création).
- `_reset_genres` → `genre_picker.set_checked([])` + `reload()`.

### Intégration catalogue (`pitare/ui/catalogue.py`, onglets Films/Séries)
- Remplacer `adv_genre_mode` + `adv_genre_list` par
  `self.adv_genre_picker = GenrePicker("catalog.adv.genres",
      [("catalog.adv.mode.or", "|"), ("catalog.adv.mode.and", ",")])` ;
  `adv_genre_picker.changed.connect(self._apply_advanced)`.
- `_on_genres` (ligne ~448) peuple toujours la combo mono `genre_filter` (inchangée) ET
  `adv_genre_picker.set_genres(...)` (au lieu de `adv_genre_list`).
- `_advanced_genre_ids()` (ligne ~546) → `self.adv_genre_picker.checked()`.
- `_advanced_params()` (ligne ~556) : `sep = self.adv_genre_picker.mode() or "|"`.
- `_set_checked_genres(ids, mode=None)` (ligne 530, wrapper compatibilité tests) →
  `adv_genre_picker.set_checked(ids)` + `set_mode(mode)` si mode donné.
- La connexion `adv_genre_mode.currentIndexChanged` (ligne 309) disparaît (remplacée par `changed`).

### Hors scope
La combo mono-genre `genre_filter` de la barre catalogue reste une combo (un seul genre).
Pas de champ de recherche dans le picker (~20 genres TMDB tiennent en wrap dans le volet 320 px).
Pas de drag, pas de « créer un genre » à la volée.

### i18n
Aucune clé nouvelle (réutilise `catalog.adv.mode.*`, `anime.filter.genre.mode.*`, labels existants).

## Tests
- Nouveau `tests/test_ui_genre_picker.py` (offscreen) : toggle chip → `changed` émis + `checked()` ;
  set_genres/set_checked/set_mode programmatiques → aucun signal ; segmented exclusif
  (2 modes, un seul checked) ; `mode()`/`set_mode()` ; chips `chipSoft` checkable présentes.
- Maj `tests/test_ui_anime_tab.py` : `genre_list` → `genre_picker` (tests `_set_checked_genres`
  lignes 468/473, filtres genres, TMDB genre ids) ; `test_multi_genre_include_and_exclude` adapté.
- Maj `tests/test_ui_catalogue.py` : `adv_genre_list` → `adv_genre_picker` (tests `_set_checked_genres`
  lignes 529/553, `_advanced_params` with_genres OU/ET).
- `test_design_tokens.py` inchangé, vert.

## Captures
`scripts/capture_screenshots.py` : re-générer `07i-anime-filter-drawer.png` (anime, volet filtres
ouvert avec le picker chips + segmented), `07g-films-advanced.png` / `07h-series-advanced-fallback.png`
(catalogue, panneau avancé ouvert avec le picker). Vérification visuelle, commit des PNG.

## Critères d'acceptation
1. Plus aucun `QListWidget` à checkboxes pour les genres (anime + catalogue avancé) ; un seul
   composant `GenrePicker` réutilisé aux deux endroits.
2. Sélection visible en permanence (chips `chipSoft:checked`), mode ET/OU en segmented 2 boutons.
3. Les requêtes (AniList `genre_in`/`genre_not_in`, discover `with_genres` sep OU/ET, TMDB anime)
   reçoivent exactement les genres cochés — tests à jour et verts.
4. Tests background chunkés verts, captures à jour et vérifiées, rebuild exe TOUT EST VERT.
