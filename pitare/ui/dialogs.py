"""Boîtes de dialogue modales.

En QT_QPA_PLATFORM=offscreen (tests, captures), AUCUNE modale n'est exécutée :
exec() d'un dialogue modal fait abort le process Qt offscreen (crash CI
`Fatal Python error: Aborted` / 0xc0000374, y compris via un signal de worker
tardif qui déclenche un avertissement après le teardown d'une vue).
warn() logue à la place. À n'utiliser que pour les avertissements pouvant
partir d'un signal/worker (pas les confirmations de clic utilisateur, gérées
par ailleurs).
"""

from __future__ import annotations

import logging

from PySide6.QtWidgets import QApplication, QMessageBox

log = logging.getLogger("pitare.ui.dialogs")


def _offscreen() -> bool:
    # PAS via os.environ : les fixtures de test poppent QT_QPA_PLATFORM après
    # avoir créé la QApplication. La plateforme réelle est fiable dans tous les cas.
    app = QApplication.instance()
    return app is not None and app.platformName() == "offscreen"


def warn(parent, title: str, text: str) -> None:
    """QMessageBox.warning, tracé dans pitare.log, sans jamais bloquer/avorter en offscreen."""
    if _offscreen():
        log.warning("dialogue non affiche (offscreen): %s: %s", title, text)
        return
    log.warning("dialogue affiche: %s: %s", title, text)
    QMessageBox.warning(parent, title, text)
