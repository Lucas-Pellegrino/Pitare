"""Tests offscreen du GenrePicker (chips toggle + segmented 2 boutons)."""

import os

import pytest
from PySide6.QtWidgets import QApplication, QPushButton

from pitare.ui.genre_picker import GenrePicker


@pytest.fixture(scope="module")
def app():
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
    application = QApplication.instance() or QApplication([])
    os.environ.pop("QT_QPA_PLATFORM", None)
    yield application
    application.quit()


def _picker():
    return GenrePicker("catalog.adv.genres",
                       [("catalog.adv.mode.or", "|"), ("catalog.adv.mode.and", ",")])


def test_set_genres_chips_soft_checkable(app):
    p = _picker()
    p.set_genres([("Action", 28), ("Comédie", 35)])
    chips = p.findChildren(QPushButton, "chipSoft")
    assert len(chips) == 2
    assert all(c.isCheckable() for c in chips)
    assert p.checked() == []


def test_toggle_chip_emits_changed_and_checked(app):
    p = _picker()
    p.set_genres([("Action", 28), ("Comédie", 35)])
    events = []
    p.changed.connect(lambda: events.append(1))
    chips = p.findChildren(QPushButton, "chipSoft")
    chips[0].setChecked(True)
    assert p.checked() == [28]
    assert events == [1]
    chips[0].setChecked(False)
    assert p.checked() == [] and len(events) == 2


def test_set_genres_and_set_checked_are_silent(app):
    p = _picker()
    events = []
    p.changed.connect(lambda: events.append(1))
    p.set_genres([("Action", 28)])
    p.set_checked([28])
    assert p.checked() == [28]
    assert events == []


def test_segmented_exclusive_mode_and_set_mode_silent(app):
    p = _picker()
    seg = p.findChildren(QPushButton, "segBtn")
    assert len(seg) == 2
    assert p.mode() == "|"                      # premier mode par défaut
    events = []
    p.changed.connect(lambda: events.append(1))
    seg[1].setChecked(True)                     # ET
    assert p.mode() == ","
    assert not seg[0].isChecked() and seg[1].isChecked()   # exclusif (QButtonGroup)
    assert events == [1]
    p.set_mode("|")
    assert p.mode() == "|" and seg[0].isChecked()
    assert events == [1]                        # set_mode programmatique : pas de signal


def test_checked_items_labels(app):
    p = _picker()
    p.set_genres([("Action", 28), ("Comédie", 35)])
    p.set_checked([35])
    assert p.checked_items() == [("Comédie", 35)]


def test_ampersand_genre_label_escaped_for_mnemonic(app):
    """Un genre TMDB contenant « & » (ex. « Action & Adventure ») ne doit pas perdre
    son & : QPushButton interprète & comme préfixe de mnémonique, le texte du chip
    est échappé (&&). Les labels exposés par genres()/checked_items() restent bruts
    (ils servent de valeurs de filtre côté API)."""
    p = _picker()
    p.set_genres([("Action & Adventure", 10759), ("Science-Fiction & Fantastique", 10765)])
    chips = p.findChildren(QPushButton, "chipSoft")
    assert [c.text() for c in chips] == ["Action && Adventure", "Science-Fiction && Fantastique"]
    assert p.genres() == [("Action & Adventure", 10759), ("Science-Fiction & Fantastique", 10765)]
    p.set_checked([10765])
    assert p.checked_items() == [("Science-Fiction & Fantastique", 10765)]
