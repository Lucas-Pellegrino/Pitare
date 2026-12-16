"""Onglet Paramètres : sections générales + providers, appliqués via save_settings.

Remplace l'ancienne SettingsDialog : la vue vit dans le QStackedWidget de
MainWindow (index 7) et émet settings_applied quand on clique Appliquer.
"""

from __future__ import annotations

import json
import re
from importlib import resources

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QAbstractButton,
    QApplication,
    QCheckBox,
    QComboBox,
    QFileDialog,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSlider,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from ..config import (
    TEXT_SCALE_MAX,
    TEXT_SCALE_MIN,
    Settings,
    app_cache_size,
    clear_app_cache,
    default_config_dir,
    save_settings,
)
from ..i18n import tr, tr_plural
from . import icons as ui_icons
from .tokens import tokens

def load_legal_providers() -> list[dict]:
    ref = resources.files("pitare.providers").joinpath("legal_providers.json")
    return json.loads(ref.read_text(encoding="utf-8"))["providers"]


class SettingsView(QWidget):
    settings_applied = Signal()
    daemon_restarted = Signal(bool)  # ok -> MainWindow rafraîchit le pill de santé

    def __init__(self, settings: Settings, client, manager=None, parent=None) -> None:
        super().__init__(parent)
        self.settings = settings
        self.client = client
        self.manager = manager
        self._providers_worker = None
        self._burst_worker = None
        self._apply_btn: QPushButton | None = None  # renseigne apres creation

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        self._section_labels: list = []
        # champ de recherche des réglages (recherche 2026)
        search_row = QHBoxLayout()
        search_row.setContentsMargins(24, 12, 24, 0)
        self.settings_search = QLineEdit()
        self.settings_search.setObjectName("settingsSearch")
        self.settings_search.setPlaceholderText(tr("settings.search.ph"))
        self.settings_search.setClearButtonEnabled(True)
        self.settings_search.textChanged.connect(self._apply_settings_filter)
        search_row.addWidget(self.settings_search)
        outer.addLayout(search_row)
        scroll = QScrollArea()
        scroll.setObjectName("settingsScroll")
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setAlignment(Qt.AlignmentFlag.AlignHCenter)  # contenu centré, max 1080 px
        content = QWidget()
        content.setMaximumWidth(1080)
        form = QFormLayout(content)
        self._form = form
        form.setContentsMargins(24, 16, 24, 16)
        form.setSpacing(12)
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

        restart_row = QHBoxLayout()
        self.restart_btn = QPushButton(tr("settings.daemon_restart"))
        self.restart_btn.setObjectName("secondary")
        self.restart_btn.clicked.connect(self._on_restart_daemon)
        self.restart_status = QLabel("")
        self.restart_status.setObjectName("subtitle")
        restart_row.addWidget(self.restart_btn)
        restart_row.addWidget(self.restart_status, 1)
        form.addRow(restart_row)

        purge_row = QHBoxLayout()
        self.purge_btn = QPushButton(tr("settings.daemon_purge"))
        self.purge_btn.setObjectName("secondary")
        self.purge_btn.clicked.connect(self._on_purge_daemon)
        self.purge_status = QLabel("")
        self.purge_status.setObjectName("subtitle")
        purge_row.addWidget(self.purge_btn)
        purge_row.addWidget(self.purge_status, 1)
        form.addRow(purge_row)

        # --- Lecteur ---
        form.addRow(self._section(tr("settings.section.player")))
        self.player_path = QLineEdit(settings.player_path)
        form.addRow(tr("settings.player_path"), self._path_field(self.player_path, "file", "player_browse"))

        self.player_choice = QComboBox()
        self.player_choice.addItems([tr("settings.player_auto"), "mpv", "vlc"])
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
        form.addRow(self._section(tr("settings.section.anime")))
        self.origin_boxes = {}
        origins_row = QWidget()
        oh = QHBoxLayout(origins_row)
        oh.setContentsMargins(0, 0, 0, 0)
        oh.setSpacing(12)
        # [] est un choix valide (« aucune origine supplémentaire ») : distinct de None/absent -> défaut ["FR"] (constat #20)
        origins = settings.anime_tmdb_origins if settings.anime_tmdb_origins is not None else ["FR"]
        for code, label_key in (("JP", "settings.anime.origin.jp"), ("FR", "settings.anime.origin.fr"),
                                ("CN", "settings.anime.origin.cn"), ("KR", "settings.anime.origin.kr"),
                                ("TW", "settings.anime.origin.tw")):
            cb = QCheckBox(tr(label_key))
            cb.setChecked(code in origins)
            self.origin_boxes[code] = cb
            oh.addWidget(cb)
        oh.addStretch(1)
        form.addRow(tr("settings.anime.origins"), origins_row)
        origins_hint = QLabel(tr("settings.anime.origins.hint"))
        origins_hint.setWordWrap(True)
        form.addRow("", origins_hint)

        form.addRow(self._section(tr("settings.section.behavior")))
        self.auto_next_ep = QCheckBox(tr("settings.auto_next"))
        self.auto_next_ep.setChecked(settings.auto_next_episode)
        form.addRow(self.auto_next_ep)

        cache_row = QHBoxLayout()
        self.cache_clear_btn = QPushButton(tr("settings.cache_clear"))
        self.cache_clear_btn.setObjectName("secondary")
        self.cache_clear_btn.clicked.connect(self._on_clear_cache)
        self.cache_status = QLabel("")
        self.cache_status.setObjectName("subtitle")
        cache_row.addWidget(self.cache_clear_btn)
        cache_row.addWidget(self.cache_status, 1)
        form.addRow(cache_row)

        # --- Providers ---
        form.addRow(self._section(tr("settings.section.providers")))

        # (a) providers legaux preconfigures
        legal = load_legal_providers()
        self._legal_ids = {str(p.get("id") or p["name"]) for p in legal}
        form.addRow(QLabel(tr("settings.providers.legal")))
        self.legal_list = QListWidget()
        self.legal_list.setMinimumHeight(120)
        for provider in legal:
            item = QListWidgetItem(f'{provider["name"]} — {provider["description"]}')
            pid = str(provider.get("id") or provider["name"])
            item.setData(Qt.ItemDataRole.UserRole, pid)
            enabled = provider.get("enabled", True) and pid not in settings.disabled_providers
            item.setCheckState(Qt.CheckState.Checked if enabled else Qt.CheckState.Unchecked)
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)  # case cliquable (toggle via itemChanged)
            self.legal_list.addItem(item)
        self.legal_list.itemChanged.connect(self._on_legal_changed)
        form.addRow(self.legal_list)

        # (b) providers tiers du daemon (Burst) — lus en live via client.list_providers()
        form.addRow(QLabel(tr("settings.providers.daemon")))
        self.daemon_list = QListWidget()
        self.daemon_list.setMinimumHeight(140)
        self.daemon_list.itemChanged.connect(self._on_daemon_provider_toggled)
        form.addRow(self.daemon_list)
        self.daemon_empty = QLabel(tr("settings.providers.daemon_empty"))
        self.daemon_empty.setObjectName("customEmpty")
        form.addRow(self.daemon_empty)
        burst_row = QHBoxLayout()
        self.burst_btn = QPushButton(tr("settings.providers.burst_btn"))
        self.burst_btn.setObjectName("secondary")
        self.burst_btn.clicked.connect(self._on_burst)
        self.burst_status = QLabel("")
        self.burst_status.setObjectName("subtitle")
        burst_row.addWidget(self.burst_btn)
        burst_row.addWidget(self.burst_status, 1)
        form.addRow(burst_row)

        # (c) définitions personnalisées (format Burst JSON) déposées dans daemon/providers
        form.addRow(QLabel(tr("settings.providers.custom")))
        self.custom_list = QListWidget()
        self.custom_list.setMinimumHeight(80)
        form.addRow(self.custom_list)
        self.custom_empty = QLabel(tr("settings.providers.custom_empty"))
        self.custom_empty.setObjectName("customEmpty")
        self.custom_empty.setWordWrap(True)
        form.addRow(self.custom_empty)
        crow = QHBoxLayout()
        add_btn = QPushButton(tr("settings.providers.custom_add"))
        add_btn.clicked.connect(self._on_add_custom_file)
        rm_btn = QPushButton(tr("settings.providers.custom_remove"))
        rm_btn.setObjectName("secondary")
        rm_btn.clicked.connect(self._on_remove_custom_file)
        op_btn = QPushButton(tr("settings.providers.custom_open_dir"))
        op_btn.setObjectName("secondary")
        op_btn.clicked.connect(self._on_open_custom_dir)
        ref_btn = QPushButton(tr("settings.providers.custom_reference"))
        ref_btn.setObjectName("secondary")
        ref_btn.clicked.connect(self._on_open_reference)
        crow.addWidget(add_btn)
        crow.addWidget(rm_btn)
        crow.addWidget(op_btn)
        crow.addWidget(ref_btn)
        crow.addStretch(1)
        form.addRow(crow)
        self.custom_note = QLabel(tr("settings.providers.custom_note"))
        self.custom_note.setObjectName("subtitle")
        form.addRow(self.custom_note)
        self.refresh_custom_files()

        # --- Apparence ---
        form.addRow(self._section(tr("settings.section.appearance")))
        # Thème clair supprimé (2026-12-13) : dark est le seul thème, plus de combo.
        self.accent = QLineEdit(settings.accent_color)
        accent_row = QWidget()
        ah = QHBoxLayout(accent_row)
        ah.setContentsMargins(0, 0, 0, 0)
        ah.setSpacing(8)
        ah.addWidget(self.accent, 1)
        self.accent_swatch = QLabel()  # pastille d'aperçu de la couleur
        self.accent_swatch.setFixedSize(18, 18)
        ah.addWidget(self.accent_swatch)
        # colorpicker : bouton goutte -> QColorDialog, écrit la hex dans le champ
        self.accent_pick_btn = QPushButton(ui_icons.icon("drop", 14, tokens()["text"]), "")
        self.accent_pick_btn.setObjectName("secondary")
        self.accent_pick_btn.setProperty("iconOnly", True)  # QSS : padding 0 pour les icônes
        self.accent_pick_btn.setFixedSize(26, 26)
        self.accent_pick_btn.setToolTip(tr("settings.accent.pick"))
        self.accent_pick_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.accent_pick_btn.clicked.connect(self._pick_accent_color)
        ah.addWidget(self.accent_pick_btn)
        form.addRow(tr("settings.accent"), accent_row)
        self.accent.textChanged.connect(self._on_accent_changed)

        self.density = QComboBox()
        self.density.addItem(tr("settings.density_comfortable"), "comfortable")
        self.density.addItem(tr("settings.density_compact"), "compact")
        idx = self.density.findData(settings.density)
        self.density.setCurrentIndex(idx if idx >= 0 else 0)
        form.addRow(tr("settings.density"), self.density)

        # Slider taille du texte (80-200 %) : appliqué immédiatement au relâchement
        self.text_scale = QSlider(Qt.Orientation.Horizontal)
        self.text_scale.setRange(TEXT_SCALE_MIN, TEXT_SCALE_MAX)
        self.text_scale.setSingleStep(10)
        self.text_scale.setPageStep(20)
        self.text_scale.setValue(settings.text_scale)
        self.text_scale_value = QLabel(f"{settings.text_scale} %")
        self.text_scale_value.setObjectName("subtitle")
        text_scale_row = QWidget()
        tsh = QHBoxLayout(text_scale_row)
        tsh.setContentsMargins(0, 0, 0, 0)
        tsh.setSpacing(8)
        tsh.addWidget(self.text_scale, 1)
        tsh.addWidget(self.text_scale_value)
        form.addRow(tr("settings.text_size"), text_scale_row)
        self.text_scale.valueChanged.connect(lambda v: self.text_scale_value.setText(f"{v} %"))
        self.text_scale.sliderReleased.connect(self._on_text_scale_released)
        text_scale_hint = QLabel(tr("settings.text_size.hint"))
        text_scale_hint.setObjectName("subtitle")
        text_scale_hint.setWordWrap(True)
        form.addRow("", text_scale_hint)

        self.tv_mode = QCheckBox(tr("settings.tv_mode"))
        self.tv_mode.setChecked(settings.tv_mode)
        form.addRow(self.tv_mode)

        self.reduce_motion = QCheckBox(tr("settings.reduce_motion"))
        self.reduce_motion.setChecked(settings.reduce_motion)
        form.addRow(self.reduce_motion)

        self.win11_frameless = QCheckBox(tr("settings.win11_frameless"))
        self.win11_frameless.setChecked(getattr(settings, "win11_frameless", True))
        form.addRow(self.win11_frameless)

        self.win11_mica = QCheckBox(tr("settings.win11_mica"))
        self.win11_mica.setChecked(getattr(settings, "win11_mica", True))
        form.addRow(self.win11_mica)

        self.language = QComboBox()
        self.language.addItem(tr("settings.lang_fr"), "fr")
        self.language.addItem(tr("settings.lang_en"), "en")
        idx = self.language.findData(settings.language)
        self.language.setCurrentIndex(idx if idx >= 0 else 0)
        form.addRow(tr("settings.language"), self.language)

        # Barre d'actions sticky en bas du panneau (F13) : le contenu scrolle
        # au-dessus, Appliquer reste ancre au panneau (jamais flottant au coin fenetre).
        action_bar = QFrame()
        action_bar.setObjectName("settingsActionBar")
        bar_layout = QHBoxLayout(action_bar)
        bar_layout.setContentsMargins(24, 12, 24, 12)
        bar_layout.setSpacing(8)
        bar_layout.addStretch(1)
        self._apply_btn = QPushButton(tr("settings.apply"))
        self._apply_btn.setObjectName("applyBtn")
        self._apply_btn.clicked.connect(self._on_apply)
        bar_layout.addWidget(self._apply_btn)
        outer.addWidget(action_bar)

        self._on_accent_changed(self.accent.text())  # etat initial de la validation

    def _path_field(self, line: QLineEdit, kind: str, attr: str) -> QWidget:
        """Champ chemin + bouton Parcourir (QFileDialog fichier ou dossier)."""

        row = QWidget()
        h = QHBoxLayout(row)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(8)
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

    def _on_text_scale_released(self) -> None:
        """Taille du texte : appliquée immédiatement au relâchement du slider
        (sans attendre le bouton Appliquer) et persistée dans settings.json."""
        self.settings.text_scale = self.text_scale.value()
        save_settings(self.settings, default_config_dir() / "settings.json")
        self.settings_applied.emit()

    def _on_accent_changed(self, text: str) -> None:
        ok = self._valid_accent(text)
        if self._apply_btn is not None:
            self._apply_btn.setEnabled(ok)
        color = text.strip() if ok else "transparent"
        self.accent_swatch.setStyleSheet(
            f"background: {color}; border-radius: 4px; border: 1px solid rgba(128,128,128,0.4);"
        )

    def _pick_accent_color(self) -> None:
        """Colorpicker : QColorDialog avec la couleur courante présélectionnée ; la hex
        choisie est écrite dans le champ (setText -> _on_accent_changed met à jour la
        pastille + le bouton Appliquer). Annulation (QColor invalide) = aucun changement."""
        from PySide6.QtGui import QColor
        from PySide6.QtWidgets import QColorDialog

        text = self.accent.text().strip()
        current = QColor(text) if self._valid_accent(text) else QColor(self.settings.accent_color)
        if not current.isValid():
            current = QColor("#4F46E5")
        color = QColorDialog.getColor(current, self, tr("settings.accent.pick"))
        if color.isValid():
            self.accent.setText(color.name().upper())

    def _section(self, text: str) -> QLabel:
        """Titre de section ; enregistré pour la recherche (filtrage des lignes)."""
        lbl = QLabel(text)
        lbl.setObjectName("sectionLabel")
        lbl.setContentsMargins(0, 8, 0, 0)
        self._section_labels.append(lbl)
        return lbl

    def _apply_settings_filter(self, text: str) -> None:
        """Filtre les lignes du formulaire (recherche 2026 : champ de recherche settings).
        Une section reste visible si elle matche ou si une de ses lignes matche."""
        q = text.strip().lower()
        form = self._form
        n = form.rowCount()
        texts, is_section = [], []
        for i in range(n):
            lw = None
            fw = None
            for role in (QFormLayout.ItemRole.LabelRole, QFormLayout.ItemRole.SpanningRole):
                it = form.itemAt(i, role)
                if it is not None and it.widget() is not None:
                    lw = it.widget()
                    break
            fld_it = form.itemAt(i, QFormLayout.ItemRole.FieldRole)
            fw = fld_it.widget() if fld_it else None
            is_section.append(lw is not None and lw in self._section_labels)
            parts = []
            for w in (lw, fw):
                if w is None:
                    continue
                if isinstance(w, QLineEdit):
                    parts.append(w.text())
                elif isinstance(w, QComboBox):
                    parts.append(w.currentText())
                elif isinstance(w, QAbstractButton):
                    parts.append(w.text())
                elif isinstance(w, QLabel):
                    parts.append(w.text())
                parts.append(w.toolTip() or "")
            texts.append(" ".join(parts).lower())
        if not q:
            for i in range(n):
                form.setRowVisible(i, True)
            return
        match = [q in t for t in texts]
        sec_of, cur = [-1] * n, -1
        for i in range(n):
            if is_section[i]:
                cur = i
            sec_of[i] = cur
        sec_match = {i for i in range(n)
                     if is_section[i] and (match[i] or any(sec_of[j] == i and match[j] for j in range(n)))}
        for i in range(n):
            if is_section[i]:
                form.setRowVisible(i, match[i] or i in sec_match)
            else:
                form.setRowVisible(i, match[i] or sec_of[i] in sec_match)

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self.refresh_daemon_providers()
        self.refresh_custom_files()

    def refresh_daemon_providers(self) -> None:
        """Liste les providers du daemon hors ids legaux (= Burst/tiers), en arrière-plan."""
        if getattr(self, "_providers_worker", None) is not None and self._providers_worker.isRunning():
            return
        from .workers import PollWorker, bind_worker

        w = PollWorker(lambda: self.client.list_providers(fast=True), self)
        bind_worker(self, '_providers_worker', w)
        w.done.connect(self._on_providers_done)
        w.failed.connect(self._on_providers_failed)
        w.start()

    def _on_providers_failed(self, _msg: str) -> None:
        self.daemon_empty.setText(tr("settings.providers.load_fail"))
        self.daemon_empty.setVisible(True)

    def _on_providers_done(self, providers: list) -> None:
        self.daemon_list.blockSignals(True)  # evite les toggles pendant le remplissage
        self.daemon_list.clear()
        tiers = [p for p in providers if str(p.get("id") or p.get("name")) not in self._legal_ids]
        self.daemon_empty.setVisible(not tiers)
        if not tiers:
            self.daemon_empty.setText(tr("settings.providers.daemon_empty"))
        for p in tiers:
            pid = str(p.get("id") or p.get("name"))
            item = QListWidgetItem(pid)
            item.setData(Qt.ItemDataRole.UserRole, pid)
            item.setCheckState(Qt.CheckState.Checked if p.get("enabled") else Qt.CheckState.Unchecked)
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            self.daemon_list.addItem(item)
        self.daemon_list.blockSignals(False)

    def _on_daemon_provider_toggled(self, item) -> None:
        pid = item.data(Qt.ItemDataRole.UserRole)
        enabled = item.checkState() == Qt.CheckState.Checked
        try:
            self.client.set_provider_enabled(pid, enabled)
            if enabled:
                # réactivation manuelle (ex. VPN) : remet le compteur d'échecs à zéro
                from ..providers.policy import record_provider_failure

                record_provider_failure(pid, "ok")
        except Exception as exc:
            item.setCheckState(Qt.CheckState.Unchecked if enabled else Qt.CheckState.Checked)
            self.burst_status.setText(str(exc))

    def _on_legal_changed(self) -> None:
        disabled = []
        for i in range(self.legal_list.count()):
            item = self.legal_list.item(i)
            if item.checkState() != Qt.CheckState.Checked:
                disabled.append(str(item.data(Qt.ItemDataRole.UserRole)))
        self.settings.disabled_providers = disabled

    def _on_burst(self) -> None:
        from ..burst import ensure_burst

        QMessageBox.warning(
            self,
            tr("settings.providers.burst_warning_title"),
            tr("settings.providers.burst_warning"),
        )
        self.burst_btn.setEnabled(False)
        self.burst_status.setText(tr("settings.providers.burst_running"))
        from .workers import PollWorker, bind_worker

        def fn():
            return ensure_burst(default_config_dir() / "burst", self.client)

        w = PollWorker(fn)
        bind_worker(self, '_burst_worker', w)
        w.done.connect(self._on_burst_done)
        w.failed.connect(self._on_burst_failed)
        w.start()

    def _on_burst_done(self, recap: dict) -> None:
        act = recap.get("activation", {})
        text = tr("settings.providers.burst_ok").format(
            version=recap["version"],
            count=recap["providers_count"],
            enabled=len(act.get("enabled", [])),
        )
        skipped = act.get("skipped") or []
        if skipped:
            text += " " + tr_plural("settings.providers.burst_skipped", len(skipped), n=len(skipped))
        failed = act.get("failed") or []
        if failed:
            shown = ", ".join(failed[:5]) + ("…" if len(failed) > 5 else "")
            text += " " + tr("settings.providers.burst_failed_ids").format(ids=shown)
        self.burst_status.setText(text)
        self.burst_btn.setEnabled(True)
        self.refresh_daemon_providers()  # les providers Burst apparaissent cochés

    def _on_burst_failed(self, msg: str) -> None:
        self.burst_status.setText(tr("settings.providers.burst_fail").format(error=msg))
        self.burst_btn.setEnabled(True)

    def refresh_custom_files(self) -> None:
        from ..providers_custom import REPLACEMENT_FILE, list_custom_files

        self.custom_list.clear()
        files = list_custom_files()
        for f in files:
            label = f.name + (f" ({tr('settings.providers.custom_replace_tag')})" if f.name == REPLACEMENT_FILE else "")
            item = QListWidgetItem(label)
            item.setData(Qt.ItemDataRole.UserRole, f.name)
            self.custom_list.addItem(item)
        self.custom_empty.setVisible(not files)

    def _on_add_custom_file(self) -> None:
        from pathlib import Path

        from PySide6.QtWidgets import QFileDialog

        from ..providers_custom import custom_providers_dir, install_definition_file, validate_definition_file

        path, _ = QFileDialog.getOpenFileName(self, tr("settings.providers.custom_add"), "", "JSON (*.json)")
        if not path:
            return
        QMessageBox.warning(
            self,
            tr("settings.providers.burst_warning_title"),
            tr("settings.providers.legal_warning"),
        )
        ids, err = validate_definition_file(Path(path))
        if err is not None:
            QMessageBox.warning(
                self,
                tr("settings.providers.custom_add"),
                tr("settings.providers.custom_install_fail").format(error=err),
            )
            return
        try:
            dest = install_definition_file(Path(path), custom_providers_dir())
        except ValueError as exc:
            QMessageBox.warning(
                self,
                tr("settings.providers.custom_add"),
                tr("settings.providers.custom_install_fail").format(error=exc),
            )
            return
        self.burst_status.setText(
            tr("settings.providers.custom_installed").format(name=dest.name, ids=", ".join(ids))
        )
        self.refresh_custom_files()

    def _on_remove_custom_file(self) -> None:
        from ..providers_custom import custom_providers_dir, remove_custom_file

        for item in self.custom_list.selectedItems():
            name = item.data(Qt.ItemDataRole.UserRole)
            if remove_custom_file(custom_providers_dir(), str(name)):
                self.custom_list.takeItem(self.custom_list.row(item))
        self.custom_empty.setVisible(self.custom_list.count() == 0)

    def _on_open_custom_dir(self) -> None:
        import os
        import subprocess

        from ..providers_custom import custom_providers_dir

        d = custom_providers_dir()
        d.mkdir(parents=True, exist_ok=True)
        if os.name == "nt":
            os.startfile(str(d))  # type: ignore[attr-defined]
        else:
            subprocess.Popen(["xdg-open", str(d)])

    def _on_open_reference(self) -> None:
        import os
        import subprocess

        from ..providers_custom import REFERENCE_FILE, custom_providers_dir

        ref = custom_providers_dir() / REFERENCE_FILE
        if not ref.is_file():
            return
        if os.name == "nt":
            os.startfile(str(ref))  # type: ignore[attr-defined]
        else:
            subprocess.Popen(["xdg-open", str(ref)])

    def _on_restart_daemon(self) -> None:
        """Kill + start du daemon via le DaemonManager, dans un QThread (bloque jusqu'à 30 s)."""
        if self.manager is None:
            return
        from PySide6.QtCore import QThread

        class _RestartWorker(QThread):
            done = Signal(bool)

            def run(self_inner) -> None:
                self.manager.stop()
                self_inner.done.emit(bool(self.manager.ensure_running()))

        self.restart_btn.setEnabled(False)
        self.restart_status.setText(tr("settings.daemon_restarting"))
        self._restart_worker = _RestartWorker(self)  # ref gardée : jamais de QThread détruit en vol
        self._restart_worker.done.connect(self._on_restart_done)
        self._restart_worker.start()

    def _on_restart_done(self, ok: bool) -> None:
        self.restart_btn.setEnabled(True)
        if ok:
            h = self.client.health()
            self.restart_status.setText(tr("settings.daemon_restart_ok").format(version=h.get("version") or "?"))
        else:
            self.restart_status.setText(tr("settings.daemon_restart_fail"))
        self.daemon_restarted.emit(ok)

    def _on_purge_daemon(self) -> None:
        from ..app import purge_extracted_daemon

        if (
            QMessageBox.question(
                self,
                tr("sidebar.settings"),
                tr("settings.daemon_purge_confirm"),
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            )
            != QMessageBox.StandardButton.Yes
        ):
            return
        removed = purge_extracted_daemon(default_config_dir() / "bin")
        if removed:
            self.purge_status.setText(tr("settings.daemon_purge_ok"))
        else:
            # soit rien à supprimer, soit exe locké : diagnostic simple
            target = default_config_dir() / "bin" / "elementum.exe"
            self.purge_status.setText(
                tr("settings.daemon_purge_locked") if target.exists() else tr("settings.daemon_purge_none")
            )

    def _on_clear_cache(self) -> None:
        """Vide les caches régénérables de l'app (vignettes, pochettes, sous-titres),
        après confirmation avec la taille concernée. daemon/ et bin/ sont conservés."""
        from ..media import format_size

        size = app_cache_size(default_config_dir())
        if size <= 0:
            self.cache_status.setText(tr("settings.cache_clear_none"))
            return
        if (
            QMessageBox.question(
                self,
                tr("sidebar.settings"),
                tr("settings.cache_clear_confirm").format(size=format_size(size)),
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            )
            != QMessageBox.StandardButton.Yes
        ):
            return
        freed = clear_app_cache(default_config_dir())
        self.cache_status.setText(tr("settings.cache_clear_ok").format(size=format_size(freed)))

    def _on_apply(self) -> None:
        self.settings.daemon_port = self.port.value()
        self.settings.daemon_path = self.daemon_path.text().strip() or "elementum"
        self.settings.autostart_daemon = self.autostart.isChecked()
        self.settings.auto_next_episode = self.auto_next_ep.isChecked()
        self.settings.ask_subtitle_language = self.ask_subtitles.isChecked()
        self.settings.daemon_install_dir = self.install_dir.text().strip()
        self.settings.torrent_cache_path = self.cache_path.text().strip()
        self.settings.player_path = self.player_path.text().strip() or "mpv"
        self.settings.player_choice = ["auto", "mpv", "vlc"][self.player_choice.currentIndex()]
        self.settings.subtitle_language = self.sub_lang.text().strip() or "fr"
        self.settings.subtitle_fallback_language = self.sub_fallback.text().strip() or "en"
        self.settings.opensubtitles_username = self.os_user.text().strip()
        self.settings.theme = "dark"  # thème clair supprimé : dark seul (config normalise aussi au load)
        self.settings.accent_color = self.accent.text().strip() or "#4F46E5"
        self.settings.density = self.density.currentData() or "comfortable"
        self.settings.text_scale = self.text_scale.value()
        self.settings.tv_mode = self.tv_mode.isChecked()
        self.settings.reduce_motion = self.reduce_motion.isChecked()
        self.settings.win11_frameless = self.win11_frameless.isChecked()
        self.settings.win11_mica = self.win11_mica.isChecked()
        self.settings.language = self.language.currentData() or "fr"
        self.settings.anime_tmdb_origins = [c for c, cb in self.origin_boxes.items() if cb.isChecked()]
        save_settings(self.settings, default_config_dir() / "settings.json")
        self.settings_applied.emit()
