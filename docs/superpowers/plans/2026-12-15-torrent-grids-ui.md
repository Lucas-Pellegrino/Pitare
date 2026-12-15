# Torrent Grids UI Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Améliorer les grilles de résultats torrents (table des streams de la fiche détail + recherche) selon la spec `docs/superpowers/specs/2026-12-15-torrent-grids-ui-design.md` : lisibilité (badges qualité, pastilles seeders, ligne recommandée), actions/filtres (menu contextuel enrichi, filtres combinables, états loading/empty), structure (groupage par provider, colonnes masquables persistées).

**Architecture:** Toute la logique de filtrage/tri/groupage vit dans des fonctions pures testables de `pitare/ui/rows.py` ; `media_detail_page.py` ne fait que brancher ces fonctions sur les widgets Qt. Le style passe exclusivement par les tokens (`pitare/ui/tokens.py`) et les sélecteurs de propriétés QSS déjà prévus (`#chip`, `quality=`, `recommended=`, états seeders). i18n via `tr()` avec clés fr+en strictement en parité. Un commit par lot (A → B → C).

**Tech Stack:** PySide6 (Qt Widgets, QTableWidget), pytest (runs chunkés uniquement, `QT_QPA_PLATFORM=offscreen py -3.12 -m pytest <fichier> -q`), i18n maison `pitare/i18n.py` (`tr(key)`), design tokens `pitare/ui/tokens.py`, QSS `pitare/ui/theme.py`.

---

## File Structure

- `pitare/ui/rows.py` — fonctions pures : `quality_tier()`, `seeders_health()`, `seeders_per_go()`, `size_bucket()`, `filter_streams()`, `group_streams_by_provider()`. Aujourd'hui : `NumericTableItem`, `RowWidget`.
- `tests/test_streams_grid.py` — **créé** : tests des fonctions pures + tests UI légers (offscreen).
- `pitare/ui/media_detail_page.py` — branchement UI : `_render_streams_table` (ligne ~1227), `_filtered_streams` (~1213), `_on_streams_context_menu` (~1375), barre `streams_filters` (~246-270). La table garde ses 7 colonnes (col 6 = rang caché) ; une 8ᵉ colonne « actions » est ajoutée en Lot B.
- `pitare/ui/theme.py` — QSS : sélecteurs `QLabel#chip[quality="4k"]`, pastilles seeders, `[recommended="true"]`, hover actions.
- `pitare/ui/tokens.py` — aucune valeur en dur hors tokens ; si une couleur manque, l'ajouter ici.
- `pitare/i18n.py` — nouvelles clés fr+en (parité testée par le test i18n existant).
- `pitare/config.py` — `Settings` gagne `streams_columns: list` (persisté via `load_settings`/`save_settings`).
- `pitare/providers/policy.py` — réutilisé pour « exclure ce provider » (ajout d'une entrée dans `disabled_providers` via le mécanisme existant).
- `scripts/capture_screenshots.py` — à relancer après les modifs UI, captures commitées.

**Règles globales (AGENTS.md) :** `py -3.12` (pas de `python3`) ; pytest par fichier/chunk uniquement, jamais de run full ; `QT_QPA_PLATFORM=offscreen` pour les tests UI ; tests de menu contextuel en appelant le helper directement, jamais `QMenu.exec` ; i18n fr+en obligatoires ; `tests/test_design_tokens.py` doit rester vert ; captures régénérées après toute modif de `pitare/ui/**`.

---

## LOT A — Lisibilité (badges qualité, pastilles seeders, ligne recommandée)

### Task A1: fonctions pures de lisibilité dans `rows.py`

**Files:**
- Modify: `pitare/ui/rows.py`
- Create: `tests/test_streams_grid.py`

- [ ] **Step 1: Write the failing test**

```python
# tests/test_streams_grid.py
"""Tests des fonctions pures de la grille de streams (lots A/B/C)."""
from pitare.ui.rows import (
    quality_tier, seeders_health, seeders_per_go, size_bucket,
)


def test_quality_tier():
    assert quality_tier("1080p WEB-DL") == "1080p"
    assert quality_tier("720p HDTV") == "720p"
    assert quality_tier("2160p 4K UHD") == "4k"
    assert quality_tier("4K") == "4k"
    assert quality_tier("") == "other"
    assert quality_tier("DVDRip") == "other"


def test_seeders_health_seuils_alignes_chip_10():
    assert seeders_health(150) == "ok"
    assert seeders_health(100) == "ok"
    assert seeders_health(99) == "warn"
    assert seeders_health(10) == "warn"
    assert seeders_health(9) == "low"
    assert seeders_health(0) == "low"


def test_seeders_per_go():
    go = 1024 ** 3
    assert seeders_per_go(2 * go, 100) == 50.0
    assert seeders_per_go(0, 100) is None
    assert seeders_per_go(-1, 100) is None


def test_size_bucket():
    mo = 1024 ** 2
    assert size_bucket(300 * mo) == "<500 Mo"
    assert size_bucket(500 * mo) == "500 Mo-2 Go"
    assert size_bucket(2 * 1024 * mo) == "500 Mo-2 Go"
    assert size_bucket(2 * 1024 * mo + 1) == ">2 Go"
    assert size_bucket(0) == "<500 Mo"
```

- [ ] **Step 2: Run test to verify it fails**

Run: `QT_QPA_PLATFORM=offscreen py -3.12 -m pytest tests/test_streams_grid.py -q`
Expected: FAIL (ImportError: cannot import name 'quality_tier')

- [ ] **Step 3: Write minimal implementation** (append to `pitare/ui/rows.py`)

```python
SIZE_BUCKETS = ("<500 Mo", "500 Mo-2 Go", ">2 Go")


def quality_tier(quality: str) -> str:
    """Normalise une chaîne qualité en '4k' | '1080p' | '720p' | 'other'."""
    q = (quality or "").lower()
    if "2160" in q or "4k" in q:
        return "4k"
    if "1080" in q:
        return "1080p"
    if "720" in q:
        return "720p"
    return "other"


def seeders_health(seeders: int) -> str:
    """3 états ; seuils alignés avec le chip 'Seeders >= 10' (>=10 visible)."""
    if seeders >= 100:
        return "ok"
    if seeders >= 10:
        return "warn"
    return "low"


def seeders_per_go(size: int, seeders: int) -> float | None:
    """Densité de seeders par Go (santé du swarm), None si taille inconnue."""
    if not size or size <= 0:
        return None
    return seeders / (size / (1024 ** 3))


def size_bucket(size: int) -> str:
    gb = (size or 0) / (1024 ** 3)
    if gb < 0.5:
        return SIZE_BUCKETS[0]
    if gb <= 2:
        return SIZE_BUCKETS[1]
    return SIZE_BUCKETS[2]
```

- [ ] **Step 4: Run test to verify it passes**

Run: `QT_QPA_PLATFORM=offscreen py -3.12 -m pytest tests/test_streams_grid.py -q`
Expected: PASS (4 tests)

- [ ] **Step 5: Commit**

```bash
git add tests/test_streams_grid.py pitare/ui/rows.py
git commit -m "feat(streams-grid lot A): fonctions pures qualité/santé seeders + tests

Generated by Mistral Vibe.
Co-Authored-By: Mistral Vibe <vibe@mistral.ai>"
```

### Task A2: badge qualité en chip coloré (colonne Qualité)

**Files:**
- Modify: `pitare/ui/media_detail_page.py` (~1263, boucle de `_render_streams_table`)
- Modify: `pitare/ui/theme.py` (ajout sélecteurs `QLabel#chip[quality=...]`)
- Modify: `pitare/ui/tokens.py` (si besoin d'un token warn/ok — vérifier d'abord, réutiliser `success`/`warning` existants)
- Modify: `pitare/i18n.py` (clé `streams.recommended` pour Lot A3 en même temps, fr+en)
- Test: `tests/test_ui_media_detail.py` (test offscreen : le widget de la cellule qualité a objectName `chip` et property `quality`)

- [ ] **Step 1: Write the failing test** (dans `tests/test_ui_media_detail.py`, style existant du fichier — instancier la page offscreen comme les tests existants, peupler `page.streams` avec 3 `TorrentResult` de qualités 4K/1080p/720p, appeler `page._render_streams_table()`, puis lire le widget cellule col 2)

```python
def test_quality_cell_is_chip_with_property(qtbot):
    page = _make_detail_page(qtbot)  # helper existant du fichier
    page._view = "streams"
    page.streams = [
        TorrentResult(title="a", uri="magnet:?xt=1", quality="2160p 4K", size=4 * 1024**3, seeders=200, source="X"),
        TorrentResult(title="b", uri="magnet:?xt=2", quality="1080p", size=2 * 1024**3, seeders=50, source="X"),
    ]
    page._render_streams_table()
    w = page.streams_table.cellWidget(0, 2)
    assert w is not None and w.objectName() == "chip"
    assert w.property("quality") == "4k"
    w1 = page.streams_table.cellWidget(1, 2)
    assert w1.property("quality") == "1080p"
```

- [ ] **Step 2:** Run `QT_QPA_PLATFORM=offscreen py -3.12 -m pytest tests/test_ui_media_detail.py -q -k quality_cell` → FAIL
- [ ] **Step 3:** Dans `_render_streams_table`, remplacer `self.streams_table.setItem(row, 2, QTableWidgetItem(stream.quality or "-"))` par :

```python
            from .rows import quality_tier
            q_label = QLabel(stream.quality or "-")
            q_label.setObjectName("chip")
            q_label.setProperty("quality", quality_tier(stream.quality))
            q_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
            self.streams_table.setCellWidget(row, 2, q_label)
```

Et dans `pitare/ui/theme.py`, ajouter (couleurs depuis `tokens` uniquement — le QSS est généré depuis les tokens, voir pattern existant des chips) :

```css
QLabel#chip[quality="4k"] { background: <accent>; color: <on-accent>; border-radius: 6px; padding: 2px 8px; font-weight: 600; }
QLabel#chip[quality="1080p"] { background: <accent-soft>; color: <accent>; border-radius: 6px; padding: 2px 8px; }
QLabel#chip[quality="720p"], QLabel#chip[quality="other"] { background: <surface-2>; color: <text-muted>; border-radius: 6px; padding: 2px 8px; }
```

- [ ] **Step 4:** Run `QT_QPA_PLATFORM=offscreen py -3.12 -m pytest tests/test_ui_media_detail.py -q` et `QT_QPA_PLATFORM=offscreen py -3.12 -m pytest tests/test_design_tokens.py -q` → PASS
- [ ] **Step 5: Commit** `feat(streams-grid lot A): badge qualité en chip coloré (4K plein / 1080p soft / neutre)`

### Task A3: pastille seeders 3 états + tooltip santé + ligne recommandée

**Files:**
- Modify: `pitare/ui/media_detail_page.py` (`_render_streams_table` : cellules seeders col 4, bordure ligne rank 0)
- Modify: `pitare/ui/theme.py` (sélecteurs `QLabel#seedDot[state=...]`, `QTableWidget::item[recommended="true"]` — préférer property sur les items de la ligne)
- Modify: `pitare/i18n.py` (clés fr+en : `streams.recommended` = « Recommandé » / "Recommended", `streams.seeders_health_tooltip` avec `{ratio}` = « {ratio:.1f} seeders/Go » / "{ratio:.1f} seeders/GB")
- Test: `tests/test_streams_grid.py` (assertions sur les properties/state du widget cellule)

- [ ] **Step 1:** failing test — seeders cell widget `QLabel#seedDot` avec `property("state")` == `seeders_health(...)`, tooltip contient le ratio quand dispo, item col 0 de la ligne rank 0 a `property("recommended") == "true"`.
- [ ] **Step 2:** run → FAIL
- [ ] **Step 3:** implémentation dans `_render_streams_table` :

```python
            from .rows import seeders_health, seeders_per_go
            dot = QLabel(str(stream.seeders))
            dot.setObjectName("seedDot")
            dot.setProperty("state", seeders_health(stream.seeders or 0))
            dot.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            ratio = seeders_per_go(stream.size, stream.seeders or 0)
            if ratio is not None:
                dot.setToolTip(tr("streams.seeders_health_tooltip").format(ratio=ratio))
            self.streams_table.setCellWidget(row, 4, dot)
            if rank == 0:
                for c in range(self.streams_table.columnCount()):
                    it = self.streams_table.item(row, c)
                    if it is not None:
                        it.setData(Qt.ItemDataRole.UserRole + 1, "true")  # marqueur interne
                title.setProperty("recommended", "true")
                title.setData(Qt.ItemDataRole.UserRole + 1, "true")
```

QSS : `QLabel#seedDot[state="ok"] { color: <success>; font-weight:600; }` / `[state="warn"] { color: <warning>; }` / `[state="low"] { color: <text-muted>; }` ; bordure recommandée : `QTableWidget::item` ne supporte pas bien border-left — appliquer via `setItemDelegate` ou plus simple : property sur le widget titre + `QLabel#rowTitle`… **arbitrage validé en spec :** bordure via feuille de style dynamique sur la ligne : `self.streams_table.setProperty("recommendedRow", row)` ne marche pas en QSS par ligne ; utiliser à la place un `border-left: 3px solid <accent>` appliqué en peignant le fond de la cellule titre via un delegate minimal, OU plus simple et retenu : chip « Recommandé » dans la colonne Épisode/rang — **non**, spec dit bordure 3px. Implémentation retenue : `QTableWidget` + `setStyleSheet` ciblé impossible par ligne → utiliser `title.setBackground(QColor(accent))` trop fort ; solution finale : property `recommended` sur tous les items de la ligne + delegate :

```python
class RecommendedDelegate(QStyledItemDelegate):
    def paint(self, painter, option, index):
        if index.data(Qt.ItemDataRole.UserRole + 1) == "true":
            painter.fillRect(option.rect.left(), option.rect.top(), 3, option.rect.height(), QColor(accent))
        super().paint(painter, option, index)
```

(appliquer `self.streams_table.setItemDelegateForColumn(0, RecommendedDelegate(self.streams_table))`).
- [ ] **Step 4:** run tests → PASS
- [ ] **Step 5: Commit** `feat(streams-grid lot A): pastille seeders 3 états, tooltip seeders/Go, ligne recommandée bordure accent`

### Task A4: commit du lot A + captures

- [ ] Régénérer les captures : `QT_QPA_PLATFORM=offscreen QT_QPA_FONTDIR=/c/Windows/Fonts py -3.12 scripts/capture_screenshots.py` puis commit `docs/screenshots/` avec `git add docs/screenshots && git commit -m "chore: captures régénérées (lot A grilles torrents)"`
- [ ] Vérification lot A : `QT_QPA_PLATFORM=offscreen py -3.12 -m pytest tests/test_streams_grid.py tests/test_ui_media_detail.py tests/test_design_tokens.py -q` → PASS

---

## LOT B — Actions & filtres

### Task B1: `filter_streams()` pur + tests

**Files:** Modify `pitare/ui/rows.py`, `tests/test_streams_grid.py`

- [ ] Step 1: failing tests :

```python
def test_filter_streams_combines_all_criteria():
    from pitare.daemon.client import TorrentResult
    from pitare.ui.rows import filter_streams
    streams = [
        TorrentResult(title="Ranma 1/2 S01E34 1080p", uri="magnet:?xt=1", quality="1080p", size=1500 * 1024**2, seeders=120, source="LimeTorrents"),
        TorrentResult(title="Ranma 1/2 S01E34 720p", uri="magnet:?xt=2", quality="720p", size=700 * 1024**2, seeders=30, source="RuTor"),
        TorrentResult(title="Autre série E34 1080p", uri="magnet:?xt=3", quality="1080p", size=3 * 1024**3, seeders=5, source="LimeTorrents"),
    ]
    out = filter_streams(streams, text="ranma", quality="1080p", min_seeders=10)
    assert [s.uri for s in out] == ["magnet:?xt=1"]
    out = filter_streams(streams, exclude="autre", size_bucket=">2 Go")
    assert [s.uri for s in out] == ["magnet:?xt=3"]
    out = filter_streams(streams, providers=["RuTor"])
    assert [s.uri for s in out] == ["magnet:?xt=2"]
    assert filter_streams(streams) == streams  # aucun critère = tout
```

- [ ] Step 2: run → FAIL (ImportError)
- [ ] Step 3: implementation dans `rows.py` :

```python
def filter_streams(streams, text="", exclude="", size_bucket_label="", providers=None, quality="", min_seeders=0):
    """Filtre combinable (ET) sur une liste de TorrentResult. text/exclude : match
    insensible à la casse sur le titre ; providers : liste de sources à GARDER."""
    out = list(streams)
    t = (text or "").strip().lower()
    x = (exclude or "").strip().lower()
    if t:
        out = [s for s in out if t in (s.title or "").lower()]
    if x:
        out = [s for s in out if x not in (s.title or "").lower()]
    if size_bucket_label:
        out = [s for s in out if size_bucket(s.size) == size_bucket_label]
    if providers:
        out = [s for s in out if s.source in providers]
    if quality:
        out = [s for s in out if quality_tier(s.quality) == quality_tier(quality) and quality_tier(quality) != "other" or (quality.lower() in (s.quality or "").lower())]
    if min_seeders:
        out = [s for s in out if (s.seeders or 0) >= min_seeders]
    return out
```

- [ ] Step 4: run → PASS
- [ ] Step 5: commit `feat(streams-grid lot B): filter_streams() pur combinable + tests`

### Task B2: barre de filtres combinables (champ Filtrer, combo tailles, multi-select providers, champ Exclure)

**Files:** Modify `pitare/ui/media_detail_page.py` (barre `streams_filters` ~246-270 + `_filtered_streams` ~1213), `pitare/i18n.py` (clés fr+en `streams.filter.placeholder` « Filtrer… » / "Filter…", `streams.filter.exclude` « Exclure… » / "Exclude…", `streams.filter.size` « Taille » / "Size", `streams.filter.providers` « Sources » / "Sources")

- [ ] Step 1: test UI offscreen — saisir "ranma" dans le champ filtre réduit `_filtered_streams()` (appeler le setter du QLineEdit, vérifier résultat).
- [ ] Step 2: run → FAIL
- [ ] Step 3: ajouter dans la barre (après `seeds_chip`) : `QLineEdit` placeholder `tr("streams.filter.placeholder")` objectName `filterInput` ; `QLineEdit` placeholder `tr("streams.filter.exclude")` ; `QComboBox` tailles (`[""]+SIZE_BUCKETS`) ; `QComboBox` providers checkable (items = sources distinctes de `self.streams`, `setEditable(False)`, modèle avec `Qt.ItemIsUserCheckable`). Tous connectés à `self._render_streams_table()`. `_filtered_streams()` délègue à `filter_streams(...)` avec les valeurs des widgets + filtres qualité/seeders existants.
- [ ] Step 4: run tests → PASS
- [ ] Step 5: commit `feat(streams-grid lot B): filtres combinables (texte, exclure, taille, sources)`

### Task B3: menu contextuel enrichi (copier magnet, copier titre, ouvrir page provider, exclure provider)

**Files:** Modify `pitare/ui/media_detail_page.py` (`_on_streams_context_menu` ~1375), `pitare/i18n.py` (clés fr+en `ctx.copy_magnet`, `ctx.copy_title`, `ctx.open_provider_page`, `ctx.exclude_provider`), `pitare/providers/policy.py` (helper `exclude_provider(provider_id)` persisté dans `disabled_providers` via `save_settings`), test dans `tests/test_streams_grid.py` (appeler le helper de construction du menu directement, pas `QMenu.exec` — règle AGENTS.md : factoriser la construction du menu dans `_build_streams_context_menu(stream) -> QMenu` et tester ses actions).

- [ ] Step 1: failing test — `_build_streams_context_menu` retourne un QMenu dont les textes d'actions contiennent les 6 entrées.
- [ ] Step 2: run → FAIL
- [ ] Step 3: refactor `_on_streams_context_menu` en `_build_streams_context_menu(stream)` + exec ; actions : play, queue (existantes), separator, copier magnet (`QGuiApplication.clipboard().setText(stream.uri)`), copier titre, ouvrir page provider (`QDesktopServices.openUrl(QUrl(f"https://{provider_domain(stream.source)}"))` — mapping domaine via table dans policy.py, YAGNI : fallback = recherche web du nom), exclure ce provider (appelle `policy.exclude_provider` + `self._render_streams_table()`).
- [ ] Step 4: run → PASS
- [ ] Step 5: commit `feat(streams-grid lot B): menu contextuel enrichi (magnet, titre, page, exclure provider)`

### Task B4: colonne actions inline (play/queue, opacité hover)

**Files:** Modify `pitare/ui/media_detail_page.py` (création table ~219-245 : 8 colonnes, col 7 = actions ; `__init__` viewport `installEventFilter`), `pitare/ui/theme.py` (`QPushButton#rowAction { background: transparent; border: none; }` + opacité via `setStyleSheet` dynamique ou property `dimmed`), test offscreen.

- [ ] Steps TDD : test — `cellWidget(row, 7)` contient 2 QToolButton ; eventFilter HoverEnter sur viewport → opacité 1.0, HoverLeave → 0.35.
- [ ] Commit `feat(streams-grid lot B): actions play/queue inline, visibles au hover de la ligne`

### Task B5: états loading (skeletons) + empty « N sources indisponibles » + CTA Réessayer

**Files:** Modify `pitare/ui/media_detail_page.py`, `pitare/i18n.py` (clés fr+en `streams.loading` « Recherche en cours… » / "Searching…", `streams.empty_providers` « {n} sources indisponibles » / "{n} sources unavailable", `streams.retry` « Réessayer » / "Retry"), test.

- [ ] Steps TDD : pendant le streaming NDJSON avant 1ᵉʳ résultat → 5 lignes skeleton (delegate gris pulsing désactivé si `reduce_motion`) ; si 0 résultat ET télémétrie patch 0009 indique des providers en échec → label empty avec CTA Réessayer qui réémet la recherche.
- [ ] Commit `feat(streams-grid lot B): états loading skeleton + empty sources indisponibles + réessayer`

---

## LOT C — Structure

### Task C1: `group_streams_by_provider()` + lignes de groupe pliables

**Files:** Modify `pitare/ui/rows.py` (fonction pure), `pitare/ui/media_detail_page.py` (`_render_streams_table`), test.

- [ ] Step 1: failing test :

```python
def test_group_streams_by_provider_preserves_order():
    from pitare.daemon.client import TorrentResult
    from pitare.ui.rows import group_streams_by_provider
    streams = [TorrentResult(title="a", uri="u1", source="B"), TorrentResult(title="b", uri="u2", source="A"), TorrentResult(title="c", uri="u3", source="B")]
    assert group_streams_by_provider(streams) == [("B", [streams[0], streams[2]]), ("A", [streams[1]])]
```

- [ ] Step 2: run → FAIL ; Step 3: implementation (ordre de 1ʳᵉ apparition, dict ordonné) ; Step 4: PASS ; Step 5: commit.
- [ ] Step 6: UI — dans `_render_streams_table`, si `len(filtrés) > 15 and len(providers) > 2` ET tri utilisateur sur colonne rang (défaut) : insérer une ligne de groupe par provider (texte « Provider (n) », désactivée pour le tri, fond `surface-2`, property `group="true"`) ; clic sur la ligne groupe →plier/déplier via `setRowHidden`. Si l'utilisateur trie une autre colonne → mode plat (YAGNI sur le re-groupage).
- [ ] Step 7: run tests UI → PASS ; commit `feat(streams-grid lot C): groupage pliable par provider (>15 résultats, >2 sources)`

### Task C2: colonnes masquables (menu clic droit en-tête) + persistance `streams_columns`

**Files:** Modify `pitare/config.py` (`Settings.streams_columns: list = field(default_factory=lambda: ["title","episode","quality","size","seeders","source","actions"])`), `pitare/ui/media_detail_page.py` (clic droit header → menu checkable par colonne, `setColumnHidden`, sauvegarde via `save_settings`), `pitare/i18n.py` (clés `streams.columns` « Colonnes » / "Columns" + noms de colonnes fr+en), test (config round-trip + application au démarrage).

- [ ] Steps TDD : test config — `Settings().streams_columns` par défaut = 7 entrées ; save/load round-trip conserve une valeur modifiée. Test UI — décocher « Taille » dans le menu cache la colonne 3 et persiste.
- [ ] Commit `feat(streams-grid lot C): colonnes masquables persistées (streams_columns)`

---

## Final

- [ ] Run chunk tests : `QT_QPA_PLATFORM=offscreen py -3.12 -m pytest tests/test_streams_grid.py tests/test_ui_media_detail.py tests/test_design_tokens.py -q` puis `QT_QPA_PLATFORM=offscreen py -3.12 -m pytest tests/test_i18n.py -q` (parité fr/en) → PASS
- [ ] Captures : `QT_QPA_PLATFORM=offscreen QT_QPA_FONTDIR=/c/Windows/Fonts py -3.12 scripts/capture_screenshots.py` + commit
- [ ] Commit final du lot C ; l'exe n'est rebuildé que si demandé (`py -3.12 -m PyInstaller --clean --noconfirm pitare.spec` après `Stop-Process pitare,elementum`).
