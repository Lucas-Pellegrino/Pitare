"""Boite de dialogue des parametres (port daemon, cache, lecteur, sous-titres, theme)."""

from __future__ import annotations

from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QSpinBox,
)

from ..config import Settings


class SettingsDialog(QDialog):
    def __init__(self, settings: Settings, parent=None) -> None:
        super().__init__(parent)
        from .theme import apply_dialog_shadow

        apply_dialog_shadow(self)
        self.settings = settings
        from ..i18n import tr

        self.setWindowTitle(tr("sidebar.settings"))

        form = QFormLayout(self)
        form.setContentsMargins(24, 20, 24, 20)
        form.setSpacing(10)
        title = QLabel(tr("sidebar.settings"))
        title.setObjectName("title")
        form.addRow(title)
        sep = QFrame()
        sep.setObjectName("separator")
        sep.setFrameShape(QFrame.Shape.HLine)
        form.addRow(sep)
        self.port = QSpinBox()
        self.port.setRange(1, 65535)
        self.port.setValue(settings.daemon_port)
        form.addRow("Port du daemon Elementum :", self.port)

        self.daemon_path = QLineEdit(settings.daemon_path)
        form.addRow("Chemin du daemon :", self.daemon_path)

        self.cache_path = QLineEdit(settings.torrent_cache_path)
        form.addRow("Cache torrents :", self.cache_path)

        self.player_path = QLineEdit(settings.player_path)
        form.addRow("Chemin du lecteur :", self.player_path)
        self.player_choice = QComboBox()
        self.player_choice.addItems(["auto (mpv puis vlc)", "mpv", "vlc"])
        self.player_choice.setCurrentIndex({"auto": 0, "mpv": 1, "vlc": 2}.get(settings.player_choice, 0))
        form.addRow("Lecteur :", self.player_choice)

        self.sub_lang = QLineEdit(settings.subtitle_language)
        form.addRow("Langue des sous-titres :", self.sub_lang)

        self.sub_fallback = QLineEdit(settings.subtitle_fallback_language)
        form.addRow("Langue de repli (VO) :", self.sub_fallback)

        self.os_user = QLineEdit(settings.opensubtitles_username)
        form.addRow("OpenSubtitles (optionnel) :", self.os_user)

        self.autostart = QCheckBox("Lancer le daemon automatiquement au demarrage")
        self.autostart.setChecked(settings.autostart_daemon)
        form.addRow(self.autostart)

        self.auto_next_ep = QCheckBox("Lire l'épisode suivant automatiquement à la fin d'un épisode")
        self.auto_next_ep.setChecked(settings.auto_next_episode)
        form.addRow(self.auto_next_ep)

        self.auto_update = QCheckBox("Verifier/installer les mises a jour d'Elementum au lancement")
        self.auto_update.setChecked(settings.auto_update_daemon)
        form.addRow(self.auto_update)

        self.install_dir = QLineEdit(settings.daemon_install_dir)
        form.addRow("Repertoire d'installation du daemon :", self.install_dir)

        self.theme = QComboBox()
        self.theme.addItems(["dark", "light"])
        self.theme.setCurrentText(settings.theme)
        form.addRow("Theme :", self.theme)

        self.accent = QLineEdit(settings.accent_color)
        form.addRow("Couleur d'accent (#RRGGBB) :", self.accent)

        self.density = QComboBox()
        self.density.addItems(["comfortable", "compact"])
        self.density.setCurrentText(settings.density)
        form.addRow("Densite :", self.density)

        self.tv_mode = QCheckBox("Mode TV (gros caracteres, navigation clavier)")
        self.tv_mode.setChecked(settings.tv_mode)
        form.addRow(self.tv_mode)

        self.language = QComboBox()
        self.language.addItems(["fr", "en"])
        self.language.setCurrentText(settings.language)
        form.addRow("Langue :", self.language)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self._on_accept)
        buttons.rejected.connect(self.reject)
        providers_btn = QPushButton("Gérer les providers (sources, Burst)...")
        providers_btn.setObjectName("secondary")
        providers_btn.clicked.connect(self._open_providers)
        row = QHBoxLayout()
        row.addWidget(providers_btn)
        row.addWidget(buttons)
        form.addRow(row)

    def _open_providers(self) -> None:
        from .providers_dialog import ProvidersDialog

        ProvidersDialog(self.settings, self).exec()

    def _on_accept(self) -> None:
        self.settings.daemon_port = self.port.value()
        self.settings.daemon_path = self.daemon_path.text().strip() or "elementum"
        self.settings.autostart_daemon = self.autostart.isChecked()
        self.settings.auto_next_episode = self.auto_next_ep.isChecked()
        self.settings.auto_update_daemon = self.auto_update.isChecked()
        self.settings.daemon_install_dir = self.install_dir.text().strip()
        self.settings.torrent_cache_path = self.cache_path.text().strip()
        self.settings.player_path = self.player_path.text().strip() or "mpv"
        self.settings.player_choice = ["auto", "mpv", "vlc"][self.player_choice.currentIndex()]
        self.settings.subtitle_language = self.sub_lang.text().strip() or "fr"
        self.settings.subtitle_fallback_language = self.sub_fallback.text().strip() or "en"
        self.settings.opensubtitles_username = self.os_user.text().strip()
        self.settings.theme = self.theme.currentText()
        self.settings.accent_color = self.accent.text().strip() or "#4F46E5"
        self.settings.density = self.density.currentText()
        self.settings.tv_mode = self.tv_mode.isChecked()
        self.settings.language = self.language.currentText()
        self.accept()
