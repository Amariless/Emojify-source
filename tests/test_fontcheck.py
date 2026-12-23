"""The bundled emoji font: its own family name, chosen over the system's, and drawn in color."""

import importlib.util
import sys
from pathlib import Path

import pytest
from PySide6.QtGui import QColor, QFont, QFontDatabase, QImage, QPainter
from PySide6.QtWidgets import QApplication

from emojify.ui import fontcheck

NOTO = next((p for p in (Path("/usr/share/fonts/noto/NotoColorEmoji.ttf"),
                         Path("/usr/share/fonts/truetype/noto/NotoColorEmoji.ttf"),
                         Path("/usr/share/fonts/google-noto-emoji/NotoColorEmoji.ttf")) if p.exists()), None)
needs_font = pytest.mark.skipif(NOTO is None or importlib.util.find_spec("fontTools") is None,
                                reason="needs the CBDT Noto Color Emoji and fontTools")


def _app():
    # QApplication, not QGuiApplication: it is shared with the tests that open widgets
    return QApplication.instance() or QApplication([])


def colored_pixels(family: str, text: str = "😀") -> int:
    img = QImage(96, 96, QImage.Format.Format_ARGB32)
    img.fill(0)
    font = QFont(family)
    font.setPixelSize(64)
    p = QPainter(img)
    p.setFont(font)
    p.drawText(img.rect(), 0x84, text)  # centered
    p.end()
    count = 0
    for y in range(0, 96, 2):
        for x in range(0, 96, 2):
            c = QColor.fromRgba(img.pixel(x, y))
            if c.alpha() > 200 and c.hslSaturation() > 100:
                count += 1
    return count


@needs_font
def test_renamed_font_has_its_own_family_and_draws_in_color(tmp_path):
    _app()
    sys.path.insert(0, str(Path(__file__).parent.parent / "tools"))
    import rename_font

    out = tmp_path / "EmojifyColorEmoji.ttf"
    rename_font.rename(str(NOTO), str(out))
    families = QFontDatabase.applicationFontFamilies(QFontDatabase.addApplicationFont(str(out)))
    assert families == ["Emojify Color Emoji"]
    assert colored_pixels("Emojify Color Emoji") > 200  # a yellow face, not a blank or a mono glyph


def test_the_bundled_font_wins_over_the_systems(monkeypatch):
    _app()
    monkeypatch.setattr(fontcheck, "_bundled_family", lambda: "Emojify Color Emoji")
    fontcheck.emoji_family.cache_clear()
    try:
        assert fontcheck.emoji_family() == "Emojify Color Emoji"
    finally:
        fontcheck.emoji_family.cache_clear()


def _families_drawing(text: str, font: QFont) -> set[str]:
    from PySide6.QtGui import QTextLayout

    layout = QTextLayout(text, font)
    layout.beginLayout()
    layout.createLine()
    layout.endLayout()
    return {run.rawFont().familyName() for run in layout.glyphRuns()}


@needs_font
def test_text_outside_the_grid_draws_emojis_with_the_bundled_font(tmp_path):
    """Settings' skin tone combo ("✋  No tone") uses the UI font. Its emoji must come from the bundled
    font, not from the system's emoji font (blank COLRv1 on Fedora 45), while text symbols stay text."""
    _app()
    sys.path.insert(0, str(Path(__file__).parent.parent / "tools"))
    import rename_font

    out = tmp_path / "EmojifyColorEmoji.ttf"
    rename_font.rename(str(NOTO), str(out))
    QFontDatabase.addApplicationFont(str(out))
    if not fontcheck.use_for_all_text("Emojify Color Emoji"):
        pytest.skip("Qt older than 6.9")
    try:
        ui = QApplication.font()
        assert "Emojify Color Emoji" in _families_drawing("✋🏽  Medium", ui)
        assert "Emojify Color Emoji" not in _families_drawing("Medium", ui)
    finally:
        QFontDatabase.removeApplicationEmojiFontFamily("Emojify Color Emoji")
