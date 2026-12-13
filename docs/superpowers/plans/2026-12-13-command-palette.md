# Command palette Ctrl+K — fond translucide, clavier, lignes enrichies — Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Corriger le fond transparent de la palette sur Win11 (cause racine mesurée), navigation clavier complète depuis le champ (↑/↓ wrap, Home/End, PgUp/PgDn, auto-sélection, survol), lignes de résultats enrichies (vignette poster 32 px ou icône de type + sous-ligne type·année / qualité·seeds·taille), header « Résultats », état vide, footer d'indices clavier.

**Architecture:** `CommandPalette` peint elle-même son fond quand `WA_TranslucentBackground` (même pattern que `MainWindow.paintEvent`, cause racine prouvée par sonde plateforme réelle : 100 % alpha=0 sans paintEvent, 0 % avec). Un `eventFilter` sur le `QLineEdit` gère la navigation (le QLineEdit n'avale pas ↑/↓ mais rien ne les traitait). Les lignes passent en `setItemWidget(PaletteRow)` (vignette `ThumbnailLoader` partagée avec `search_tab`, clé `poster:{tmdb_id}`, rôle `UserRole+1`). i18n fr+en : `palette.footer.hints`, `kind.anime`.

**Tech Stack:** PySide6, `py -3.12`, pytest chunkés background, captures offscreen, `scripts/rebuild_all.py`.

**Fait mesuré (sonde `C:\Users\hz230\.vibe\tmp\probe_palette_bg3.py`, plateforme réelle Windows, stylesheet mica) :** `QDialog` + `WA_TranslucentBackground` sans paintEvent → 100 % pixels alpha=0 ; `WA_StyledBackground` seul → idem ; paintEvent explicite → 0 %. Le QSS ne peint pas le fond d'une top-level translucide.

---

## File map

- Modify: `pitare/ui/command_palette.py` (paintEvent, eventFilter, PaletteRow, _add_item, _on_done/_on_partial, empty state, footer)
- Modify: `pitare/ui/theme.py` (QSS `#paletteFooter`, item paletteList padding)
- Modify: `pitare/i18n.py` (+`palette.footer.hints`, +`kind.anime` fr/en)
- Modify: `tests/test_ui_command_palette.py` (+5 tests)
- Modify: `CHANGELOG.md`, captures `docs/screenshots/20-command-palette.png`
- Run: tests chunkés background → captures → `rebuild_all.py` → commit + push

---

### Task 1: Test RED du fond translucide + fix paintEvent

**Files:** Modify `tests/test_ui_command_palette.py`, Modify `pitare/ui/command_palette.py`

- [ ] **Step 1: test** (ajouter à `tests/test_ui_command_palette.py`) :

```python
def test_palette_paints_own_background_when_translucent(app, window):
    """Régression fond transparent (win32 WA_TranslucentBackground) : la palette peint
    elle-même son fond — même sans aucune règle QSS de fond sur le dialogue."""
    from PySide6.QtGui import QPixmap
    from pitare.ui.theme import stylesheet

    pal = CommandPalette(window)
    pal.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
    pal.resize(640, 460)
    pal.show()
    QTest.qWait(30)
    saved = app.styleSheet()
    try:
        app.setStyleSheet("QListWidget#paletteList { background: transparent; }")  # plus de fond QSS
        pm = QPixmap(pal.size())
        pal.render(pm)
        c = pm.toImage().pixelColor(pm.width() // 2, pm.height() // 2)
        assert c.alpha() > 0, "fond non peint : la palette doit peindre elle-même son fond translucide"
    finally:
        app.setStyleSheet(saved)
        pal.close()
```

- [ ] **Step 2: Run** → Expected FAIL (alpha == 0 sans paintEvent).
- [ ] **Step 3: fix** dans `CommandPalette` (imports `QPainter, QColor, QPainterPath`, `from .tokens import tokens`) :

```python
    def paintEvent(self, event) -> None:
        # win32 + WA_TranslucentBackground : le QSS ne peint PAS le fond d'une fenêtre
        # top-level translucide (mesuré : 100 % alpha=0 sans ce paintEvent, 0 % avec).
        # Même pattern que MainWindow.paintEvent : on peint fond + bordure + coins 14 px.
        if self.testAttribute(Qt.WidgetAttribute.WA_TranslucentBackground):
            s = self.main.settings
            t = tokens(s.theme, getattr(s, "accent_color", None), mica=bool(getattr(self.main, "_mica", False)))
            p = QPainter(self)
            p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            path = QPainterPath()
            path.addRoundedRect(self.rect().adjusted(0.5, 0.5, -0.5, -0.5), 14, 14)
            p.fillPath(path, QColor(t["surface"]))
            pen = QPen(QColor(t["border_strong"]))
            pen.setWidth(1)
            p.setPen(pen)
            p.drawPath(path)
            p.end()
        super().paintEvent(event)
```

- [ ] **Step 4: Run** → Expected PASS. Commit `fix(ui): palette — fond peint explicitement (win32 translucide, 100% alpha=0 mesuré sans paintEvent)`.

### Task 2: Navigation clavier (RED → GREEN)

**Files:** Modify `tests/test_ui_command_palette.py`, Modify `pitare/ui/command_palette.py`

- [ ] **Step 1: tests** :

```python
def test_palette_keyboard_navigation_from_edit(app, window):
    """↑/↓ depuis le champ déplacent la sélection (wrap-around), Home/End aux extrémités."""
    pal = CommandPalette(window)
    pal.show()
    QTest.qWait(30)
    pal.edit.setText("matrix")
    QTest.qWait(500)
    _wait_workers(pal)
    selectable = [i for i in range(pal.list.count())
                  if pal.list.item(i).flags() & Qt.ItemFlag.ItemIsSelectable]
    assert len(selectable) >= 2
    assert pal.list.currentRow() == selectable[0]  # 1er résultat auto-sélectionné
    QTest.keyClick(pal.edit, Qt.Key.Key_Down)
    assert pal.list.currentRow() == selectable[1]
    QTest.keyClick(pal.edit, Qt.Key.Key_Up)
    assert pal.list.currentRow() == selectable[0]
    QTest.keyClick(pal.edit, Qt.Key.Key_Up)  # wrap -> dernier
    assert pal.list.currentRow() == selectable[-1]
    QTest.keyClick(pal.edit, Qt.Key.Key_Down)  # wrap -> premier
    assert pal.list.currentRow() == selectable[0]
    QTest.keyClick(pal.edit, Qt.Key.Key_End)
    assert pal.list.currentRow() == selectable[-1]
    QTest.keyClick(pal.edit, Qt.Key.Key_Home)
    assert pal.list.currentRow() == selectable[0]
    pal.close()


def test_palette_hover_selects_row(app, window):
    pal = CommandPalette(window)
    pal.show()
    QTest.qWait(30)
    pal.edit.setText("matrix")
    QTest.qWait(500)
    _wait_workers(pal)
    target = None
    for i in range(pal.list.count()):
        if pal.list.item(i).flags() & Qt.ItemFlag.ItemIsSelectable:
            target = i
            break
    pal.list.itemEntered.emit(pal.list.item(target))
    assert pal.list.currentRow() == target
    pal.close()
```

- [ ] **Step 2: Run** → Expected FAIL (pas de eventFilter, pas d'auto-sélection).
- [ ] **Step 3: implémentation** dans `CommandPalette.__init__` : `self.edit.installEventFilter(self)`, `self.list.setMouseTracking(True)`, `self.list.itemEntered.connect(self._on_item_entered)` ; méthodes :

```python
    def eventFilter(self, obj, event):
        if obj is self.edit and event.type() == QEvent.Type.KeyPress:
            k = event.key()
            if k == Qt.Key.Key_Down:
                self._move_selection(+1); return True
            if k == Qt.Key.Key_Up:
                self._move_selection(-1); return True
            if k == Qt.Key.Key_PageDown:
                self._move_selection(+10); return True
            if k == Qt.Key.Key_PageUp:
                self._move_selection(-10); return True
            if k == Qt.Key.Key_Home:
                self._select_row(self._first_selectable()); return True
            if k == Qt.Key.Key_End:
                self._select_row(self._last_selectable()); return True
        return super().eventFilter(obj, event)

    def _selectable(self, row):
        it = self.list.item(row)
        return it is not None and bool(it.flags() & Qt.ItemFlag.ItemIsSelectable)

    def _first_selectable(self):
        for i in range(self.list.count()):
            if self._selectable(i):
                return i
        return -1

    def _last_selectable(self):
        for i in range(self.list.count() - 1, -1, -1):
            if self._selectable(i):
                return i
        return -1

    def _select_row(self, row):
        if row >= 0:
            self.list.setCurrentRow(row)
            self.list.scrollToItem(self.list.item(row), QAbstractItemView.ScrollHint.PositionAtCenter)

    def _move_selection(self, step):
        n = self.list.count()
        if n == 0:
            return
        cur = self.list.currentRow()
        if cur == -1 or not self._selectable(cur):
            nxt = self._first_selectable() if step > 0 else self._last_selectable()
        else:
            nxt = cur + step
            while 0 <= nxt < n and not self._selectable(nxt):
                nxt += step
            if nxt < 0:
                nxt = self._last_selectable()   # wrap
            elif nxt >= n:
                nxt = self._first_selectable()  # wrap
        self._select_row(nxt)

    def _on_item_entered(self, item):
        row = self.list.row(item)
        if self._selectable(row):
            self.list.setCurrentRow(row)

    def _ensure_selection(self):
        if self.list.currentRow() == -1:
            self._select_row(self._first_selectable())
```

`_ensure_selection()` appelé à la fin de `_add_item`. Commit `feat(ui): palette — navigation clavier ↑/↓ wrap, Home/End, PgUp/PgDn, auto-sélection, survol`.

### Task 3: Lignes enrichies (vignette + sous-ligne) + état vide (RED → GREEN)

**Files:** Modify `pitare/ui/command_palette.py`, Modify `pitare/ui/theme.py`, Modify `pitare/i18n.py`, Modify `tests/test_ui_command_palette.py`

- [ ] **Step 1: tests** :

```python
def test_palette_rows_have_widget_thumb_and_sub(app, window):
    """Chaque résultat a un PaletteRow : titre + sous-ligne enrichie (type·année / q·seeds·taille)."""
    from pitare.ui.command_palette import PaletteRow
    pal = CommandPalette(window)
    pal.show()
    QTest.qWait(30)
    pal.edit.setText("matrix")
    QTest.qWait(500)
    _wait_workers(pal)
    seen_media = seen_torrent = False
    for i in range(pal.list.count()):
        item = pal.list.item(i)
        d = item.data(Qt.ItemDataRole.UserRole)
        if not isinstance(d, tuple):
            continue
        w = pal.list.itemWidget(item)
        assert isinstance(w, PaletteRow)
        if d[0] == "media":
            seen_media = True
            assert w.title_lbl.text() == "The Matrix"
            assert tr("kind.movie") in w.sub_lbl.text()  # sous-ligne = type (· année si dispo)
            assert item.data(Qt.ItemDataRole.UserRole + 1) == "poster:603"  # clé vignette
        elif d[0] == "torrent":
            seen_torrent = True
            assert "1080p" in w.sub_lbl.text() and "42" in w.sub_lbl.text()
    assert seen_media and seen_torrent
    pal.close()


def test_palette_empty_state(app, window, monkeypatch):
    from pitare.i18n import tr as _tr
    monkeypatch.setattr(window.client, "search", lambda q: [])
    monkeypatch.setattr(window.client, "search_torrents", lambda q, progress_cb=None: [])
    monkeypatch.setattr(window.search_tab, "_fetch_anime", lambda q: [])
    pal = CommandPalette(window)
    pal.show()
    QTest.qWait(30)
    pal.edit.setText("zzzzrien")
    QTest.qWait(500)
    _wait_workers(pal)
    QTest.qWait(100)
    texts = [pal.list.item(i).text() for i in range(pal.list.count())]
    assert _tr("palette.empty") in texts
    pal.close()
```

- [ ] **Step 2: Run** → Expected FAIL.
- [ ] **Step 3: implémentation** — `PaletteRow` + `_add_item` signé `(kind, payload, label, sub="", thumb_key=None, thumb_url=None, icon_name=None)`, header « Résultats » (`tr("palette.section.results")`) en tête des résultats, `_media_sub()` (kind.movie/show/anime · année), sous-ligne torrent `q · n seeds · format_size(size)`, état vide via `self._pending` (décrémenté dans `_on_done`, `_maybe_empty(query)` insère un item `NoItemFlags` avec `palette.empty` avant l'item « all »), connexion unique `self.main.search_tab.loader.loaded.connect(self._on_thumb)` dans `__init__`, `_on_thumb(key, pix)` pose `rounded_pixmap(pix, 32, 32, 8)` sur le `PaletteRow` concerné. i18n fr+en : `"kind.anime": "Animé" / "Anime"`, `"palette.footer.hints": "↑↓ naviguer · ↵ ouvrir · Échap fermer" / "↑↓ navigate · ↵ open · Esc close"`. QSS theme.py : `QLabel#paletteFooter {{ color: {t['faint']}; font-size: {ty['caption']}px; padding: 2px 10px 0px 10px; }}` et `QListWidget#paletteList::item {{ padding: 2px 4px; ... }}` (le row widget gère ses marges). Footer ajouté en bas du layout : `self.footer = QLabel(tr("palette.footer.hints")); self.footer.setObjectName("paletteFooter"); v.addWidget(self.footer)`.
- [ ] **Step 4: Run** → Expected PASS + parité i18n OK. Commit `feat(ui): palette — lignes enrichies (vignette poster/icône, sous-lignes), état vide, footer d'indices`.

### Task 4: Vérification globale

- [ ] **Step 1:** tests chunkés background (groupes : test_ui_command_palette, test_i18n, test_design_tokens, test_ui_tabs) — Expected « N passed » partout.
- [ ] **Step 2:** captures background : `QT_QPA_PLATFORM=offscreen QT_QPA_FONTDIR=/c/Windows/Fonts PYTHONPATH=/c/Users/hz230/dev/Pitare nohup py -3.12 scripts/capture_screenshots.py > /c/Users/hz230/.vibe/tmp/captures_palette.log 2>&1 &` — vérifier `20-command-palette.png` régénéré.
- [ ] **Step 3:** CHANGELOG.md (entrée Correctifs : fond palette win32 translucide + Ajouté : clavier/lignes enrichies/empty/footer) + commit docs.
- [ ] **Step 4:** `nohup py -3.12 scripts/rebuild_all.py > /c/Users/hz230/.vibe/tmp/rebuild_palette.log 2>&1 &` — Expected « TOUT EST VERT ».
- [ ] **Step 5:** commit final + `git push`.

---

## Self-review

- Spec coverage : fond KO → Task 1 (cause racine mesurée, test de régression) ; clavier → Task 2 ; lignes enrichies (thumbnail etc.) → Task 3 ; propositions sup. retenues : wrap-around, auto-sélection 1er résultat, survol→sélection, état vide, footer d'indices (YAGNI sur le reste : highlight du match, persistance de la requête — la section « Récent » couvre déjà la reprise). ✅
- Pas de placeholder : code exact fourni. Noms cohérents : `PaletteRow`, `_move_selection`, `_ensure_selection`, `UserRole+1` pour la clé vignette (le rôle UserRole reste le tuple `(kind, payload)` attendu par les tests existants). ✅
- Pièges : `palette.empty`/`palette.section.results` existaient mais n'étaient jamais utilisés (grep) → réutilisés ; `kind.anime` n'existait pas → ajouté fr+en ; restauration du stylesheet global dans le test de fond (fixture `app` module-scoped) ; tests/captures uniquement en background. ✅
