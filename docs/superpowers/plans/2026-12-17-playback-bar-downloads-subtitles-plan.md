# Plan — Mini-barre 3 boutons, Téléchargements enrichi, picker sous-titres

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Remplacer le mini-lecteur par une mini-barre 3 boutons (réouvrir/kill/infos), faire de la vue Téléchargements le centre de contrôle de la lecture, et remplacer la sélection automatique de sous-titres par un picker des résultats triés par pertinence.

**Architecture:** Spec approuvée dans `docs/superpowers/specs/2026-12-17-playback-bar-downloads-subtitles-design.md`. `subtitles.py` gagne `search_subtitles()` (list_subtitles, sans télécharger) et `download_chosen()` (download_subtitles) ; `pick_subtitle`/`SubtitleDialog` supprimés. `mini_player.py` devient une barre 3 boutons. `downloads_view.py` gère la ligne « en lecture » (has_player), ses actions, le panneau détail et la file d'attente. `main_window.py` recâble le tout.

**Tech Stack:** PySide6, PySide6.QtTest/pytest, subliminal 2.8 (`core.list_subtitles(videos, languages) -> dict[Video, list[Subtitle]]`, `core.download_subtitles(subtitles)`), daemon Elementum (`/api/torrents` champ `has_player`, `/api/playback/{id}` champ `stream_url`).

**Règles projet :** i18n fr+en avec parité testée (`tests/test_i18n.py`) ; pytest UNIQUEMENT en background chunkés (~6 groupes, logs `C:\Users\hz230\.vibe\tmp\*.log`) ; `py -3.12` (pas `python3`) ; fichiers repo en CRLF (éditer via heredoc `py -3.12`) ; captures offscreen à régénérer après modif UI ; `tests/test_design_tokens.py` doit rester vert ; commit à chaque tâche.

---

## Task 1: `pitare/subtitles.py` — search_subtitles + download_chosen (TDD)

**Files:**
- Modify: `pitare/subtitles.py`
- Modify: `tests/test_subtitles.py`

- [ ] **Step 1: failing tests.** Dans `tests/test_subtitles.py`, supprimer les tests de `pick_subtitle` et ajouter :

```python
class FakeSub:
    def __init__(self, lang, score, provider="opensubtitles", hi=False, sid="1"):
        self.language = Language.fromietf(lang)
        self.score = score
        self.provider_name = provider
        self.hearing_impaired = hi
        self.id = sid
        self.content = b"1\n00:00:01,000 --> 00:00:02,000\nHi\n"

def test_sort_candidates_by_score_desc():
    from pitare.subtitles import sort_candidates
    subs = [FakeSub("fr", 60), FakeSub("fr", 88), FakeSub("en", 95)]
    out = sort_candidates(subs)
    assert [s.score for s in out] == [95, 88, 60]

def test_sort_candidates_filters_undemanded_languages():
    from pitare.subtitles import sort_candidates
    subs = [FakeSub("de", 99), FakeSub("fr", 60)]
    out = sort_candidates(subs, languages=["fr", "en"])
    assert [s.language.alpha2 for s in out] == ["fr"]

def test_search_subtitles_uses_list_subtitles_and_returns_sorted(monkeypatch, tmp_path):
    import pitare.subtitles as S
    calls = {}
    def fake_list_subtitles(videos, languages, **kw):
        video = next(iter(videos))
        calls["video_name"] = video.name
        calls["langs"] = sorted(l.alpha2 for l in languages)
        return {video: [FakeSub("en", 95), FakeSub("fr", 88), FakeSub("fr", 60)]}
    monkeypatch.setattr("subliminal.core.list_subtitles", fake_list_subtitles)
    out = S.search_subtitles("Some.Movie.2021.1080p", ["fr", "en"], tmp_path,
                             search_name="Some Movie 2021")
    assert calls["video_name"] == "Some Movie 2021"  # search_name prioritaire
    assert calls["langs"] == ["en", "fr"]
    assert [(s.language.alpha2, s.score) for s in out] == [("en", 95), ("fr", 88), ("fr", 60)]

def test_search_subtitles_falls_back_to_raw_name(monkeypatch, tmp_path):
    import pitare.subtitles as S
    seen = []
    def fake_list_subtitles(videos, languages, **kw):
        video = next(iter(videos))
        seen.append(video.name)
        return {video: [FakeSub("fr", 70)] if video.name == "Some.Movie.2021.1080p" else []}
    monkeypatch.setattr("subliminal.core.list_subtitles", fake_list_subtitles)
    out = S.search_subtitles("Some.Movie.2021.1080p", ["fr"], tmp_path,
                             search_name="Some Movie 2021")
    assert seen == ["Some Movie 2021", "Some.Movie.2021.1080p"]
    assert len(out) == 1

def test_download_chosen_writes_srt(monkeypatch, tmp_path):
    import pitare.subtitles as S
    def fake_download_subtitles(subs, **kw):
        for s in subs:
            s.content = b"1\n00:00:01,000 --> 00:00:02,000\nHello\n"
    monkeypatch.setattr("subliminal.core.download_subtitles", fake_download_subtitles)
    p = S.download_chosen(FakeSub("fr", 88, sid="42"), "Some.Movie.2021.1080p", tmp_path)
    assert p is not None and p.exists() and p.suffix == ".srt"
    assert b"Hello" in p.read_bytes()
```

- [ ] **Step 2:** run `py -3.12 -m pytest tests/test_subtitles.py -x -q` (background chunk) -> FAIL (ImportError sort_candidates/search_subtitles/download_chosen).
- [ ] **Step 3:** implémenter dans `pitare/subtitles.py` :

```python
def sort_candidates(found: list, languages: list[str] | None = None) -> list:
    """Trie par score décroissant ; si `languages` est donné, ne garde que ces langues."""
    wanted = {Language.fromietf(c).alpha2 for c in languages} if languages else None
    out = [s for s in found if wanted is None or (getattr(s, "language", None) is not None and s.language.alpha2 in wanted)]
    return sorted(out, key=lambda s: getattr(s, "score", 0) or 0, reverse=True)

def search_subtitles(video_name, languages, cache_dir, opensubtitles_username="", opensubtitles_password="", search_name=None) -> list:
    """Liste les sous-titres disponibles (SANS télécharger) via core.list_subtitles,
    triés par pertinence. Essaie search_name d'abord, puis le nom brut."""
    ...  # configurer subliminal.region comme download_subtitle ; Video.fromname sur chaque nom ; list_subtitles({video}, lang_set) ; agréger sort_candidates(found, languages)

def download_chosen(subtitle, video_name, cache_dir) -> Path | None:
    """Télécharge UN sous-titre choisi via core.download_subtitles et l'écrit en .srt."""
    ...  # download_subtitles([subtitle]) ; écrire subtitle.content ; target = cache_dir / f"{Path(video_name).stem}.{subtitle.language}.srt"
```

Supprimer `pick_subtitle` et `download_subtitle` (remplacés). Garder `subtitle_search_name` et `resolve_languages`.
- [ ] **Step 4:** run tests -> PASS.
- [ ] **Step 5:** commit `feat(subtitles): search_subtitles + download_chosen, tri par pertinence`.

## Task 2: `SubtitlePickerDialog` (remplace SubtitleDialog)

**Files:**
- Modify: `pitare/ui/subtitle_dialog.py` (devient le picker)
- Modify: `tests/test_ui_subtitle_dialog.py`
- i18n: `pitare/i18n.py` (fr + en)

- [ ] **Step 1: failing tests** (`tests/test_ui_subtitle_dialog.py`, fixture `app` de conftest) :

```python
def test_picker_lists_candidates_sorted_by_score(app):
    from pitare.ui.subtitle_dialog import SubtitlePickerDialog
    dlg = SubtitlePickerDialog([FakeSub("fr", 60, "opensubtitles"), FakeSub("en", 95, "addic7ed"), FakeSub("fr", 88, "opensubtitles")])
    rows = [(dlg.list.item(i).text(), dlg.list.item(i).data(Qt.UserRole)) for i in range(dlg.list.count())]
    assert [r[1].score for r in rows] == [95, 88, 60]  # tri pertinence
    assert dlg.list.currentRow() == 0  # meilleur pré-sélectionné

def test_picker_selected_returns_chosen_candidate(app):
    ... assert dlg.selected() is rows[1] candidate ...

def test_picker_none_option_and_remember(app):
    ... "Aucun sous-titre" -> selected() is None ; remember cochée -> flag True ...
```

- [ ] **Step 2:** run -> FAIL.
- [ ] **Step 3:** `SubtitlePickerDialog(QDialog)` : QListWidget (1 ligne par candidat : `"FR · opensubtitles · score 88 · HI"` + `Qt.UserRole` = le candidat), tri score desc, préselection row 0, item « Aucun sous-titre » (data None) en dernier, QCheckBox « Ne plus proposer au lancement », `selected() -> tuple[cand|None, remember: bool]`. Supprimer `SubtitleDialog` et `LANGS`.
- i18n nouvelles clés fr+en : `subtitle.pick.title`, `subtitle.pick.label`, `subtitle.pick.none`, `subtitle.pick.remember`, `subtitle.pick.col.lang/provider/score/hi` (ou format de ligne), `subtitle.pick.empty`. Supprimer `subtitle.ask.*`.
- [ ] **Step 4:** run tests + `tests/test_i18n.py` -> PASS.
- [ ] **Step 5:** commit `feat(ui): SubtitlePickerDialog (tri pertinence, aucun, ne-plus-demander)`.

## Task 3: mini-lecteur -> mini-barre 3 boutons

**Files:**
- Modify: `pitare/ui/mini_player.py`
- Modify: `tests/test_ui_mini_player.py`

- [ ] **Step 1: failing tests** (réécrire `tests/test_ui_mini_player.py`) :

```python
def test_mini_bar_has_three_action_buttons(app):
    from pitare.ui.mini_player import MiniPlayer
    m = MiniPlayer("dark")
    assert hasattr(m, "reopen_btn") and hasattr(m, "kill_btn") and hasattr(m, "info_btn")
    # plus aucun des anciens contrôles
    for old in ("prev_btn", "play_btn", "next_btn", "progress", "vol", "speed", "fs_btn", "queue_btn", "stop_btn"):
        assert not hasattr(m, old)

def test_reopen_button_emits(app): ...
def test_kill_button_emits(app): ...
def test_info_button_emits(app): ...
def test_reopen_disabled_when_no_session(app): m.set_reopen_enabled(False); assert not m.reopen_btn.isEnabled()
def test_show_track_still_sets_title_and_thumb(app): ...
```

- [ ] **Step 2:** run -> FAIL.
- [ ] **Step 3:** `MiniPlayer` réduit : `thumb`, `title_label`, `reopen_btn` (signal `reopen_clicked`), `kill_btn` (`kill_clicked`), `info_btn` (`info_clicked`), méthode `set_reopen_enabled(bool)`, `show_track(title, poster)` conservée. Supprimer tous les autres widgets/signaux.
- i18n : supprimer `mini.prev/next/play/pause/seek/volume/speed/fullscreen/queue`, ajouter `mini.reopen`, `mini.kill`, `mini.info` (fr+en).
- [ ] **Step 4:** run -> PASS.
- [ ] **Step 5:** commit `refactor(ui): mini-lecteur réduit à une barre réouvrir/kill/infos`.

## Task 4: vue Téléchargements — ligne « en lecture », actions, panneau détail, file d'attente

**Files:**
- Modify: `pitare/ui/downloads_view.py`
- Modify: `tests/test_ui_downloads_view.py`
- Modify: `pitare/ui/queue_panel.py` (ancrage dans la vue, pas dans MainWindow)

- [ ] **Step 1: failing tests** :

```python
def test_playing_torrent_gets_playing_state_label(app, client_stub):
    from pitare.ui.downloads_view import DownloadsView
    v = DownloadsView(client_stub)
    v._on_status_done({"torrents": [{"name": "Movie", "info_hash": "abc", "has_player": True, "progress": 0.4, "download_rate": 1024, "state": "downloading"}]})
    assert "▶" in v.table.item(0, 5).text() or "lecture" in v.table.item(0, 5).text().lower()

def test_playing_row_shows_playback_actions(app, client_stub):
    ... v._update_actions() avec sélection ligne has_player -> reopen/kill/stop visibles, pause aussi ...

def test_queue_section_present(app, client_stub):
    ... v.queue_panel est dans le layout de la vue ...
```

- [ ] **Step 2:** run -> FAIL.
- [ ] **Step 3:** `DownloadsView` :
  - `_state_label` : état spécial si `has_player` -> `tr("downloads.state.playing")`.
  - Barre d'actions étendue : boutons `play_reopen` (Réouvrir le lecteur), `play_kill` (Kill le lecteur), `play_stop` (Arrêter) visibles seulement quand la sélection a `has_player` ; émissions de signaux `reopen_playback(info_hash)`, `kill_player(info_hash)`, `stop_playback(info_hash)`.
  - Panneau détail sous la table (`self.detail_panel`, visible quand sélection has_player) : labels position (`pos/dur`), buffer %, ↓/↑, peers/seeds, + bloc sous-titres (label état + bouton `pick_subtitles` -> signal `pick_subtitles_requested(info_hash)`). Rempli via `update_playback_detail(session_dict, pos, dur, sub_state)`.
  - `QueuePanel` intégré en haut de la vue (layout), signaux `play_at/removed/cleared` re-émis vers MainWindow.
- i18n fr+en : `downloads.state.playing`, `downloads.play_reopen/kill/stop`, `downloads.detail.*`, `downloads.subtitles.*`, `queue.*` déjà existants réutilisés.
- [ ] **Step 4:** run tests downloads + queue -> PASS.
- [ ] **Step 5:** commit `feat(ui): vue téléchargements = centre de lecture (ligne en lecture, actions, détail, file)`.

## Task 5: câblage `main_window.py` + flux sous-titres picker

**Files:**
- Modify: `pitare/ui/main_window.py`
- Modify: `pitare/i18n.py` (clés restantes fr+en)

- [ ] **Step 1:** tests d'intégration légers (pas de réseau) : `tests/test_ui_main_playback.py` (nouveau) avec client/player stubés :

```python
def test_play_flow_searches_subtitles_then_picks_when_multiple(app, stubs):
    ... 2 résultats -> SubtitlePickerDialog ouvert (monkeypatch exec) ; choix -> download_chosen appelé ...
def test_play_flow_auto_downloads_single_result(app, stubs):
    ... 1 résultat -> pas de dialog, download_chosen direct + toast ...
def test_play_flow_no_result_toasts(app, stubs): ...
def test_reopen_player_uses_session_stream_url(app, stubs):
    ... player mort + session vivante -> player.play(stream_url, start_percent=pos/dur*100) ...
def test_kill_player_keeps_daemon_session(app, stubs):
    ... player.stop() appelé, stop_playback NON appelé, session_id conservé ...
def test_stop_stops_daemon_and_player(app, stubs): ...
```

- [ ] **Step 2:** run -> FAIL.
- [ ] **Step 3:** `main_window.py` :
  - Remplacer les connexions mini (lignes ~255-263) par `reopen_clicked -> _reopen_player`, `kill_clicked -> _kill_player`, `info_clicked -> _show_playback_in_downloads` (bascule onglet téléchargements + sélectionne la ligne `self.current` + remplit le panneau détail).
  - Supprimer `_toggle_pause/_on_seek/_on_volume/_on_speed/_on_fullscreen/_play_next/_play_prev/_toggle_queue_panel` et les appels `mini.set_progress/set_position/set_time/set_playing/set_queue_count/show_track` (garder `show_track`).
  - `_sub_job` : `search_subtitles(...)` -> stocke `self._sub_candidates` ; à l'arrivée des résultats : 0 -> toast `toast.subtitle_none` ; 1 -> `download_chosen` direct ; 2+ -> `SubtitlePickerDialog.exec()` (si `settings.ask_subtitle_language` ; case remember -> save settings) -> `download_chosen(choisi)` ; puis `self._sub_path` = résultat, mécanisme `sub-add` à chaud inchangé.
  - `_reopen_player()` : si `self.session_id` et process mort -> `session = client.playback_status(session_id)` ; `stream_url` ; `pos/dur` via player si vivant sinon `resume` ; `player.play(stream_url, self._sub_path, start_percent, subtitle_lang=...)`.
  - `_kill_player()` : `player.stop()` seul, `self.mini.set_reopen_enabled(True)`, toast.
  - `_on_stop` inchangé (stop daemon + player) mais `mini.set_reopen_enabled(False)`.
  - `_poll_status` allégé : ne pousse plus rien vers le mini (garde `record_play`, auto-next, watched) ; le panneau détail de la vue téléchargements est alimenté par le timer de la vue elle-même (poll `playback_status` quand onglet visible).
  - File d'attente : `queue_panel` retiré de MainWindow, instancié dans DownloadsView ; `_sync_queue` pousse vers `downloads_view`.
- [ ] **Step 4:** run tests -> PASS.
- [ ] **Step 5:** commit `feat: câblage mini-barre + picker sous-titres + réouvrir/kill lecteur`.

## Task 6: vérification globale

- [ ] `tests/test_i18n.py` (parité fr/en) + `tests/test_design_tokens.py` -> PASS.
- [ ] pytest complet en background chunkés (~6 groupes, logs `C:\Users\hz230\.vibe\tmp\*.log`), aucun FAIL.
- [ ] Captures offscreen régénérées : `QT_QPA_PLATFORM=offscreen QT_QPA_FONTDIR=/c/Windows/Fonts py -3.12 scripts/capture_screenshots.py` puis commit des PNG modifiés.
- [ ] Revue de code (skill requesting-code-review) puis commit final.
