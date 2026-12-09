"""Tests offscreen de la pile de toasts (apparition + expiration automatique)."""

import os

import pytest
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QLabel, QWidget

from pitare.ui.toasts import ToastStack


@pytest.fixture(scope="module")
def app():
    """Une seule QApplication pour tout le module (Qt offscreen)."""
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
    application = QApplication.instance() or QApplication([])
    os.environ.pop("QT_QPA_PLATFORM", None)
    yield application
    application.quit()


def _texts(stack):
    return [l.text() for l in stack.findChildren(QLabel)]


def test_push_shows_toast_then_expires(app):
    host = QWidget()
    host.resize(800, 600)
    host.show()
    stack = ToastStack(host)
    stack.push("hello toast", "info", timeout_ms=150)
    QTest.qWait(50)
    assert "hello toast" in _texts(stack)
    assert stack.isVisible()
    QTest.qWait(400)  # expiration + deleteLater traite par la boucle d'events
    assert "hello toast" not in _texts(stack)
    host.close()
    host.deleteLater()


def test_push_error_kind_kept(app):
    host = QWidget()
    host.resize(800, 600)
    host.show()
    stack = ToastStack(host)
    stack.push("boom", "error", timeout_ms=0)  # timeout 0 = persistant
    QTest.qWait(300)
    assert "boom" in _texts(stack)
    host.close()
    host.deleteLater()
