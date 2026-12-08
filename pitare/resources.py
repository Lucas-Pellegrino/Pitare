"""Resolution des ressources embarquees dans un binaire PyInstaller (onefile)."""

from __future__ import annotations

import sys
from pathlib import Path


def bundled_resource(name: str) -> str | None:
    """Chemin d'une ressource embarquee (binaire, data) ou None si absent.

    En mode gele (PyInstaller onefile), les --add-binary/--add-data sont
    extraits dans sys._MEIPASS ; en mode source, on reste dans le paquet.
    """
    if not getattr(sys, "frozen", False):
        return None
    base = Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent))
    candidate = base / name
    return str(candidate) if candidate.exists() else None
