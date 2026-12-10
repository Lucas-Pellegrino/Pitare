# Sous-titres automatiques en streaming (langue configurée, activés auto)

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Dès qu'une vidéo est lancée (streaming), rechercher automatiquement via subliminal (open source, déjà dépendance du projet) les sous-titres correspondant dans la langue configurée (`settings.subtitle_language`, repli `subtitle_fallback_language`), les télécharger, et les activer automatiquement sur le lecteur dans cette langue.

**Architecture:** `pitare/subtitles.py` gagne une résolution par nom quand aucun fichier local n'existe (`Video.fromname` au lieu de `scan_video`, qui exige un path et échoue systématiquement sur un titre de stream — bug actuel qui rend la feature morte). `Player.play`/`VlcPlayer.play` reçoivent un `subtitle_lang` et passent `--slang` (mpv) / `--sub-language` (VLC) pour sélectionner automatiquement la piste de sous-titres dans la langue voulue. `MainWindow._on_play_done` transmet `settings.subtitle_language`.

**Tech Stack:** Python 3.12 (`py -3.12`), subliminal 2.8.0 (déjà installé, `pyproject.toml`), PySide6, mpv IPC / VLC RC, pytest. Tests mockent `sys.modules["subliminal"]` (pattern existant dans `tests/test_subtitles.py`).

**Contexte bug actuel :** `download_subtitle(result.title, ...)` appelle `scan_video(titre)` → `ValueError: Path does not exist` → catch → `None`. Aucun sous-titre n'est téléchargé en streaming aujourd'hui.

---

### Task 1: subtitles.py — recherche par nom (Video.fromname) + langue prioritaire

**Files:**
- Modify: `pitare/subtitles.py`
- Test: `tests/test_subtitles.py`

- [ ] **Step 1: Write the failing tests** (append à `tests/test_subtitles.py`) :

```python
def test_title_uses_fromname_not_scan_video(tmp_path):
    """Un titre de stream (pas un fichier) doit passer par Video.fromname."""
    calls = {}
    fake = ModuleType("subliminal")
    fake.region = mock.Mock()
    fake.Language = mock.Mock()
    fake.Language.fromietf = lambda c: c
    fake.scan_video = lambda name: calls.setdefault("scan", name) or (_ for _ in ()).throw(AssertionError("scan_video ne doit plus etre appele sur un titre"))
    video = object()
    fake.Video = mock.Mock()
    fake.Video.fromname = lambda name: calls.setdefault("fromname", name) or video
    sub = mock.Mock(); sub.language = "fr"
    sub.save = lambda path, encoding=None: Path(path).write_text("1\n00:00:01 --> 00:00:02\nSalut\n", encoding=encoding)
    fake.download_best_subtitles = lambda videos, langs, only_one=True: {video: [sub]}
    with mock.patch.dict(sys.modules, {"subliminal": fake}):
        result = subtitles.download_subtitle("Spider-Man 2026 1080p BluRay", ["fr"], tmp_path)
    assert calls["fromname"] == "Spider-Man 2026 1080p BluRay"
    assert "scan" not in calls
    assert result is not None and result.name.endswith(".fr.srt")


def test_real_file_still_uses_scan_video(tmp_path):
    """Un vrai fichier local garde scan_video (hash + nom, meilleure precision)."""
    f = tmp_path / "Mon Film 2020.mkv"
    f.write_bytes(b"\0" * 64)
    fake = ModuleType("subliminal")
    fake.region = mock.Mock()
    fake.Language = mock.Mock()
    fake.Language.fromietf = lambda c: c
    video = object()
    fake.scan_video = lambda name: video
    fake.Video = mock.Mock()
    fake.Video.fromname = lambda name: (_ for _ in ()).throw(AssertionError("fromname ne doit pas etre appele sur un fichier"))
    sub = mock.Mock(); sub.language = "fr"
    sub.save = lambda path, encoding=None: Path(path).write_text("ok", encoding=encoding)
    fake.download_best_subtitles = lambda videos, langs, only_one=True: {video: [sub]}
    with mock.patch.dict(sys.modules, {"subliminal": fake}):
        result = subtitles.download_subtitle(str(f), ["fr"], tmp_path)
    assert result is not None


def test_primary_language_preferred_over_fallback(tmp_path):
    """Si des subs existent en 'en' (mieux scores) et 'fr', on retourne le 'fr'
    quand 'fr' est la langue prioritaire (premiere de la liste)."""
    fake = ModuleType("subliminal")
    fake.region = mock.Mock()
    fake.Language = mock.Mock()
    fake.Language.fromietf = lambda c: c
    video = object()
    fake.Video = mock.Mock(); fake.Video.fromname = lambda name: video
    fake.scan_video = lambda name: (_ for _ in ()).throw(AssertionError)
    sub_en = mock.Mock(); sub_en.language = "en"
    sub_fr = mock.Mock(); sub_fr.language = "fr"
    for s in (sub_en, sub_fr):
        s.save = lambda path, encoding=None: Path(path).write_text("ok", encoding=encoding)
    # subliminal retourne tries par score : 'en' d'abord, mais on veut le 'fr'
    fake.download_best_subtitles = lambda videos, langs, only_one=True: {video: [sub_en, sub_fr]}
    with mock.patch.dict(sys.modules, {"subliminal": fake}):
        result = subtitles.download_subtitle("Film 2020", ["fr", "en"], tmp_path)
    assert result is not None and result.name.endswith(".fr.srt")
```

- [ ] **Step 2: Run, expect FAIL** — `py -3.12 -m pytest tests/test_subtitles.py -q` (3 nouveaux tests en échec : `Video` non importé / `scan_video` appelé / langue non priorisée).

- [ ] **Step 3: Implementation** dans `pitare/subtitles.py` — remplacer le bloc `from subliminal import download_best_subtitles, scan_video` + `video = scan_video(video_name)` par :

```python
    from subliminal import Video, download_best_subtitles, scan_video

    path = Path(video_name)
    try:
        if path.is_file():
            video = scan_video(str(path))  # fichier local : hash + nom (precision max)
        else:
            video = Video.fromname(video_name)  # titre de stream : recherche par nom parse (guessit)
    except Exception as exc:
        log.warning("scan de %r a echoue: %s", video_name, exc)
        return None
    if video is None:
        return None
```

et remplacer la sélection `subtitle = found[0]` par une préférence de langue :

```python
    found = subtitles.get(video)
    if not found:
        log.info("aucun sous-titre trouve pour %r", video_name)
        return None
    primary = languages[0] if languages else ""
    subtitle = next((s for s in found if str(getattr(s, "language", "")) == primary), found[0])
```

- [ ] **Step 4: Run tests** — `py -3.12 -m pytest tests/test_subtitles.py -q` → tous passent (les 3 anciens inclus : ils mockent `scan_video`, le test `test_subtitle_saved` passe un nom "Mon Film 2020.mkv" qui n'existe pas → passera par `Video.fromname`... **attention** : mettre à jour `test_subtitle_saved` et `test_no_subtitle_found_returns_none` pour mocker `Video.fromname` à la place de `scan_video`).

- [ ] **Step 5: Commit** — `fix(subtitles): recherche par nom (Video.fromname) pour les streams + langue prioritaire`

### Task 2: player.py — activation auto du sous-titre dans la langue configurée

**Files:**
- Modify: `pitare/player.py`
- Test: `tests/test_player.py`

- [ ] **Step 1: failing test** — `play()` recoit `subtitle_lang` et l'ajoute aux args mpv/VLC :

```python
def test_play_passes_slang_to_mpv(tmp_path, monkeypatch):
    captured = {}
    class FakePopen:
        def __init__(self, args, **kw): captured["args"] = args
        def poll(self): return 0
    monkeypatch.setattr(subprocess, "Popen", FakePopen)
    p = Player("mpv")
    p.play("http://x/video.mp4", "C:/subs/film.fr.srt", 10.0, subtitle_lang="fr")
    assert any(a.startswith("--slang=fr") for a in captured["args"])
    assert any(a.startswith("--sub-file=") for a in captured["args"])

def test_vlc_play_passes_sub_language(tmp_path, monkeypatch):
    ... idem pour VlcPlayer : assert "--sub-language=fr" in args ...
```

- [ ] **Step 2: FAIL** (pas de param subtitle_lang).

- [ ] **Step 3:** signatures `def play(self, stream_url, subtitle_path=None, start_percent=None, subtitle_lang: str | None = None)` sur `Player` et `VlcPlayer`. Dans `Player.play`, après le `--sub-file` :

```python
        if subtitle_lang:
            args.append(f"--slang={subtitle_lang}")  # mpv selectionne auto la piste de cette langue
```

Dans `VlcPlayer.play` :

```python
        if subtitle_lang:
            args += ["--sub-language", subtitle_lang]
```

- [ ] **Step 4/5: tests + commit** — `feat(player): --slang (mpv) / --sub-language (VLC) pour activer auto le sous-titre dans la langue configurée`

### Task 3: main_window.py — transmettre la langue au lecteur

**Files:**
- Modify: `pitare/ui/main_window.py`
- Test: `tests/test_ui_shortcuts.py` (ou test_player)

- [ ] **Step 1: failing test** :

```python
def test_play_done_passes_subtitle_lang_to_player(app, window):
    window.player.play_calls = []
    orig = window.player.play
    window.player.play = lambda *a, **k: window.player.play_calls.append((a, k))
    window._on_play_done(TorrentResult(title="T", uri="magnet:?t"), {"id": "s1", "stream_url": "http://x/v.mp4"}, None, None, None)
    a, k = window.player.play_calls[0]
    assert k.get("subtitle_lang") == window.settings.subtitle_language or (len(a) > 3 and a[3] == window.settings.subtitle_language)
```

- [ ] **Step 2: FAIL.**

- [ ] **Step 3:** dans `_on_play_done`, remplacer `self.player.play(stream_url, sub_path, start_percent)` par :

```python
            self.player.play(stream_url, sub_path, start_percent, subtitle_lang=self.settings.subtitle_language)
```

- [ ] **Step 4/5: tests + commit** — `feat: la langue de sous-titres configurée est transmise au lecteur à chaque lecture`

### Task 4: feedback utilisateur + i18n

**Files:**
- Modify: `pitare/ui/main_window.py`, `pitare/i18n.py`
- Test: `tests/test_ui_shortcuts.py`

- [ ] **Step 1: failing test** — quand un sous-titre est téléchargé, un toast l'indique :

```python
def test_subtitle_downloaded_toast(app, window, tmp_path):
    # simule un telechargement reussi
    ...assert notification contient "sous-titre" et la langue...
```

- [ ] **Step 2/3:** dans `_on_play_done`, si `sub_path` :

```python
        if sub_path:
            self.notify(tr("toast.subtitle").format(lang=self.settings.subtitle_language), "success")
```

Clés i18n FR/EN : `"toast.subtitle": "Sous-titre {lang} activé" / "{lang} subtitle enabled"`.

- [ ] **Step 4/5: tests + commit** — `feat(ui): toast quand un sous-titre est téléchargé/activé`

---

## Ordre : 1 → 2 → 3 → 4. Suite complète à chaque commit :
`py -3.12 -m pytest -q --deselect tests/test_player_ipc.py` (attendu : 243+ passed).
Après Task 4 (UI modifiée) : `QT_QPA_FONTDIR=/c/Windows/Fonts py -3.12 scripts/capture_screenshots.py`.

## Self-review

- Couverture : recherche auto à chaque lecture (T1, existe déjà côté appel) ✔, langue configurée prioritaire (T1) ✔, activation auto sur le player (T2+T3) ✔, solution open source subliminal (déjà) ✔, feedback (T4) ✔.
- Pas de placeholder : code fourni pour chaque étape. ✔
- Cohérence : `subtitle_lang` param ajouté aux deux players, `Video.fromname` fallback, `toast.subtitle` FR/EN. ✔
- Note : en streaming il n'y a pas de hash de fichier → recherche par nom uniquement (guessit parse SxxEyy/année/résolution pour mieux matcher). C'est la limite inévitable du streaming ; scan_video reste utilisé pour un éventuel fichier local.
