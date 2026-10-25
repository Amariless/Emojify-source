"""Writes the app icon into a hicolor icon theme in the usual sizes: make_icons.py <png> <hicolor dir>."""

import sys
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QGuiApplication, QImage

SIZES = (16, 22, 24, 32, 48, 64, 128, 256, 512)

app = QGuiApplication(sys.argv[:1])
src = QImage(sys.argv[1])
root = Path(sys.argv[2])
for size in SIZES:
    out = root / f"{size}x{size}" / "apps" / f"{sys.argv[3] if len(sys.argv) > 3 else 'emojify-app'}.png"
    out.parent.mkdir(parents=True, exist_ok=True)
    img = src if src.width() == size else src.scaled(size, size, Qt.AspectRatioMode.KeepAspectRatio,
                                                     Qt.TransformationMode.SmoothTransformation)
    img.save(str(out))
