"""Genere les assets raster du logo Pitare a partir des SVG d'assets/logo/.

Lancer depuis n'importe ou : py -3.12 scripts/export_logo_assets.py
- PNG transparents @1x/@2x (16..256 px) dans assets/logo/png/
- pitare.ico multi-resolutions (16..256, PNG embarques, ecrit a la main)
PySide6 seul, aucune autre dependance (Pillow non requis).
"""
from __future__ import annotations

import os
import struct
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QBuffer, QIODevice, QRectF, QSize, Qt
from PySide6.QtGui import QImage, QPainter
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import QApplication

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LOGO_DIR = os.path.join(ROOT, "assets", "logo")
SIZES = [16, 20, 24, 32, 48, 64, 96, 128, 256]


def render_png(svg_path: str, px: int) -> bytes:
    """Rend le SVG dans un carre px x px (targetRect explicite : le mark remplit
    tout le carre, meme si le rendu par defaut preservait le ratio du viewBox)."""
    renderer = QSvgRenderer(svg_path)
    img = QImage(QSize(px, px), QImage.Format.Format_ARGB32_Premultiplied)
    img.fill(Qt.GlobalColor.transparent)
    p = QPainter(img)
    renderer.render(p, QRectF(0, 0, px, px))
    p.end()
    buf = QBuffer()
    buf.open(QIODevice.OpenModeFlag.ReadWrite)
    img.save(buf, "PNG")
    return bytes(buf.data())


def write_ico(ico_path: str, pngs: dict[int, bytes]) -> None:
    """ICO avec PNG embarques (Qt6 et Windows 11 les lisent, notamment le 256 px)."""
    sizes = sorted(pngs)
    header = struct.pack("<HHH", 0, 1, len(sizes))
    offset = 6 + 16 * len(sizes)
    entries = b""
    data = b""
    for size in sizes:
        png = pngs[size]
        w = 0 if size >= 256 else size  # 0 signifie 256 dans une ICONDIRENTRY
        entries += struct.pack("<BBBBHHII", w, w, 0, 0, 1, 32, len(png), offset)
        data += png
        offset += len(png)
    with open(ico_path, "wb") as f:
        f.write(header + entries + data)


def main() -> int:
    QApplication.instance() or QApplication([])
    png_dir = os.path.join(LOGO_DIR, "png")
    os.makedirs(png_dir, exist_ok=True)
    mark = os.path.join(LOGO_DIR, "pitare-mark.svg")
    pngs: dict[int, bytes] = {}
    for size in SIZES:
        for scale in (1, 2):
            px = size * scale
            png = render_png(mark, px)
            suffix = "" if scale == 1 else "@2x"
            rel = os.path.join("assets", "logo", "png", f"pitare-mark_{size}px{suffix}.png")
            with open(os.path.join(ROOT, rel), "wb") as f:
                f.write(png)
            if scale == 1:
                pngs[size] = png
            print("ecrit", rel)
    write_ico(os.path.join(LOGO_DIR, "pitare.ico"), pngs)
    print("ecrit", os.path.join("assets", "logo", "pitare.ico"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
