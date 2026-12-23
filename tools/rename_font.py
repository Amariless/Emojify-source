"""Gives the bundled emoji font a family name of its own: rename_font.py <in.ttf> <out.ttf>

The packages ship Noto Color Emoji (CBDT bitmaps, which every Qt draws). Under its own name it clashes with
the system's copy: Fedora installs a COLRv1 "Noto Color Emoji" that the bundled Qt 6.9 can't draw, and as
the system font it won the family lookup, so every emoji came out blank. The SIL Open Font License lets a
modified copy be shipped under another name, which is what it asks for.
"""

import sys

from fontTools.ttLib import TTFont

FAMILY = "Emojify Color Emoji"
POSTSCRIPT = "EmojifyColorEmoji"


def rename(src: str, dst: str) -> None:
    font = TTFont(src)
    names = font["name"]
    for rec in names.names:
        if rec.nameID in (1, 4, 16, 18, 21):  # family, full name, typographic family, compatible, WWS family
            rec.string = FAMILY
        elif rec.nameID == 3:  # unique ID
            rec.string = f"{POSTSCRIPT};{rec.toUnicode()}"
        elif rec.nameID == 6:  # PostScript name
            rec.string = POSTSCRIPT
    font.save(dst)


if __name__ == "__main__":
    rename(sys.argv[1], sys.argv[2])
