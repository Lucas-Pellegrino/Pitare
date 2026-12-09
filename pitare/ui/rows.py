"""Ligne de liste professionnelle, reutilisable dans toutes les vues :
icone/vignette + titre (gras) + sous-titre (mute) + meta a droite.
"""

from __future__ import annotations

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QIcon, QPixmap
from PySide6.QtWidgets import QHBoxLayout, QLabel, QTableWidgetItem, QVBoxLayout, QWidget

ROW_HEIGHT = 56


class NumericTableItem(QTableWidgetItem):
    """Item de table trie sur la valeur numerique de UserRole, pas sur le texte
    affiche : evite le tri lexicographique ("97" > "864" en texte)."""

    def __lt__(self, other) -> bool:
        a = self.data(Qt.ItemDataRole.UserRole)
        b = other.data(Qt.ItemDataRole.UserRole)
        if isinstance(a, (int, float)) and isinstance(b, (int, float)):
            return a < b
        return super().__lt__(other)


class RowWidget(QWidget):
    def __init__(
        self,
        title: str,
        subtitle: str = "",
        meta: str = "",
        icon: QIcon | QPixmap | None = None,
        icon_size: int = 44,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self.setMinimumHeight(ROW_HEIGHT)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(12, 8, 12, 8)
        layout.setSpacing(12)

        if icon is not None:
            self.icon_label = QLabel()
            if isinstance(icon, QPixmap):
                icon = QIcon(icon)
            self.icon_label.setPixmap(icon.pixmap(QSize(icon_size, icon_size)))
            self.icon_label.setFixedSize(icon_size + 4, icon_size + 4)
            layout.addWidget(self.icon_label)

        text_col = QVBoxLayout()
        text_col.setSpacing(2)
        text_col.setContentsMargins(0, 0, 0, 0)
        self.title_label = QLabel(title)
        self.title_label.setObjectName("rowTitle")
        self.title_label.setStyleSheet("font-weight: 600; font-size: 14px;")
        text_col.addWidget(self.title_label)
        if subtitle:
            self.subtitle_label = QLabel(subtitle)
            self.subtitle_label.setObjectName("rowSubtitle")
            self.subtitle_label.setStyleSheet("font-size: 12px;")
            text_col.addWidget(self.subtitle_label)
        layout.addLayout(text_col, 1)

        if meta:
            self.meta_label = QLabel(meta)
            self.meta_label.setObjectName("rowMeta")
            self.meta_label.setStyleSheet("font-size: 12px;")
            self.meta_label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            layout.addWidget(self.meta_label)
