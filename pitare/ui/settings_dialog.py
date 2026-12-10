"""Boîte de dialogue des paramètres, groupée en sections (Daemon, Lecteur,
Sous-titres, Comportement, Apparence) et internationalisée."""

from __future__ import annotations

import re

from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from ..config import Settings
from ..i18n import tr


class SettingsDialog(QDialog):
    def __init__(self, settings: Settings, parent=None) -> None:
        super().__init__(parent)
        from .theme import apply_dialog_shadow

        apply_dialog_shadow(self)
        self.settings = settings
        self._ok_btn: QPushButton | None = None  # renseigne apres le QDialogButtonBox

        self.setWindowTitle(tr("sidebar.settings"))

        # contenu scrollable (le dialogue peut depasser la hauteur de l'ecran),
        # boutons toujours visibles en bas
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        scroll = QScrollArea()
        scroll.setObjectName("settingsScroll")
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        content = QWidget()
        form = QFormLayout(content)
        form.setContentsMargins(24, 20, 24, 20)
        form.setSpacing(10)
        scroll.setWidget(content)
        outer.addWidget(scroll, 1)
        title = QLabel(tr("sidebar.settings"))
        title.setObjectName("title")
        form.addRow(title)
        sep = QFrame()
        sep.setObjectName("separator")
        sep.setFrameShape(QFrame.Shape.HLine)
        form.addRow(sep)

        # --- Daemon ---
        form.addRow(self._section(tr("settings.section.daemon")))
        self.port = QSpinBox()
        self.port.setRange(1, 65535)
        self.port.setValue(settings.daemon_port)
        form.addRow(tr("settings.daemon_port"), self.port)

        self.daemon_path = QLineEdit(settings.daemon_path)
        form.addRow(tr("settings.daemon_path"), self._path_field(self.daemon_path, "file", "daemon_browse"))

        self.cache_path = QLineEdit(settings.torrent_cache_path)
        form.addRow(tr("settings.cache_path"), self._path_field(self.cache_path, "dir", "cache_browse"))

        self.install_dir = QLineEdit(settings.daemon_install_dir)
        form.addRow(tr("settings.install_dir"), self._path_field(self.install_dir, "dir", "install_browse"))

        self.autostart = QCheckBox(tr("settings.autostart"))
        self.autostart.setChecked(settings.autostart_daemon)
        form.addRow(self.autostart)

        self.auto_update = QCheckBox(tr("settings.auto_update"))
        self.auto_update.setChecked(settings.auto_update_daemon)
        form.addRow(self.auto_update)

        # --- Lecteur ---
        form.addRow(self._section(tr("settings.section.player")))
        self.player_path = QLineEdit(settings.player_path)
        form.addRow(tr("settings.player_path"), self._path_field(self.player_path, "file", "player_browse"))

        self.player_choice = QComboBox()
        self.player_choice.addItems(["auto (mpv puis vlc)", "mpv", "vlc"])
        self.player_choice.setCurrentIndex({"auto": 0, "mpv": 1, "vlc": 2}.get(settings.player_choice, 0))
        form.addRow(tr("settings.player_choice"), self.player_choice)

        # --- Sous-titres ---
        form.addRow(self._section(tr("settings.section.subtitles")))
        self.sub_lang = QLineEdit(settings.subtitle_language)
        form.addRow(tr("settings.sub_lang"), self.sub_lang)

        self.sub_fallback = QLineEdit(settings.subtitle_fallback_language)
        form.addRow(tr("settings.sub_fallback"), self.sub_fallback)

        self.os_user = QLineEdit(settings.opensubtitles_username)
        form.addRow(tr("settings.os_user"), self.os_user)

        self.ask_subtitles = QCheckBox(tr("settings.ask_subtitles"))
        self.ask_subtitles.setChecked(settings.ask_subtitle_language)
        form.addRow(self.ask_subtitles)

        # --- Comportement ---
        form.addRow(self._section(tr("settings.section.behavior")))
        self.auto_next_ep = QCheckBox(tr("settings.auto_next"))
        self.auto_next_ep.setChecked(settings.auto_next_episode)
        form.addRow(self.auto_next_ep)

        # --- Apparence ---
        form.addRow(self._section(tr("settings.section.appearance")))
        self.theme = QComboBox()
        self.theme.addItems(["dark", "light"])
        self.theme.setCurrentText(settings.theme)
        form.addRow(tr("settings.theme"), self.theme)

        self.accent = QLineEdit(settings.accent_color)
        accent_row = QWidget()
        ah = QHBoxLayout(accent_row)
        ah.setContentsMargins(0, 0, 0, 0)
        ah.setSpacing(8)
        ah.addWidget(self.accent, 1)
        self.accent_swatch = QLabel()  # pastille d'aperçu de la couleur
        self.accent_swatch.setFixedSize(18, 18)
        ah.addWidget(self.accent_swatch)
        form.addRow(tr("settings.accent"), accent_row)
        self.accent.textChanged.connect(self._on_accent_changed)

        self.density = QComboBox()
        self.density.addItems(["comfortable", "compact"])
        self.density.setCurrentText(settings.density)
        form.addRow(tr("settings.density"), self.density)

        self.tv_mode = QCheckBox(tr("settings.tv_mode"))
        self.tv_mode.setChecked(settings.tv_mode)
        form.addRow(self.tv_mode)

        self.language = QComboBox()
        self.language.addItems(["fr", "en"])
        self.language.setCurrentText(settings.language)
        form.addRow(tr("settings.language"), self.language)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        self._ok_btn = buttons.button(QDialogButtonBox.StandardButton.Ok)
        self._on_accent_changed(self.accent.text())  # etat initial de la validation
        buttons.accepted.connect(self._on_accept)
        buttons.rejected.connect(self.reject)
        providers_btn = QPushButton(tr("settings.providers_btn"))
        providers_btn.setObjectName("secondary")
        providers_btn.clicked.connect(self._open_providers)
        bottom = QHBoxLayout()
        bottom.setContentsMargins(24, 8, 24, 16)
        bottom.addWidget(providers_btn)
        bottom.addStretch(1)
        bottom.addWidget(buttons)
        outer.addLayout(bottom)

        # hauteur plafonnee a l'ecran : tout le contenu reste accessible via le scroll
        self.setMinimumWidth(560)
        screen = self.screen() or QApplication.primaryScreen()
        avail = screen.availableGeometry() if screen is not None else None
        hint = self.sizeHint()
        max_h = (avail.height() - 60) if avail is not None else hint.height()
        self.resize(max(560, hint.width()), min(hint.height(), max_h))

    def _path_field(self, line: QLineEdit, kind: str, attr: str) -> QWidget:
        """Champ chemin + bouton Parcourir (QFileDialog fichier ou dossier)."""
        row = QWidget()
        h = QHBoxLayout(row)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(6)
        h.addWidget(line, 1)
        btn = QPushButton(tr("settings.browse"))
        btn.setObjectName("secondary")

        def _pick() -> None:
            if kind == "dir":
                path = QFileDialog.getExistingDirectory(self, tr("settings.browse"), line.text() or "")
            else:
                path, _ = QFileDialog.getOpenFileName(self, tr("settings.browse"), line.text() or "")
            if path:
                line.setText(path)

        btn.clicked.connect(_pick)
        h.addWidget(btn)
        setattr(self, attr, btn)
        return row

    @staticmethod
    def _valid_accent(text: str) -> bool:
        return re.fullmatch(r"#[0-9a-fA-F]{6}", text.strip()) is not None

    def _on_accent_changed(self, text: str) -> None:
        ok = self._valid_accent(text)
        if self._ok_btn is not None:
            self._ok_btn.setEnabled(ok)
        color = text.strip() if ok else "transparent"
        self.accent_swatch.setStyleSheet(
            f"background: {color}; border-radius: 4px; border: 1px solid rgba(128,128,128,0.4);"
        )

    @staticmethod
    def _section(text: str) -> QLabel:
        lbl = QLabel(text)
        lbl.setObjectName("sectionLabel")
        lbl.setContentsMargins(0, 8, 0, 0)
        return lbl

    def _open_providers(self) -> None:
        from .providers_dialog import ProvidersDialog

        ProvidersDialog(self.settings, self).exec()

    def _on_accept(self) -> None:
        self.settings.daemon_port = self.port.value()
        self.settings.daemon_path = self.daemon_path.text().strip() or "elementum"

        self.settings.autostart_daemon = self.autostart.isChecked()
        self.settings.auto_next_episode = self.auto_next_ep.isChecked()
        self.settings.auto_update_daemon = self.auto_update.isChecked()
        self.settings.ask_subtitle_language = self.ask_subtitles.isChecked()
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
