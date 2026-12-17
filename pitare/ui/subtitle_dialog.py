"""Picker de sous-titres : au lancement d'un stream, propose tous les sous-titres
trouvés (triés par pertinence) et laisse l'utilisateur choisir — plus de
sélection automatique."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QDialogButtonBox,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QVBoxLayout,
)

from ..i18n import tr


def candidate_label(sub) -> str:
    """Ligne lisible d'un candidat : 'FR · opensubtitles · score 88 · Dune.2021.1080p.WEB-DL · HI'."""
    lang = getattr(getattr(sub, "language", None), "alpha2", "?").upper()
    provider = getattr(sub, "provider_name", "") or "?"
    score = getattr(sub, "score", 0) or 0
    # subliminal 2.8 : plus de release_info ; sub.info = movie_release_name ou filename
    release = str(getattr(sub, "info", "") or "")
    hi = " · HI" if getattr(sub, "hearing_impaired", False) else ""
    return f"{lang} · {provider} · {tr('subtitle.pick.score')}{score}" + (f" · {release}" if release else "") + hi


class SubtitlePickerDialog(QDialog):
    """Liste les candidats trouvés, triés par score décroissant, meilleur
    pré-sélectionné ; « Aucun sous-titre » en dernier ; case « ne plus proposer »."""

    def __init__(self, candidates: list, parent=None) -> None:
        super().__init__(parent)
        from .theme import apply_dialog_shadow

        apply_dialog_shadow(self)
        self.setWindowTitle(tr("subtitle.pick.title"))
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 24, 24, 24)
        layout.setSpacing(12)
        title = QLabel(tr("subtitle.pick.title"))
        title.setObjectName("title")
        layout.addWidget(title)

        self.list = QListWidget()
        for sub in sorted(candidates, key=lambda s: getattr(s, "score", 0) or 0, reverse=True):
            item = QListWidgetItem(candidate_label(sub))
            item.setData(Qt.ItemDataRole.UserRole, sub)
            self.list.addItem(item)
        none_item = QListWidgetItem(tr("subtitle.pick.none"))
        none_item.setData(Qt.ItemDataRole.UserRole, None)
        self.list.addItem(none_item)
        if self.list.count() > 1:
            self.list.setCurrentRow(0)  # meilleur score pré-sélectionné
        else:
            self.list.setCurrentRow(self.list.count() - 1)  # que « Aucun » -> pré-sélectionné
        self.list.setMinimumWidth(420)
        layout.addWidget(self.list)

        self.remember = QCheckBox(tr("subtitle.pick.remember"))
        layout.addWidget(self.remember)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def selected(self) -> tuple[object | None, bool]:
        """(candidat choisi, None = « Aucun sous-titre » ; ne-plus-proposer)."""
        item = self.list.currentItem()
        cand = item.data(Qt.ItemDataRole.UserRole) if item is not None else None
        return cand, self.remember.isChecked()
