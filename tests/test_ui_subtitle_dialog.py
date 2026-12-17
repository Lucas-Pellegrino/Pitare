"""Tests offscreen du picker de sous-titres (liste triée par pertinence, choix
utilisateur, option « Aucun » et case « ne plus proposer ») + setting."""

import os

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

from pitare.config import Settings
from pitare.ui.subtitle_dialog import SubtitlePickerDialog


class FakeSub:
    def __init__(self, lang, score, provider="opensubtitles", hi=False, sid="1", release=None):
        from babelfish import Language

        self.language = Language.fromietf(lang)
        self.score = score
        self.provider_name = provider
        self.hearing_impaired = hi
        self.id = sid
        self.info = (release[0] if release else "")


@pytest.fixture(scope="module")
def app():
    """Une seule QApplication pour tout le module (Qt offscreen)."""

    os.environ["QT_QPA_PLATFORM"] = "offscreen"
    application = QApplication.instance() or QApplication([])
    os.environ.pop("QT_QPA_PLATFORM", None)
    yield application
    application.quit()


def test_settings_default_asks_subtitle():
    assert Settings().ask_subtitle_language is True


def test_picker_lists_candidates_sorted_by_score(app):
    dlg = SubtitlePickerDialog([
        FakeSub("fr", 60),
        FakeSub("en", 95, provider="addic7ed"),
        FakeSub("fr", 88, hi=True),
    ])
    rows = [dlg.list.item(i).data(Qt.ItemDataRole.UserRole) for i in range(dlg.list.count())]
    # « Aucun sous-titre » en dernier (data None)
    assert rows[-1] is None
    assert [s.score for s in rows[:-1]] == [95, 88, 60]
    assert dlg.list.currentRow() == 0  # meilleur score pré-sélectionné


def test_picker_row_text_shows_lang_provider_score(app):
    dlg = SubtitlePickerDialog([FakeSub("fr", 88, provider="opensubtitles", hi=True)])
    text = dlg.list.item(0).text().upper()
    assert "FR" in text and "OPENSUBTITLES" in text and "88" in text and "HI" in text


def test_picker_selected_returns_chosen_candidate(app):
    subs = [FakeSub("en", 95, sid="a"), FakeSub("fr", 88, sid="b")]
    dlg = SubtitlePickerDialog(subs)
    dlg.list.setCurrentRow(1)
    chosen, remember = dlg.selected()
    assert chosen is subs[1]
    assert remember is False


def test_picker_none_option_returns_none_and_remember(app):
    dlg = SubtitlePickerDialog([FakeSub("fr", 88)])
    idx = dlg.list.count() - 1  # item « Aucun sous-titre »
    dlg.list.setCurrentRow(idx)
    dlg.remember.setChecked(True)
    chosen, remember = dlg.selected()
    assert chosen is None
    assert remember is True


def test_picker_empty_candidates_only_none_option(app):
    dlg = SubtitlePickerDialog([])
    assert dlg.list.count() == 1
    assert dlg.list.item(0).data(Qt.ItemDataRole.UserRole) is None
    chosen, _ = dlg.selected()
    assert chosen is None


def test_picker_row_text_shows_release_info(app):
    dlg = SubtitlePickerDialog([FakeSub("fr", 88, release=["Dune.2021.1080p.WEB-DL"])])
    assert "DUNE.2021.1080P.WEB-DL" in dlg.list.item(0).text().upper()
