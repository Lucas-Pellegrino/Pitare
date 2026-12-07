"""Ecran de gestion des providers : sources legales preinstallees + ajout tiers responsable."""

from __future__ import annotations

import json
from importlib import resources

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
)

from ..config import Settings

LEGAL_WARNING = (
    "Les sources ajoutees le sont sous votre seule responsabilite. "
    "Pitare n'est preconfigure qu'avec des sources de contenu libre de droits."
)


def load_legal_providers() -> list[dict]:
    ref = resources.files("pitare.providers").joinpath("legal_providers.json")
    return json.loads(ref.read_text(encoding="utf-8"))["providers"]


class ProvidersDialog(QDialog):
    def __init__(self, settings: Settings, parent=None) -> None:
        super().__init__(parent)
        self.settings = settings
        self.setWindowTitle("Providers")
        self.resize(520, 420)

        layout = QVBoxLayout(self)
        layout.addWidget(QLabel("Providers preconfigures (contenu libre de droits) :"))
        self.legal_list = QListWidget()
        for provider in load_legal_providers():
            item = QListWidgetItem(f"{provider['name']} - {provider['description']}")
            item.setCheckState(Qt.CheckState.Checked if provider.get("enabled", True) else Qt.CheckState.Unchecked)
            self.legal_list.addItem(item)
        layout.addWidget(self.legal_list)

        layout.addWidget(QLabel("Providers tiers ajoutes par l'utilisateur :"))
        self.custom_list = QListWidget()
        for name in self.settings.extra_providers:
            self.custom_list.addItem(QListWidgetItem(str(name)))
        layout.addWidget(self.custom_list)

        add_row = QHBoxLayout()
        self.custom_input = QLineEdit()
        self.custom_input.setPlaceholderText("Nom ou URL du provider tiers...")
        add_btn = QPushButton("Ajouter")
        add_btn.clicked.connect(self._on_add_custom)
        add_row.addWidget(self.custom_input, 1)
        add_row.addWidget(add_btn)
        layout.addSpacing(8)
        layout.addLayout(add_row)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok)
        buttons.accepted.connect(self.accept)
        layout.addWidget(buttons)

    def _on_add_custom(self) -> None:
        name = self.custom_input.text().strip()
        if not name:
            return
        QMessageBox.warning(self, "Avertissement", LEGAL_WARNING)
        self.settings.extra_providers.append(name)
        self.custom_list.addItem(QListWidgetItem(name))
        self.custom_input.clear()
