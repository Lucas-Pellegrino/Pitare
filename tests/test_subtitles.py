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
    fake.scan_video = lambda name: object()
    fake.download_best_subtitles = lambda videos, langs, only_one=True: {videos[0]: []}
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
    fake.scan_video = lambda name: video
    fake.download_best_subtitles = lambda videos, langs, only_one=True: {video: [sub]}
    with mock.patch.dict(sys.modules, {"subliminal": fake}):
        result = subtitles.download_subtitle("Mon Film 2020.mkv", ["fr", "en"], tmp_path)
    assert result is not None
    assert result.name == "Mon Film 2020.fr.srt"
    assert "Bonjour" in result.read_text(encoding="utf-8")
