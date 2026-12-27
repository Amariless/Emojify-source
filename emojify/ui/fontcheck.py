"""Detects which emojis the emoji font can draw as a single glyph (result cached on disk)."""

from __future__ import annotations

import hashlib
from functools import lru_cache
import json
import os
from pathlib import Path

from PySide6.QtCore import QLocale, QStandardPaths, qVersion
from PySide6.QtGui import QFont, QFontDatabase, QRawFont, QTextLayout

from .. import paths
from ..emojidata import EmojiDB

EMOJI_FAMILY = "Noto Color Emoji"


def _bundled_family() -> str | None:
    # Windows: inside the app. Linux: install.sh copies it next to the data, for both builds.
    dirs = (Path(__file__).parent.parent / "resources" / "fonts", paths.DATA_DIR / "fonts")
    for font in sorted(f for d in dirs for f in d.glob("*.ttf")):
        loaded = QFontDatabase.applicationFontFamilies(QFontDatabase.addApplicationFont(str(font)))
        if loaded:
            return loaded[0]
    return None


@lru_cache(maxsize=1)
def emoji_family() -> str:
    # Releases ship a font: Twemoji on Windows (Segoe UI Emoji has no flags and lags behind Unicode),
    # Noto Color Emoji on Linux under its own family name ("Emojify Color Emoji", tools/rename_font.py).
    # The shipped font always wins: the system's copy may be a format the bundled Qt can't draw (Fedora's
    # Noto Color Emoji is COLRv1, and every emoji came out blank). Without one, the system's emoji font.
    bundled = _bundled_family()
    if bundled:
        return bundled
    families = QFontDatabase.families()
    if EMOJI_FAMILY in families:
        return EMOJI_FAMILY
    for fam in families:
        if "emoji" in fam.lower():
            return fam
    return EMOJI_FAMILY


def use_for_all_text(family: str) -> bool:
    """Make `family` the font for emojis in every widget's text, not only the grid: combo boxes, labels,
    buttons, notices. Otherwise Qt asks the system for its emoji font, the blank COLRv1 one on Fedora.
    Text symbols (♥, ☆, → without the emoji selector) keep coming from text fonts. Qt 6.9 and newer."""
    if not hasattr(QFontDatabase, "addApplicationEmojiFontFamily"):
        return False
    if family not in QFontDatabase.applicationEmojiFontFamilies():
        QFontDatabase.addApplicationEmojiFontFamily(family)
    return True


def _font_files(raw: QRawFont) -> str:
    # Identify the font by family, style and glyph count; changes when the font is updated.
    return f"{raw.familyName()}|{raw.styleName()}|{raw.unitsPerEm()}|{raw.glyphIndexesForString('😀🫩')}"


def _single_glyph(text: str, font: QFont, raw: QRawFont) -> bool:
    layout = QTextLayout(text, font)
    layout.beginLayout()
    layout.createLine()
    layout.endLayout()
    glyphs = []
    for run in layout.glyphRuns():
        if run.rawFont().familyName() != raw.familyName():
            return False  # fell back to another font
        glyphs.extend(g for g in run.glyphIndexes() if g)
    return len(glyphs) == 1


def supported(db: EmojiDB) -> set[str]:
    """Set of emoji strings (bases and tone variants) that render as one color glyph."""
    font = QFont(emoji_family())
    font.setPixelSize(32)
    raw = QRawFont.fromFont(font)
    key = hashlib.sha1(
        f"{_font_files(raw)}|{db.sources}|{len(db.emojis)}|{db.path}".encode()
    ).hexdigest()[:16]
    cache = paths.CACHE_DIR / f"supported-{key}.json"
    try:
        return set(json.loads(cache.read_text(encoding="utf-8")))
    except (OSError, ValueError):
        pass

    ok: set[str] = set()
    for e in db.emojis:
        for text in (e.char, *e.tones.values()):
            if _single_glyph(text, font, raw):
                ok.add(text)
    _write_cache(cache, "supported-*.json", sorted(ok))
    return ok


def _write_cache(cache: Path, older: str, data: object) -> None:
    try:
        cache.parent.mkdir(parents=True, exist_ok=True)
        for old in cache.parent.glob(older):
            old.unlink(missing_ok=True)
        cache.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    except OSError:
        pass


MISSING, COLOR = "missing", "color"


def _font_stamp() -> str:
    """Changes when fonts are installed, removed or updated, or the rules to choose them change."""
    out = []
    where = QStandardPaths.StandardLocation
    for top in (*QStandardPaths.standardLocations(where.FontsLocation), str(paths.DATA_DIR / "fonts"),
                *(f"{d}/fontconfig" for d in QStandardPaths.standardLocations(where.GenericConfigLocation)),
                "/etc/fonts", "/var/cache/fontconfig"):
        for folder, _subs, files in os.walk(top):
            try:
                out.append(f"{folder}:{os.stat(folder).st_mtime_ns}")
                for f in files:
                    if f.endswith(".conf"):  # with its real path: on NixOS every date is the same
                        real = os.path.realpath(os.path.join(folder, f))
                        out.append(f"{real}:{os.stat(real).st_mtime_ns}")
            except OSError:
                pass
    return "|".join(sorted(out))


def cached_text_problems(texts: list[str], family: str) -> dict[str, str]:
    """text_problems(), from disk while the fonts are the same: drawing every kaomoji and symbol to find out
    takes a third of the start and loads a dozen fallback fonts that then stay in memory."""
    key = hashlib.sha1("\0".join((qVersion(), QLocale().name(), family, emoji_family(), _font_stamp(), *texts))
                       .encode()).hexdigest()[:16]
    cache = paths.CACHE_DIR / f"texts-{key}.json"
    try:
        found = json.loads(cache.read_text(encoding="utf-8"))
        if isinstance(found, dict):
            return found
    except (OSError, ValueError):
        pass
    found = text_problems(texts, family)
    _write_cache(cache, "texts-*.json", found)
    return found


def text_problems(texts: list[str], family: str, px: int = 24) -> dict[str, str]:
    """Kaomoji / symbols the text font can't show properly: MISSING when some character has no
    glyph in any installed font (it would be an empty box), COLOR when a character falls back to a
    color emoji font. Texts drawn fine are left out."""
    font = QFont(family)
    font.setPixelSize(px)
    out: dict[str, str] = {}
    for text in texts:
        layout = QTextLayout(text, font)
        layout.beginLayout()
        layout.createLine()
        layout.endLayout()
        for run in layout.glyphRuns():
            raw = run.rawFont()
            # No font has these characters: Qt draws boxes with a font-less engine, whose familyName()
            # crashes some distro builds of Qt (Debian/Ubuntu 6.8 with no Kannada font: ಠ_ಠ).
            if any(g == 0 for g in run.glyphIndexes()) or not raw.fontTable("cmap"):
                out[text] = MISSING
                break
            if "emoji" in raw.familyName().lower():
                out[text] = COLOR
        # (MISSING wins over COLOR: the loop stops at the first missing glyph)
    return out
