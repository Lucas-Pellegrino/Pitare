"""Chargement asynchrone des vignettes (posters) avec cache disque et placeholder."""

from __future__ import annotations

import hashlib
from pathlib import Path

import requests
from PySide6.QtCore import QObject, QRunnable, QSize, Qt, QThreadPool, Signal
from PySide6.QtGui import QColor, QFont, QLinearGradient, QPainter, QPixmap

CARD_SIZE = QSize(260, 146)


def placeholder_pixmap(title: str, size: QSize = CARD_SIZE) -> QPixmap:
    digest = hashlib.sha256(title.encode("utf-8")).digest()
    c1 = QColor(digest[0], digest[1], digest[2])
    c2 = QColor(digest[3], digest[4], digest[5])
    pix = QPixmap(size)
    pix.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pix)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    gradient = QLinearGradient(0, 0, size.width(), size.height())
    gradient.setColorAt(0.0, c1)
    gradient.setColorAt(1.0, c2)
    painter.fillRect(pix.rect(), gradient)
    initials = "".join(w[0] for w in title.split()[:2]).upper() or "?"
    font = QFont("DejaVu Sans", 28, QFont.Weight.Bold)
    painter.setFont(font)
    painter.setPen(QColor(255, 255, 255, 220))
    painter.drawText(pix.rect(), Qt.AlignmentFlag.AlignCenter, initials)
    painter.end()
    return pix


class _FetchSignals(QObject):
    done = Signal(str, object)


class _FetchTask(QRunnable):
    def __init__(self, key, url, cache_path, signals):
        super().__init__()
        self.key = key
        self.url = url
        self.cache_path = cache_path
        self.signals = signals

    def run(self) -> None:
        try:
            resp = requests.get(self.url, timeout=15)
            if resp.status_code == 200 and resp.content:
                self.cache_path.write_bytes(resp.content)
                pix = QPixmap()
                pix.loadFromData(resp.content)
                if not pix.isNull():
                    self.signals.done.emit(self.key, pix.scaled(CARD_SIZE, Qt.AspectRatioMode.KeepAspectRatioByExpanding, Qt.TransformationMode.SmoothTransformation))
                    return
        except Exception:
            pass
        self.signals.done.emit(self.key, None)


class ThumbnailLoader(QObject):
    loaded = Signal(str, object)

    def __init__(self, cache_dir: Path) -> None:
        super().__init__()
        self.cache_dir = cache_dir
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self._pending: set[str] = set()
        self._signals = _FetchSignals()
        self._signals.done.connect(self._on_done)
        self._pool = QThreadPool.globalInstance()

    def _on_done(self, key: str, pix) -> None:
        self._pending.discard(key)
        self.loaded.emit(key, pix)

    def request(self, key: str, url: str | None, title: str) -> None:
        if key in self._pending:
            return
        cache_file = self.cache_dir / f"{hashlib.sha256(key.encode()).hexdigest()[:16]}.img"
        if cache_file.exists():
            pix = QPixmap(str(cache_file))
            if not pix.isNull():
                self.loaded.emit(key, pix.scaled(CARD_SIZE, Qt.AspectRatioMode.KeepAspectRatioByExpanding, Qt.TransformationMode.SmoothTransformation))
                return
        if not url:
            self.loaded.emit(key, placeholder_pixmap(title))
            return
        self._pending.add(key)
        self._pool.start(_FetchTask(key, url, cache_file, self._signals))
