"""Pile de toasts (notifications non modales) ancrée en haut a droite de la fenetre."""


from __future__ import annotations

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

TOAST_STYLE = {
    "info": "background: #2b3a55; color: #e8ecf4;",
    "success": "background: #24503a; color: #d7f5e3;",
    "error": "background: #5a2a2e; color: #ffd7da;",
}


class ToastStack(QWidget):
    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self.setObjectName("toastStack")
        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(0, 0, 0, 0)
        self._layout.setSpacing(8)
        self._layout.setAlignment(Qt.AlignmentFlag.AlignTop)
        self.setVisible(False)

    def push(self, message: str, kind: str = "info", timeout_ms: int = 4000) -> None:
        toast = QWidget(self)
        toast.setStyleSheet(
            TOAST_STYLE.get(kind, TOAST_STYLE["info"]) + " border-radius: 8px;"
        )
        row = QHBoxLayout(toast)
        row.setContentsMargins(10, 8, 10, 8)
        row.setSpacing(8)
        label = QLabel(message)
        label.setWordWrap(True)
        row.addWidget(label, 1)
        close = QPushButton("×")
        close.setObjectName("toastClose")
        close.setFixedSize(20, 20)
        row.addWidget(close)
        self._layout.addWidget(toast)
        close.clicked.connect(toast.deleteLater)
        if timeout_ms > 0:
            QTimer.singleShot(timeout_ms, toast.deleteLater)
        self.setVisible(True)
        self.resize_to_parent()

    def resize_to_parent(self) -> None:
        parent = self.parentWidget()
        if parent is None:
            return
        w = min(380, max(200, parent.width() - 24))
        self.setFixedWidth(w)
        self.adjustSize()
        self.move(parent.width() - w - 12, 56)  # sous la top bar
        self.raise_()
