import sys
from pathlib import Path
from types import ModuleType
from unittest import mock

from pitare import subtitles


def test_missing_subliminal_returns_none(tmp_path):
    with mock.patch.dict(sys.modules, {"subliminal": None}):
        assert subtitles.download_subtitle("Film 2020", ["fr"], tmp_path) is None


def test_no_subtitle_found_returns_none(tmp_path):
    fake = ModuleType("subliminal")
    fake.region = mock.Mock()
    fake.Language = mock.Mock()
    fake.Language.fromietf = lambda c: c
    video = object()
    fake.Video = mock.Mock()
    fake.Video.fromname = lambda name: video  # titre de stream : pas un fichier
    fake.scan_video = mock.Mock()
    fake.download_best_subtitles = lambda videos, langs, only_one=True: {video: []}
    with mock.patch.dict(sys.modules, {"subliminal": fake}):
        assert subtitles.download_subtitle("Film 2020", ["fr"], tmp_path) is None


def test_subtitle_saved(tmp_path):
    video = object()
    sub = mock.Mock()
    sub.language = "fr"

    def save(path, encoding=None):
        Path(path).write_text("1\n00:00:01 --> 00:00:02\nBonjour\n", encoding=encoding)

    sub.save = save
    fake = ModuleType("subliminal")
    fake.region = mock.Mock()
    fake.Language = mock.Mock()
    fake.Language.fromietf = lambda c: c
    fake.Video = mock.Mock()
    fake.Video.fromname = lambda name: video  # "Mon Film 2020.mkv" n'existe pas : titre de stream
    fake.scan_video = mock.Mock()
    fake.download_best_subtitles = lambda videos, langs, only_one=True: {video: [sub]}
    with mock.patch.dict(sys.modules, {"subliminal": fake}):
        result = subtitles.download_subtitle("Mon Film 2020.mkv", ["fr", "en"], tmp_path)
    assert result is not None
    assert result.name == "Mon Film 2020.fr.srt"
    assert "Bonjour" in result.read_text(encoding="utf-8")


def _fake_subliminal(video, subs):
    """Fake subliminal : Video.fromname -> video, download_best_subtitles -> {video: subs}."""
    fake = ModuleType("subliminal")
    fake.region = mock.Mock()
    fake.Language = mock.Mock()
    fake.Language.fromietf = lambda c: c
    fake.Video = mock.Mock()
    fake.Video.fromname = lambda name: video
    fake.scan_video = mock.Mock()
    fake.download_best_subtitles = lambda videos, langs, only_one=True: {video: subs}
    return fake


def _saving_sub(lang):
    sub = mock.Mock()
    sub.language = lang
    sub.save = lambda path, encoding=None: Path(path).write_text("1\n00:00:01 --> 00:00:02\nSalut\n", encoding=encoding)
    return sub


def test_title_uses_fromname_not_scan_video(tmp_path):
    """Un titre de stream (pas un fichier) doit passer par Video.fromname,
    jamais par scan_video (qui leve ValueError sur un titre)."""
    video = object()
    fake = _fake_subliminal(video, [_saving_sub("fr")])
    def _no_scan(name):
        raise AssertionError("scan_video ne doit plus etre appele sur un titre de stream")
    fake.scan_video = _no_scan
    with mock.patch.dict(sys.modules, {"subliminal": fake}):
        result = subtitles.download_subtitle("Spider-Man 2026 1080p BluRay", ["fr"], tmp_path)
    assert result is not None and result.name.endswith(".fr.srt")


def test_real_file_still_uses_scan_video(tmp_path):
    """Un vrai fichier local garde scan_video (hash + nom, precision max)."""
    f = tmp_path / "Mon Film 2020.mkv"
    f.write_bytes(b"\0" * 64)
    video = object()
    fake = _fake_subliminal(video, [_saving_sub("fr")])
    fake.scan_video = lambda name: video
    fake.Video.fromname = lambda name: (_ for _ in ()).throw(AssertionError("fromname appele sur un fichier"))
    with mock.patch.dict(sys.modules, {"subliminal": fake}):
        result = subtitles.download_subtitle(str(f), ["fr"], tmp_path)
    assert result is not None


def test_primary_language_preferred_over_fallback(tmp_path):
    """'fr' prioritaire : meme si subliminal retourne 'en' en premier (meilleur
    score), on sauve le sous-titre 'fr'."""
    video = object()
    fake = _fake_subliminal(video, [_saving_sub("en"), _saving_sub("fr")])
    with mock.patch.dict(sys.modules, {"subliminal": fake}):
        result = subtitles.download_subtitle("Film 2020", ["fr", "en"], tmp_path)
    assert result is not None and result.name.endswith(".fr.srt")
