"""Ecran de gestion des providers : sources legales preinstallees + ajout tiers responsable."""

from __future__ import annotations

import json
from importlib import resources

from PySide6.QtCore import QSize, Qt
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QDialogButtonBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMenu,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
)

from ..config import Settings
from ..i18n import tr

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
        from .theme import apply_dialog_shadow

        apply_dialog_shadow(self)
        self.settings = settings
        self.setWindowTitle("Providers")
        self.setMinimumWidth(620)  # sinon le tag 'legal' des lignes est rogne a droite
        self.resize(620, 460)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 20, 20, 20)
        layout.setSpacing(10)
        title = QLabel("Providers")
        title.setObjectName("title")
        layout.addWidget(title)
        layout.addWidget(QLabel("Providers preconfigures (contenu libre de droits) :"))
        from .rows import RowWidget

        self.legal_list = QListWidget()
        for provider in load_legal_providers():
            item = QListWidgetItem()
            item.setSizeHint(QSize(0, 56))
            pid = str(provider.get("id") or provider["name"])
            item.setData(Qt.ItemDataRole.UserRole, pid)
            enabled = provider.get("enabled", True) and pid not in self.settings.disabled_providers
            item.setCheckState(Qt.CheckState.Checked if enabled else Qt.CheckState.Unchecked)
            self.legal_list.addItem(item)
            self.legal_list.setItemWidget(
                item,
                RowWidget(title=provider["name"], subtitle=provider["description"], meta="legal"),
            )
        # la case est recouverte par le RowWidget : le clic sur la ligne toggle
        self.legal_list.itemClicked.connect(self._toggle_legal)
        layout.addWidget(self.legal_list)

        layout.addWidget(QLabel("Providers tiers ajoutes par l'utilisateur :"))
        self.custom_list = QListWidget()
        for name in self.settings.extra_providers:
            self.custom_list.addItem(QListWidgetItem(str(name)))
        self.custom_list.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.custom_list.customContextMenuRequested.connect(self._on_custom_context_menu)
        layout.addWidget(self.custom_list)
        # A11 : état vide explicite quand aucun provider tiers n'est ajouté
        self.custom_empty = QLabel(tr("providers.custom_empty"))
        self.custom_empty.setObjectName("customEmpty")
        self.custom_empty.setVisible(not self.settings.extra_providers)
        layout.addWidget(self.custom_empty)

        burst_row = QHBoxLayout()
        self.burst_btn = QPushButton("Installer / mettre a jour Burst (providers tiers)")
        self.burst_btn.setObjectName("secondary")
        self.burst_btn.clicked.connect(self._on_burst)
        self.burst_status = QLabel("")
        self.burst_status.setObjectName("subtitle")
        burst_row.addWidget(self.burst_btn)
        burst_row.addWidget(self.burst_status, 1)
        layout.addLayout(burst_row)

        add_row = QHBoxLayout()
        self.custom_input = QLineEdit()
        self.custom_input.setPlaceholderText("Nom ou URL du provider tiers...")
        add_btn = QPushButton("Ajouter")
        add_btn.clicked.connect(self._on_add_custom)
        test_btn = QPushButton("Tester")
        test_btn.setObjectName("secondary")
        test_btn.clicked.connect(self._on_test)
        export_btn = QPushButton("Exporter JSON")
        export_btn.setObjectName("secondary")
        export_btn.clicked.connect(self._on_export)
        add_row.addWidget(self.custom_input, 1)
        add_row.addWidget(add_btn)
        add_row.addWidget(test_btn)
        add_row.addWidget(export_btn)
        layout.addSpacing(8)
        layout.addLayout(add_row)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok)
        buttons.accepted.connect(self._save_legal_state)
        buttons.accepted.connect(self.accept)
        layout.addWidget(buttons)

    def _toggle_legal(self, item) -> None:
        """Clic sur une ligne legal (la case est recouverte par le RowWidget)."""
        item.setCheckState(
            Qt.CheckState.Unchecked if item.checkState() == Qt.CheckState.Checked else Qt.CheckState.Checked
        )

    def _save_legal_state(self) -> None:
        """Persiste les providers legaux decoches (appliques au prochain lancement)."""
        disabled = []
        for i in range(self.legal_list.count()):
            item = self.legal_list.item(i)
            if item.checkState() != Qt.CheckState.Checked:
                pid = item.data(Qt.ItemDataRole.UserRole)
                if pid:
                    disabled.append(str(pid))
        self.settings.disabled_providers = disabled

    def _on_custom_context_menu(self, pos) -> None:
        item = self.custom_list.itemAt(pos)
        if item is None:
            return
        row = self.custom_list.row(item)
        menu = QMenu(self)
        act = menu.addAction(tr("providers.remove"))
        if menu.exec(self.custom_list.viewport().mapToGlobal(pos)) is act:
            self._remove_custom(row)

    def _remove_custom(self, row: int) -> None:
        if 0 <= row < self.custom_list.count():
            name = self.custom_list.item(row).text()
            if name in self.settings.extra_providers:
                self.settings.extra_providers.remove(name)
            self.custom_list.takeItem(row)
            self.custom_empty.setVisible(self.custom_list.count() == 0)

    def _on_burst(self) -> None:
        from ..burst import BurstError, ensure_burst
        from ..config import default_config_dir
        from ..daemon.client import ElementumClient

        QMessageBox.warning(
            self,
            "Providers tiers",
            "Burst active automatiquement des sources tierces (sites de torrents). "
            "L'utilisation de ces sources est sous votre seule responsabilite. "
            "La liste des providers est recuperee a la volee depuis le depot officiel, "
            "jamais stockee dans Pitare.",
        )
        self.burst_btn.setEnabled(False)
        self.burst_status.setText("Telechargement de Burst...")
        QApplication.processEvents()
        try:
            client = ElementumClient(port=self.settings.daemon_port)
            recap = ensure_burst(default_config_dir() / "burst", client)
            act = recap.get("activation", {})
            self.burst_status.setText(
                f"Burst {recap['version']} : {recap['providers_count']} providers, "
                f"{len(act.get('enabled', []))} actives"
            )
        except BurstError as exc:
            self.burst_status.setText(f"Echec: {exc}")
        finally:
            self.burst_btn.setEnabled(True)

    def _on_test(self) -> None:
        import requests

        url = self.custom_input.text().strip()
        if not url:
            return
        try:
            resp = requests.head(url, timeout=8, allow_redirects=True)
            QMessageBox.information(self, "Test", f"{url} -> HTTP {resp.status_code}")
        except Exception as exc:
            QMessageBox.warning(self, "Test", f"Echec: {exc}")

    def _on_export(self) -> None:
        import json
        from PySide6.QtWidgets import QFileDialog

        path, _ = QFileDialog.getSaveFileName(self, "Exporter la liste des providers", "providers.json", "JSON (*.json)")
        if path:
            data = {"legal": load_legal_providers(), "custom": self.settings.extra_providers}
            with open(path, "w", encoding="utf-8") as fh:
                json.dump(data, fh, indent=2, ensure_ascii=False)

    def _on_add_custom(self) -> None:
        name = self.custom_input.text().strip()
        if not name:
            return
        QMessageBox.warning(self, "Avertissement", LEGAL_WARNING)
        self.settings.extra_providers.append(name)
        self.custom_list.addItem(QListWidgetItem(name))
        self.custom_empty.setVisible(False)
        self.custom_input.clear()
