"""Windows CI: does the emoji font paint in color? Renders a few emojis per Qt font engine.

    python tools/win_fontprobe.py OUT_DIR

Writes OUT_DIR/<engine>.png and prints, per font, how many colored pixels came out.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

PROBE = r'''
import sys
from pathlib import Path
from PySide6.QtCore import Qt, QRect
from PySide6.QtGui import QColor, QFont, QFontDatabase, QImage, QPainter, QRawFont
from PySide6.QtWidgets import QApplication

app = QApplication([])
sys.path.insert(0, ".")
from emojify.ui.fontcheck import emoji_family

text = "\U0001F525\U0001F600\U0001F1E8\U0001F1F4❤️"
fams = [emoji_family(), "Segoe UI Emoji"]
img = QImage(560, 70 * len(fams), QImage.Format.Format_ARGB32)
img.fill(QColor("white"))
p = QPainter(img)
for i, fam in enumerate(fams):
    f = QFont(fam)
    f.setPixelSize(44)
    p.setFont(f)
    p.setPen(QColor("black"))
    p.drawText(QRect(0, 70 * i, 560, 70), Qt.AlignmentFlag.AlignCenter, text)
p.end()
img.save(sys.argv[1])
for i, fam in enumerate(fams):
    color = dark = 0
    for y in range(70 * i, 70 * i + 70, 2):
        for x in range(0, 560, 2):
            c = img.pixelColor(x, y)
            if c.saturation() > 60 and c.value() > 40:
                color += 1
            elif c.value() < 128:
                dark += 1
    raw = QRawFont.fromFont(QFont(fam))
    print(f"  {fam!r}: color={color} dark={dark} raw={raw.familyName()!r} tables={[t for t in (b'COLR', b'CPAL', b'SVG ', b'CBDT', b'sbix') if raw.fontTable(t.decode())]}")
'''


def main() -> int:
    out = Path(sys.argv[1]).resolve()
    out.mkdir(parents=True, exist_ok=True)
    import PySide6

    print("PySide6", PySide6.__version__)
    for engine in ("default", "directwrite", "gdi", "freetype"):
        env = dict(os.environ)
        env.pop("QT_QPA_PLATFORM", None)
        if engine != "default":
            env["QT_QPA_PLATFORM"] = f"windows:fontengine={engine}"
        print(engine)
        r = subprocess.run([sys.executable, "-c", PROBE, str(out / f"{engine}.png")], env=env,
                           capture_output=True, text=True, encoding="utf-8", errors="replace")
        print(r.stdout.rstrip() or "  (no output)")
        if r.returncode:
            print("  failed:", r.stderr[-800:])
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="backslashreplace")
    sys.exit(main())
