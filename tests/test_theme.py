from PySide6.QtGui import QColor

from emojify.ui import theme

# window, text, accent: Breeze dark/light, a low-contrast scheme (Everforest-like) and a pale accent on light
PALETTES = [
    ("#202326", "#fcfcfc", "#3daee9", True),
    ("#eff0f1", "#232629", "#3daee9", False),
    ("#3d484d", "#d3c6aa", "#7fbbb3", True),
    ("#f7f7f8", "#232629", "#7fbbb3", False),
]


def test_muted_text_stays_readable():
    for window, text, _accent, _dark in PALETTES:
        w, t = QColor(window), QColor(text)
        muted = theme._muted(t, w)
        # readable when the scheme allows it, and never brighter than the text itself
        assert theme.contrast(muted, w) >= min(4.5, theme.contrast(t, w) - 0.6)
        assert theme.contrast(muted, w) <= theme.contrast(t, w)


def test_focus_ring_stands_out():
    for window, _text, accent, dark in PALETTES:
        assert theme.contrast(theme._focus(QColor(accent), QColor(window), dark), QColor(window)) >= 3


def test_selection_keeps_text_readable():
    for window, text, accent, dark in PALETTES:
        w, t = QColor(window), QColor(text)
        sel = theme._selected(QColor(accent), t, w, dark)
        behind = theme.mix(w, sel, sel.alphaF())
        assert theme.contrast(t, behind) >= min(4.2, theme.contrast(t, w) - 1.5)
