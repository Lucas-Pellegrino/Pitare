"""Boite de dialogue des parametres (port daemon, cache, lecteur, sous-titres, theme)."""

from __future__ import annotations

from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QLineEdit,
    QSpinBox,
)

from ..config import Settings


class SettingsDialog(QDialog):
    def __init__(self, settings: Settings, parent=None) -> None:
        super().__init__(parent)
        self.settings = settings
        self.setWindowTitle("Parametres")

        form = QFormLayout(self)
        self.port = QSpinBox()
        self.port.setRange(1, 65535)
        self.port.setValue(settings.daemon_port)
        form.addRow("Port du daemon Elementum :", self.port)

        self.daemon_path = QLineEdit(settings.daemon_path)
        form.addRow("Chemin du daemon :", self.daemon_path)

        self.cache_path = QLineEdit(settings.torrent_cache_path)
        form.addRow("Cache torrents :", self.cache_path)

        self.player_path = QLineEdit(settings.player_path)
        form.addRow("Lecteur externe :", self.player_path)

        self.sub_lang = QLineEdit(settings.subtitle_language)
        form.addRow("Langue des sous-titres :", self.sub_lang)

        self.sub_fallback = QLineEdit(settings.subtitle_fallback_language)
        form.addRow("Langue de repli (VO) :", self.sub_fallback)

        self.os_user = QLineEdit(settings.opensubtitles_username)
        form.addRow("OpenSubtitles (optionnel) :", self.os_user)

        self.theme = QComboBox()
        self.theme.addItems(["dark", "light"])
        self.theme.setCurrentText(settings.theme)
        form.addRow("Theme :", self.theme)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self._on_accept)
        buttons.rejected.connect(self.reject)
        form.addRow(buttons)

    def _on_accept(self) -> None:
        self.settings.daemon_port = self.port.value()
        self.settings.daemon_path = self.daemon_path.text().strip() or "elementum"
        self.settings.torrent_cache_path = self.cache_path.text().strip()
        self.settings.player_path = self.player_path.text().strip() or "mpv"
        self.settings.subtitle_language = self.sub_lang.text().strip() or "fr"
        self.settings.subtitle_fallback_language = self.sub_fallback.text().strip() or "en"
        self.settings.opensubtitles_username = self.os_user.text().strip()
        self.settings.theme = self.theme.currentText()
        self.accept()
