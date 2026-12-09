"""Dialogue de choix de la langue des sous-titres au lancement d'un stream."""


from __future__ import annotations

from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QLabel,
    QVBoxLayout,
)

from ..i18n import tr

LANGS = [
    ("Français", "fr"),
    ("English", "en"),
    ("Español", "es"),
    ("Deutsch", "de"),
    ("Italiano", "it"),
    ("Português", "pt"),
]


class SubtitleDialog(QDialog):
    def __init__(self, current_lang: str = "fr", parent=None) -> None:
        super().__init__(parent)
        from .theme import apply_dialog_shadow

        apply_dialog_shadow(self)
        self.setWindowTitle(tr("subtitle.ask.title"))
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 20, 20, 20)
        layout.setSpacing(10)
        title = QLabel(tr("subtitle.ask.title"))
        title.setObjectName("title")
        layout.addWidget(title)
        form = QFormLayout()
        self.lang = QComboBox()
        for name, code in LANGS:
            self.lang.addItem(name, code)
        self.lang.addItem(tr("subtitle.lang.none"), "")
        idx = self.lang.findData(current_lang)
        self.lang.setCurrentIndex(idx if idx >= 0 else 0)
        form.addRow(tr("subtitle.ask.label"), self.lang)
        layout.addLayout(form)
        self.remember = QCheckBox(tr("subtitle.ask.remember"))
        layout.addWidget(self.remember)
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def selected(self) -> tuple[str, bool]:
        """(code langue, "" = aucun sous-titre ; memoriser le choix)."""
        return self.lang.currentData() or "", self.remember.isChecked()
