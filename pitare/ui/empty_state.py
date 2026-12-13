"""Empty state vectoriel réutilisable : icône SVG + titre + hint, centré.

La couleur de l'icône est un gris passe-partout lisible sur le fond dark (seul thème).
"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QHBoxLayout, QLabel, QVBoxLayout, QWidget

from . import icons
from .tokens import GRAY_DARK

ICON_COLOR = GRAY_DARK[400]  # gris bleuté moyen : >= 4.5:1 sur le fond dark #0A0C10


def make_empty_box(icon_name: str, title: str, hint: str = "") -> tuple[QWidget, QLabel, QLabel]:
    """Retourne (box, label_titre, label_hint) — les labels restent adressables par les tests."""
    box = QWidget()
    box.setObjectName("emptyBox")
    layout = QVBoxLayout(box)
    layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
    layout.setSpacing(8)
    layout.setContentsMargins(24, 24, 24, 24)

    ic = QLabel()
    ic.setObjectName("emptyIcon")
    ic.setPixmap(icons.pixmap(icon_name, 56, ICON_COLOR))
    ic.setAlignment(Qt.AlignmentFlag.AlignCenter)
    layout.addWidget(ic)

    title_label = QLabel(title)
    title_label.setObjectName("emptyTitle")
    title_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
    title_label.setWordWrap(True)
    layout.addWidget(title_label)

    hint_label = QLabel(hint)
    hint_label.setObjectName("emptyHint")
    hint_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
    hint_label.setWordWrap(True)
    layout.addWidget(hint_label)
    return box, title_label, hint_label


def empty_row(icon_name: str, text: str) -> QWidget:
    """Ligne d'empty compacte (ex. liste vide d'un onglet) : icône 20px + texte muted."""
    w = QWidget()
    row = QHBoxLayout(w)
    row.setContentsMargins(12, 12, 12, 12)
    row.setSpacing(8)
    ic = QLabel()
    ic.setPixmap(icons.pixmap(icon_name, 20, ICON_COLOR))
    row.addWidget(ic)
    lbl = QLabel(text)
    lbl.setObjectName("empty")
    row.addWidget(lbl, 1)
    return w
