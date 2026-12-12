"""Tests du helper motion : offscreen = pas d'anim (déterministe), reduce_motion, slide immédiat."""

import os

import pytest
from PySide6.QtCore import QRect
from PySide6.QtWidgets import QApplication, QWidget

from pitare.ui import motion
from pitare.ui.tokens import MOTION


@pytest.fixture(scope="module")
def app():
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
    application = QApplication.instance() or QApplication([])
    os.environ.pop("QT_QPA_PLATFORM", None)
    yield application
    application.quit()


def test_animations_disabled_offscreen(app):
    assert motion.animations_enabled() is False  # plateforme offscreen -> jamais d'anim


def test_reduce_motion_property(app):
    motion.set_reduce_motion(True)
    assert QApplication.instance().property(motion.REDUCE_PROP) is True
    assert motion.animations_enabled() is False
    motion.set_reduce_motion(False)
    assert motion.animations_enabled() is False  # toujours offscreen


def test_slide_in_offscreen_pose_geometry_cible(app):
    w = QWidget()
    w.resize(400, 300)
    target = QRect(60, 10, 320, 200)
    anim = motion.slide_in(w, target, from_dx=24)
    assert anim is None  # pas d'anim en offscreen
    assert w.geometry() == target  # géométrie finale posée directement


def test_slide_out_offscreen_appelle_on_done(app):
    w = QWidget()
    w.setGeometry(60, 10, 320, 200)
    called = []
    anim = motion.slide_out(w, 84, on_done=lambda: called.append(True))
    assert anim is None and called == [True]  # on_done appelé synchro en offscreen


def test_motion_durations_tokens(app):
    assert MOTION["pop_in"] == 220 and MOTION["pop_out"] == 160
    assert 1500 <= MOTION["shimmer"] <= 2000  # cycle shimmer 1.5-2 s (recherche 2026)
