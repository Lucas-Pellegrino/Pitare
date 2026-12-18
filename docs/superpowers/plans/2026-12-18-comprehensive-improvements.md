# Pitare — Plan d Amélioration Complet

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Réduire la dette technique, améliorer l'UX et stabiliser l'application Pitare v0.5.3

**Architecture:** Refactoring incrémental par modules. Chaque tâche est indépendante et produit du code testable. Les splits de fichiers suivent le pattern MVC existant.

**Tech Stack:** Python 3.12, PySide6 (Qt Widgets), pytest, Git

---

## Vue d'ensemble des axes

| Axe | Priorité | Tâches | Effort |
|---|---|---|---|
| A. Dette de code (split fichiers gros) | P1 | 3 | Moyen |
| B. UX/UI polish | P1 | 5 | Faible |
| C. Bibliothèque (structure) | P2 | 4 | Moyen |
| D. Tests & CI | P2 | 3 | Faible |

**Note:** Les problèmes P0 critiques (QThread.terminate, JSON non atomique, QPixmap in threads, network in UI thread) ont déjà été corrigés dans le code actuel. Ce plan se concentre sur ce qui reste.

---

## Axe A — Dette de code : Split des fichiers >1300 lignes

### Task A1: Split `media_detail_page.py` (1735 lignes)

**Files:**
- Create: `pitare/ui/detail/hero_section.py`
- Create: `pitare/ui/detail/streams_list.py`  
- Create: `pitare/ui/detail/episode_selector.py`
- Create: `pitare/ui/detail/metadata_panel.py`
- Modify: `pitare/ui/media_detail_page.py`
- Test: `tests/test_ui_detail_components.py`

- [ ] **Step 1: Create `hero_section.py` — Hero banner component**

```python
# pitare/ui/detail/hero_section.py
from PySide6.QtWidgets import QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton
from PySide6.QtCore import Qt
from ..tokens import tokens, TYPE, SPACING

class HeroSection(QWidget):
    """Hero banner avec backdrop, poster, titre, meta, actions."""
    
    back_clicked = None  # Signal
    play_clicked = None  # Signal
    favorite_clicked = None  # Signal
    
    def __init__(self, parent=None):
        super().__init__(parent)
        self._setup_ui()
    
    def _setup_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        # TODO: Implement hero layout
        # - Back button + breadcrumb row
        # - Poster (120x180) + text block
        # - Title, meta, chips, synopsis, cast, actions
        pass
    
    def set_media(self, media: dict) -> None:
        """Update hero with media data."""
        pass
    
    def set_back_label(self, label: str) -> None:
        """Update back button label."""
        pass
```

- [ ] **Step 2: Create `streams_list.py` — Streams list component**

```python
# pitare/ui/detail/streams_list.py
from PySide6.QtWidgets import QWidget, QVBoxLayout, QTableWidget, QTableWidgetItem, QHeaderView
from PySide6.QtCore import Qt

class StreamsList(QWidget):
    """Table des streams avec tri, pagination, actions."""
    
    play_requested = None  # Signal(str) - URI
    queue_requested = None  # Signal(str) - URI
    
    def __init__(self, parent=None):
        super().__init__(parent)
        self._setup_ui()
    
    def _setup_ui(self):
        layout = QVBoxLayout(self)
        self.table = QTableWidget()
        self.table.setColumnCount(5)
        self.table.setHorizontalHeaderLabels(["Qualité", "Taille", "Seeders", "Source", "Actions"])
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        layout.addWidget(self.table)
    
    def set_streams(self, streams: list) -> None:
        """Populate table with streams data."""
        self.table.setRowCount(len(streams))
        for row, stream in enumerate(streams):
            # Populate each row
            pass
```

- [ ] **Step 3: Create `episode_selector.py` — Episode selector component**

```python
# pitare/ui/detail/episode_selector.py
from PySide6.QtWidgets import QWidget, QVBoxLayout, QListWidget, QListWidgetItem

class EpisodeSelector(QWidget):
    """Sélecteur d'épisode pour séries."""
    
    episode_selected = None  # Signal(int, int) - season, episode
    
    def __init__(self, parent=None):
        super().__init__(parent)
        self._setup_ui()
    
    def _setup_ui(self):
        layout = QVBoxLayout(self)
        self.list = QListWidget()
        layout.addWidget(self.list)
    
    def set_episodes(self, episodes: list) -> None:
        """Populate with episodes list."""
        pass
```

- [ ] **Step 4: Create `metadata_panel.py` — Metadata panel component**

```python
# pitare/ui/detail/metadata_panel.py
from PySide6.QtWidgets import QWidget, QVBoxLayout, QLabel, QHBoxLayout

class MetadataPanel(QWidget):
    """Panneau de métadonnées (titre, chips, synopsis, casting)."""
    
    def __init__(self, parent=None):
        super().__init__(parent)
        self._setup_ui()
    
    def _setup_ui(self):
        layout = QVBoxLayout(self)
        self.title_label = QLabel()
        self.meta_label = QLabel()
        self.synopsis_label = QLabel()
        self.synopsis_label.setWordWrap(True)
        layout.addWidget(self.title_label)
        layout.addWidget(self.meta_label)
        layout.addWidget(self.synopsis_label)
    
    def set_metadata(self, media: dict) -> None:
        """Update panel with media metadata."""
        pass
```

- [ ] **Step 5: Refactor `media_detail_page.py` to use new components**

Remplacer les sections inline par les composants :
```python
# Dans MediaDetailPage.__init__:
from .detail.hero_section import HeroSection
from .detail.streams_list import StreamsList
from .detail.episode_selector import EpisodeSelector
from .detail.metadata_panel import MetadataPanel

# Remplacer la construction UI inline par :
self.hero = HeroSection()
self.streams_list = StreamsList()
self.episode_selector = EpisodeSelector()
self.metadata_panel = MetadataPanel()
```

- [ ] **Step 6: Write tests for new components**

```python
# tests/test_ui_detail_components.py
import pytest
from PySide6.QtWidgets import QApplication
from pitare.ui.detail.hero_section import HeroSection
from pitare.ui.detail.streams_list import StreamsList

@pytest.fixture
def app():
    return QApplication.instance() or QApplication([])

def test_hero_section_creation(app):
    hero = HeroSection()
    assert hero is not None

def test_streams_list_creation(app):
    streams = StreamsList()
    assert streams is not None
    assert streams.table.columnCount() == 5
```

- [ ] **Step 7: Run tests**

Run: `pytest tests/test_ui_detail_components.py -v`
Expected: PASS

- [ ] **Step 8: Run full test suite**

Run: `pytest tests/ -q`
Expected: All tests PASS (793+ tests)

- [ ] **Step 9: Commit**

```bash
git add pitare/ui/detail/ pitare/ui/media_detail_page.py tests/test_ui_detail_components.py
git commit -m "refactor: split media_detail_page.py into detail/ components"
```

---

### Task A2: Split `search_tab.py` (1562 lignes)

**Files:**
- Create: `pitare/ui/search/filters_bar.py`
- Create: `pitare/ui/search/results_grid.py`
- Create: `pitare/ui/search/search_sections.py`
- Modify: `pitare/ui/search_tab.py`
- Test: `tests/test_ui_search_components.py`

- [ ] **Step 1: Create `filters_bar.py`**

```python
# pitare/ui/search/filters_bar.py
from PySide6.QtWidgets import QWidget, QHBoxLayout, QLineEdit, QComboBox, QLabel
from PySide6.QtCore import Signal

class FiltersBar(QWidget):
    """Barre de filtres pour la recherche (qualité, genre, année, note)."""
    
    filter_changed = Signal()
    
    def __init__(self, parent=None):
        super().__init__(parent)
        self._setup_ui()
    
    def _setup_ui(self):
        layout = QHBoxLayout(self)
        # Quality filter
        self.quality_combo = QComboBox()
        self.quality_combo.addItems(["Toutes", "1080p", "720p", "4K", "2160p"])
        # Genre filter  
        self.genre_combo = QComboBox()
        self.genre_combo.addItem("Tous les genres")
        # Year filter
        self.year_edit = QLineEdit()
        self.year_edit.setPlaceholderText("Année")
        # Rating filter
        self.rating_combo = QComboBox()
        self.rating_combo.addItems(["Toutes notes", "7+", "8+", "9+"])
        
        layout.addWidget(QLabel("Qualité:"))
        layout.addWidget(self.quality_combo)
        layout.addWidget(QLabel("Genre:"))
        layout.addWidget(self.genre_combo)
        layout.addWidget(self.year_edit)
        layout.addWidget(self.rating_combo)
        layout.addStretch()
    
    def get_filters(self) -> dict:
        """Return current filter values."""
        return {
            "quality": self.quality_combo.currentText(),
            "genre": self.genre_combo.currentText(),
            "year": self.year_edit.text(),
            "rating": self.rating_combo.currentText(),
        }
```

- [ ] **Step 2: Create `results_grid.py`**

```python
# pitare/ui/search/results_grid.py
from PySide6.QtWidgets import QWidget, QGridLayout
from ..card_grid import CardGrid

class ResultsGrid(QWidget):
    """Grille de résultats avec cards média."""
    
    card_clicked = None  # Signal
    
    def __init__(self, parent=None):
        super().__init__(parent)
        self.grid = CardGrid()
        layout = QGridLayout(self)
        layout.addWidget(self.grid)
        layout.setContentsMargins(0, 0, 0, 0)
    
    def set_results(self, results: list) -> None:
        """Populate grid with media results."""
        self.grid.set_cards(results)
```

- [ ] **Step 3: Create `search_sections.py`**

```python
# pitare/ui/search/search_sections.py
from PySide6.QtWidgets import QWidget, QVBoxLayout, QLabel

class SearchSections(QWidget):
    """Sections de résultats (Ma bibliothèque, Films & séries, Torrents)."""
    
    def __init__(self, parent=None):
        super().__init__(parent)
        self._setup_ui()
    
    def _setup_ui(self):
        layout = QVBoxLayout(self)
        # Container for collapsible sections
        pass
    
    def add_section(self, title: str, content: QWidget) -> None:
        """Add a collapsible section."""
        pass
```

- [ ] **Step 4: Refactor `search_tab.py`**

Remplacer les sections inline par les composants.

- [ ] **Step 5: Write tests**

```python
# tests/test_ui_search_components.py
import pytest
from PySide6.QtWidgets import QApplication
from pitare.ui.search.filters_bar import FiltersBar

@pytest.fixture
def app():
    return QApplication.instance() or QApplication([])

def test_filters_bar_creation(app):
    bar = FiltersBar()
    assert bar is not None
    filters = bar.get_filters()
    assert "quality" in filters
    assert "genre" in filters
```

- [ ] **Step 6-9: Run tests, full suite, commit**

---

### Task A3: Split `main_window.py` (1365 lignes)

**Files:**
- Create: `pitare/ui/main/playback_controller.py`
- Create: `pitare/ui/main/library_controller.py`
- Create: `pitare/ui/main/daemon_monitor.py`
- Modify: `pitare/ui/main_window.py`
- Test: `tests/test_ui_main_controllers.py`

- [ ] **Step 1: Create `playback_controller.py`**

```python
# pitare/ui/main/playback_controller.py
from PySide6.QtCore import QObject, Signal, QTimer

class PlaybackController(QObject):
    """Contrôle la lecture (mpv/VLC), mini-player, file d'attente."""
    
    state_changed = Signal(str)  # playing, paused, stopped
    progress_changed = Signal(float)  # 0.0-1.0
    
    def __init__(self, player, parent=None):
        super().__init__(parent)
        self.player = player
        self._setup_timers()
    
    def _setup_timers(self):
        self.progress_timer = QTimer()
        self.progress_timer.timeout.connect(self._on_progress_tick)
        self.progress_timer.start(2000)  # 2s
    
    def play(self, uri: str, title: str) -> None:
        """Start playback of a URI."""
        pass
    
    def pause(self) -> None:
        pass
    
    def stop(self) -> None:
        pass
    
    def _on_progress_tick(self) -> None:
        """Update progress and record to library."""
        pass
```

- [ ] **Step 2: Create `library_controller.py`**

```python
# pitare/ui/main/library_controller.py
from PySide6.QtCore import QObject, Signal

class LibraryController(QObject):
    """Gère la bibliothèque (works, history, favorites)."""
    
    library_changed = Signal()
    
    def __init__(self, library, parent=None):
        super().__init__(parent)
        self.library = library
    
    def add_to_library(self, media_key: str, metadata: dict) -> None:
        pass
    
    def toggle_favorite(self, media_key: str) -> None:
        pass
    
    def get_resumable(self) -> list:
        """Return entries with 0.02 < progress < 0.98."""
        return self.library.resumable_entries()
```

- [ ] **Step 3: Create `daemon_monitor.py`**

```python
# pitare/ui/main/daemon_monitor.py
from PySide6.QtCore import QObject, Signal, QTimer

class DaemonMonitor(QObject):
    """Monitore la santé du daemon Elementum."""
    
    health_changed = Signal(bool)  # True = online
    
    def __init__(self, client, parent=None):
        super().__init__(parent)
        self.client = client
        self._setup_timer()
    
    def _setup_timer(self):
        self.health_timer = QTimer()
        self.health_timer.timeout.connect(self._check_health)
        self.health_timer.start(5000)  # 5s
    
    def _check_health(self) -> None:
        """Ping daemon health endpoint."""
        pass
```

- [ ] **Step 4: Refactor `main_window.py`**

Extraire la logique de playback, library et daemon monitoring vers les controllers.

- [ ] **Step 5-8: Tests, full suite, commit**

---

## Axe B — UX/UI Polish

### Task B1: Fix toast overflow (AUDIT-UIUX-2 A2)

**Files:**
- Modify: `pitare/ui/toasts.py`
- Test: `tests/test_ui_toasts.py`

- [ ] **Step 1: Write failing test for toast overflow**

```python
# tests/test_ui_toasts.py
def test_toast_does_not_overflow(parent_width=1200):
    from pitare.ui.toasts import ToastManager
    manager = ToastManager()
    # Simulate parent window width
    manager.set_parent_width(parent_width)
    toast = manager.push("Very long message that should not overflow the window " * 5)
    assert toast.width() <= parent_width
    assert toast.x() + toast.width() <= parent_width
```

- [ ] **Step 2: Fix toast width capping**

Dans `toasts.py`, ajouter un cap de largeur basé sur la fenêtre parent :
```python
def push(self, message: str, kind: str = "info") -> None:
    toast = Toast(message, kind)
    parent_width = self.parent_widget.width() if self.parent_widget else 800
    max_width = min(380, parent_width - 40)  # 20px margin each side
    toast.setFixedWidth(max_width)
    toast.setWordWrap(True)
    # ... rest of push logic
```

- [ ] **Step 3: Run test, commit**

---

### Task B2: Add debounce to Anime filters (AUDIT-UIUX M4)

**Files:**
- Modify: `pitare/ui/anime_tab.py`
- Test: `tests/test_ui_anime_tab.py`

- [ ] **Step 1: Write failing test for debounce**

```python
def test_anime_filter_debounce():
    """Filter changes should be debounced, not trigger immediate reload."""
    from pitare.ui.anime_tab import AnimeTab
    tab = AnimeTab()
    # Simulate rapid text changes
    tab.year_filter.setText("2")
    tab.year_filter.setText("20")
    tab.year_filter.setText("202")
    tab.year_filter.setText("2024")
    # Should only trigger ONE reload after debounce delay
    # (test with QTimer singleshot)
    assert tab._reload_call_count == 0  # Not called yet
    # Wait for debounce
    QTest.qWait(500)
    assert tab._reload_call_count == 1  # Called once
```

- [ ] **Step 2: Add QTimer debounce**

Dans `anime_tab.py`, ajouter un debounce sur les filtres texte :
```python
from PySide6.QtCore import QTimer

# In __init__:
self._filter_debounce = QTimer()
self._filter_debounce.setSingleShot(True)
self._filter_debounce.setInterval(400)  # 400ms
self._filter_debounce.timeout.connect(self._reload)

# Connect textChanged to debounce instead of direct reload:
self.year_filter.textChanged.connect(self._on_filter_text_changed)
self.tag_filter.textChanged.connect(self._on_filter_text_changed)

def _on_filter_text_changed(self, text: str) -> None:
    self._filter_debounce.stop()
    self._filter_debounce.start()
```

- [ ] **Step 3: Run test, commit**

---

### Task B3: Fix double search field (AUDIT-UIUX-2 A1)

**Files:**
- Modify: `pitare/ui/search_tab.py`
- Modify: `pitare/ui/sidebar.py` (if needed)
- Test: `tests/test_ui_search_tab.py`

- [ ] **Step 1: Identify and remove duplicate search field**

Le champ de recherche global est dans la sidebar/topbar. Le champ interne de SearchTab doit être supprimé.

Dans `search_tab.py`, supprimer ou désactiver le QLineEdit de recherche interne.

- [ ] **Step 2: Ensure Ctrl+F focuses global search**

Vérifier que Ctrl+F focus le champ de recherche global (sidebar).

- [ ] **Step 3: Test, commit**

---

### Task B4: Fix media type i18n (AUDIT-UIUX-2 A3)

**Files:**
- Modify: `pitare/ui/media_detail_page.py`
- Test: `tests/test_ui_media_detail.py`

- [ ] **Step 1: Verify i18n keys exist**

Les clés `kind.movie` et `kind.show` existent déjà dans `i18n.py` (lignes 208-209, 689-690).

- [ ] **Step 2: Use i18n in media_detail_page**

Remplacer l'affichage brut de `media_type` par la traduction :
```python
# Avant (ligne ~961):
kind = "show" if media.media_type in SHOW_TYPES else "movie"
# Label affiché: kind (brut)

# Après:
from ..i18n import tr
kind_key = "kind.show" if media.media_type in SHOW_TYPES else "kind.movie"
kind_label = tr(kind_key)
```

- [ ] **Step 3: Test, commit**

---

### Task B5: Fix singular/plural for seasons (AUDIT-UIUX-2 A4)

**Files:**
- Modify: `pitare/ui/media_detail_page.py`
- Modify: `pitare/i18n.py`
- Test: `tests/test_ui_media_detail.py`

- [ ] **Step 1: Add pluralization support**

Dans `i18n.py`, ajouter les formes singulier/pluriel :
```python
# FR
"seasons.count": "{n} saison",  # singulier
"seasons.count.plural": "{n} saisons",  # pluriel

# EN  
"seasons.count": "{n} season",
"seasons.count.plural": "{n} seasons",
```

- [ ] **Step 2: Use pluralization in media_detail_page**

```python
from ..i18n import tr_plural

season_count = len(seasons)
label = tr_plural("seasons.count", season_count, n=season_count)
```

- [ ] **Step 3: Test, commit**

---

## Axe C — Bibliothèque (structure)

### Task C1: Fix "épisode suivant" deadlock (AUDIT-4 A1)

**Files:**
- Modify: `pitare/ui/library_view.py`
- Modify: `pitare/ui/main_window.py`
- Test: `tests/test_ui_library_view.py`

- [ ] **Step 1: Write failing test**

```python
def test_next_episode_menu_without_cache():
    """Next episode menu should appear without pre-filled seasons cache."""
    from pitare.ui.library_view import LibraryView
    view = LibraryView()
    # No _seasons_cache pre-filled
    assert not hasattr(view, '_seasons_cache') or view._seasons_cache == {}
    # Trigger context menu
    # Menu should contain "next_episode" action
    # (requires fetching seasons from daemon)
```

- [ ] **Step 2: Fix library_view to fetch seasons on demand**

Dans `library_view.py`, modifier `_build_context_menu` pour fetch les saisons si le cache est vide :
```python
def _build_context_menu(self, work: dict) -> QMenu:
    menu = QMenu()
    # ... existing actions ...
    
    # Add "next episode" if applicable
    if work.get("last_season") and work.get("last_episode"):
        # Fetch seasons if not cached
        if not self._seasons_cache.get(work["media_key"]):
            seasons = self._fetch_seasons(work["media_key"])
            self._seasons_cache[work["media_key"]] = seasons
        menu.addAction(tr("library.action.next_episode"), 
                        lambda: self._play_next_episode(work))
    return menu
```

- [ ] **Step 3: Test, commit**

---

### Task C2: Unify "reprendre" criteria (AUDIT-4 B3)

**Files:**
- Modify: `pitare/library.py`
- Modify: `pitare/ui/search_tab.py` (home "Reprendre")
- Modify: `pitare/ui/main_window.py` (toast)
- Modify: `pitare/ui/library_view.py` ("En cours")
- Test: `tests/test_library.py`

- [ ] **Step 1: Create unified `resumable_entries()` method**

Dans `library.py`, s'assurer que `resumable_entries()` est la seule source :
```python
def resumable_entries(self) -> list[dict]:
    """Return entries with 0.02 < progress < 0.98. Single source of truth."""
    result = []
    for uri, entry in self.data["history"].items():
        progress = entry.get("progress", 0.0)
        if 0.02 < progress < 0.98:
            result.append({"uri": uri, **entry})
    return result
```

- [ ] **Step 2: Update all consumers to use `resumable_entries()`**

Remplacer les trois définitions différentes par un appel unique à `resumable_entries()`.

- [ ] **Step 3: Test, commit**

---

### Task C3: Remove dead code (favoris v1, watched v1)

**Files:**
- Modify: `pitare/library.py`
- Modify: `pitare/ui/main_window.py`
- Test: `tests/test_library.py`

- [ ] **Step 1: Identify dead code**

Les zones `favorites` (v1) et `watched` (v1) dans `library.json` ne sont plus utilisées.

- [ ] **Step 2: Remove dead code paths**

Supprimer les méthodes `add_favorite`, `remove_favorite`, `mark_watched`, `is_watched` si elles ne sont plus appelées.

- [ ] **Step 3: Clean up i18n orphan keys**

Supprimer les ~15 clés i18n orphelines listées dans AUDIT-4 A4.

- [ ] **Step 4: Test, commit**

---

### Task C4: Persist queue

**Files:**
- Modify: `pitare/library.py`
- Modify: `pitare/ui/main_window.py`
- Modify: `pitare/ui/queue_panel.py`
- Test: `tests/test_library.py`

- [ ] **Step 1: Add queue to library schema**

Dans `library.py`, ajouter une zone `queue` :
```python
self.data = {"version": 3, "history": {}, "works": {}, "queue": []}
```

- [ ] **Step 2: Save/load queue**

Sauvegarder la file d'attente dans `library.json` à chaque modification.

- [ ] **Step 3: Test, commit**

---

## Axe D — Tests & CI

### Task D1: Add daemon lifecycle tests

**Files:**
- Create: `tests/test_daemon_lifecycle.py`

- [ ] **Step 1: Write daemon startup tests**

```python
def test_daemon_starts_when_not_running():
    """Daemon should start automatically if not reachable."""
    pass

def test_daemon_handles_crash():
    """Daemon should restart after crash."""
    pass
```

- [ ] **Step 2: Implement tests**

---

### Task D2: Fix flaky tests

**Files:**
- Modify: Multiple test files with `qWait` and deadlines

- [ ] **Step 1: Identify flaky tests**

Rechercher les tests avec `QTest.qWait()` ou des deadlines.

- [ ] **Step 2: Replace with proper async testing**

Utiliser `pytest-qt` ou des signaux pour synchroniser au lieu de `qWait`.

---

### Task D3: Reduce coupling to private methods

**Files:**
- Multiple test files (~200 refs to private methods)

- [ ] **Step 1: Identify tests using private methods**

```bash
grep -rn "_\w+" tests/ | grep -v "^#" | wc -l
```

- [ ] **Step 2: Refactor tests to use public API**

---

## Ordre d'exécution recommandé

1. **Axe A (Dette de code)** — Commence par A1 (media_detail_page.py)
2. **Axe B (UX/UI)** — Rapid wins, faible effort
3. **Axe C (Bibliothèque)** — Nécessite des changements structurels
4. **Axe D (Tests)** — À faire en parallèle ou après

## Critères de vérification

- [ ] Tous les tests passent (`pytest tests/ -q`)
- [ ] Pas de régression UI (captures d'écran régénérées)
- [ ] Fichiers < 1000 lignes chacun
- [ ] Couverture de tests maintenue ou augmentée
```

Maintenant je vais présenter ce plan à l'utilisateur pour validation avant de passer à l'implémentation.