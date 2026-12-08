"""Point d'entree : execute l'app et journalise tout crash dans un fichier log."""

from __future__ import annotations

import sys
import traceback


def _write_crash_log() -> str:
    from .config import default_config_dir

    log_path = default_config_dir() / "pitare-crash.log"
    log_path.parent.mkdir(parents=True, exist_ok=True)
    with log_path.open("a", encoding="utf-8") as fh:
        fh.write(traceback.format_exc())
        fh.write("\n")
    return str(log_path)


def main() -> int:
    try:
        from .app import main as app_main

        return app_main()
    except SystemExit:
        raise
    except BaseException:
        try:
            log_path = _write_crash_log()
        except Exception:
            log_path = "?"
        try:
            from PySide6.QtWidgets import QApplication, QMessageBox

            app = QApplication.instance() or QApplication(sys.argv)
            QMessageBox.critical(
                None,
                "Pitare - erreur au lancement",
                "Pitare a rencontre une erreur et va se fermer.\n"
                f"Le detail est journalise dans :\n{log_path}",
            )
        except Exception:
            pass
        return 1


if __name__ == "__main__":
    sys.exit(main())
