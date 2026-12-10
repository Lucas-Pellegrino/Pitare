"""Point d'entree : execute l'app et journalise tout crash dans un fichier log."""

from __future__ import annotations

import os
import sys
import tempfile
import traceback
from pathlib import Path


def _write_crash_log(text: str) -> str:
    """Ecrit la traceback dans le premier emplacement accessible, retourne son chemin."""
    candidates: list[Path] = []
    try:
        from pitare.config import default_config_dir

        candidates.append(default_config_dir() / "pitare-crash.log")
    except Exception:
        pass
    try:
        candidates.append(Path(sys.executable).parent / "pitare-crash.log")
    except Exception:
        pass
    candidates.append(Path(tempfile.gettempdir()) / "pitare-crash.log")
    for log_path in candidates:
        try:
            log_path.parent.mkdir(parents=True, exist_ok=True)
            with log_path.open("a", encoding="utf-8") as fh:
                fh.write(text)
                fh.write("\n")
            return str(log_path)
        except Exception:
            continue
    return "?"


def main() -> int:
    if os.environ.get("PITARE_DEBUG_THREADS"):
        # Diagnostic : logue la création/destruction de chaque QThread
        import itertools
        import traceback as _tb

        from PySide6.QtCore import QThread

        _orig_init = QThread.__init__
        _counter = itertools.count()

        def _logged_init(self, *a, **k):
            _orig_init(self, *a, **k)
            self._dbg_id = next(_counter)
            if os.environ.get("PITARE_DEBUG_THREADS") == "2":
                print(f"[QThread #{self._dbg_id}] CREE\n" + "".join(_tb.format_stack(limit=8)[:-1]), flush=True)
            self.destroyed.connect(lambda s=self: print(f"[QThread #{s._dbg_id}] DESTROYED running={s.isRunning()}", flush=True))

        QThread.__init__ = _logged_init
    try:
        from pitare.app import main as app_main

        return app_main()
    except SystemExit:
        raise
    except BaseException:
        text = traceback.format_exc()
        log_path = _write_crash_log(text)
        if os.environ.get("QT_QPA_PLATFORM") == "offscreen":
            return 1  # jamais de QMessageBox modale en test offscreen (bloque la suite)
        try:
            from PySide6.QtWidgets import QApplication, QMessageBox

            app = QApplication.instance() or QApplication(sys.argv)
            QMessageBox.critical(
                None,
                "Pitare - erreur au lancement",
                "Pitare a rencontre une erreur et va se fermer.\n\n"
                f"{text}\nJournal : {log_path}",
            )
        except Exception:
            pass
        return 1


if __name__ == "__main__":
    sys.exit(main())
