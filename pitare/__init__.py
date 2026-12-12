"""Pitare - client desktop natif de recherche et lecture de torrents (daemon Elementum)."""

try:
    from importlib.metadata import version as _v

    __version__ = _v("pitare")
except Exception:
    __version__ = "0.4.1"  # fallback hors paquet installé
