"""Utilitaires media purs (sans Qt) : filtrage des fichiers video d'un torrent."""

VIDEO_EXT = (".mkv", ".mp4", ".avi", ".m4v", ".ts", ".wmv", ".flv", ".webm",
             ".mpg", ".mpeg", ".mov", ".ogm", ".m2ts")  # aligné sur le patch daemon 0010


def video_files(files: list[dict]) -> list[dict]:
    return [f for f in files if str(f.get("name", "")).lower().endswith(VIDEO_EXT)]


def format_size(size_bytes: int) -> str:
    if not size_bytes:
        return ""
    if size_bytes >= 1024 ** 3:
        return f"{size_bytes / 1024 ** 3:.1f} Go"
    return f"{size_bytes / 1024 ** 2:.0f} Mo"


def format_duration(seconds: float) -> str:
    """Duree lisible : MM:SS, ou H:MM:SS au-dela d'une heure."""
    s = int(seconds or 0)
    h, rem = divmod(s, 3600)
    m, sec = divmod(rem, 60)
    return f"{h}:{m:02d}:{sec:02d}" if h else f"{m:02d}:{sec:02d}"
