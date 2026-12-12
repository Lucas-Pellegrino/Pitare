"""Tests offscreen de la pile de toasts (apparition + expiration automatique)."""

import os

import pytest
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QLabel, QPushButton, QWidget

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


def test_toast_stays_inside_parent_after_resize(app):
    """A2 : apres un resize de la fenetre, les toasts restent entierement
    visibles (pas de debordement a droite)."""
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QWidget

    from pitare.ui.toasts import ToastStack

    host = QWidget()
    host.resize(1280, 720)
    host.show()
    stack = ToastStack(host, theme="dark")
    stack.push("Reprendre « Big Buck Bunny (2008) - Blender Open Movie » dans la Bibliothèque → En cours", "info", timeout_ms=60000)
    QTest.qWait(30)
    host.resize(900, 600)  # la fenetre retrecit : le toast doit suivre
    QTest.qWait(50)
    from PySide6.QtCore import QPoint
    sx = stack.mapTo(host, QPoint(0, 0)).x()
    assert sx + stack.width() <= host.width(), f"toast stack deborde: x={sx} w={stack.width()} parent={host.width()}"
    assert stack.width() <= 380
    host.close()
    host.deleteLater()


def test_push_with_action_fires_on_click(app):
    """push(action=...) : le corps du toast est un bouton cliquable qui exécute l'action."""
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QPushButton

    host = QWidget()
    host.resize(800, 600)
    host.show()
    stack = ToastStack(host)
    fired = []
    stack.push("Reprendre « Film »", "info", timeout_ms=0,
               action=lambda: fired.append(1), action_label="Reprendre")
    QTest.qWait(80)
    btns = [b for b in stack.findChildren(QPushButton) if b.text() == "Reprendre"]
    assert btns, "bouton d'action du toast introuvable"
    QTest.mouseClick(btns[0], Qt.MouseButton.LeftButton)
    assert fired == [1]
    host.close()
    host.deleteLater()


def test_toast_pauses_on_hover(app):
    """L'auto-dismiss est mis en pause au survol du toast et reprend à la sortie."""
    from PySide6.QtCore import QEvent, QPointF
    from PySide6.QtGui import QEnterEvent

    host = QWidget()
    host.resize(800, 600)
    host.show()
    stack = ToastStack(host)
    stack.push("pause me", "info", timeout_ms=300)
    QTest.qWait(50)
    outer = stack.findChildren(QWidget, "toast")[0].parentWidget()
    # survol : le timer est stoppé
    enter = QEnterEvent(QPointF(5, 5), QPointF(5, 5), QPointF(5, 5))
    QApplication.sendEvent(outer, enter)
    QTest.qWait(500)  # > timeout, mais le toast est toujours là (pause)
    assert "pause me" in _texts(stack)
    # sortie du survol : le timer reprend avec le temps restant
    leave = QEvent(QEvent.Type.Leave)
    QApplication.sendEvent(outer, leave)
    QTest.qWait(700)
    assert "pause me" not in _texts(stack)
    host.close()
    host.deleteLater()


def test_toast_with_action_never_auto_dismisses(app):
    """Un toast avec action ne disparaît pas tout seul (Material 3)."""
    host = QWidget()
    host.resize(800, 600)
    host.show()
    stack = ToastStack(host)
    stack.push("Action", "info", timeout_ms=200, action=lambda: None, action_label="Go")
    QTest.qWait(600)
    assert stack.findChildren(QPushButton, "toastAction"), "le toast action doit rester visible"
    host.close()
    host.deleteLater()


def test_toast_stack_never_overflows_parent(app):
    """F2 : la pile de toasts ne déborde jamais du parent (fenêtre étroite :
    x clampé >= 12, largeur max parent-24) et après resize du parent."""
    parent = QWidget()
    parent.resize(210, 200)  # fenêtre étroite : code actuel -> x = 210-200-12 = -2
    parent.show()
    stack = ToastStack(parent)
    stack.push("Un message long qui pourrait déborder", "info", timeout_ms=0,
               action=lambda: None, action_label="Reprendre")
    app.processEvents()
    assert stack.x() >= 12, f"x négatif, toast hors fenêtre à gauche: x={stack.x()}"
    assert stack.x() + stack.width() <= parent.width() - 12 + 1  # tolérance 1px
    parent.resize(1264, 800)
    app.processEvents()  # resize -> repositionné via eventFilter
    assert stack.x() >= 12
    assert stack.x() + stack.width() <= parent.width() - 12 + 1
    # la carte interne (ombre comprise) ne dépasse pas la stack
    outer = stack.findChild(QWidget, "toast").parentWidget()
    assert outer is not None and outer.width() <= stack.width()
    parent.close()
    parent.deleteLater()
