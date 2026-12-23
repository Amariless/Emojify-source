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


def test_gtk_css_colors(tmp_path):
    from emojify import syscolors

    gtk4 = tmp_path / "gtk4.css"
    gtk4.write_text("/* @define-color window_bg_color #000000; */\n"
                    "@define-color window_bg_color #242424;\n@define-color accent_bg_color @blue_3;\n"
                    "@define-color blue_3 rgb(53, 132, 228);\n@define-color view_bg_color mix(#000, #fff, 0.5);\n")
    gtk3 = tmp_path / "gtk3.css"
    gtk3.write_text("@define-color theme_fg_color #eeeeec;\n@define-color theme_bg_color #ffffff;\n")
    found = syscolors.gtk_css_colors([gtk4, tmp_path / "missing.css", gtk3])
    assert found["window"].name() == "#242424"  # GTK 4 wins, comments ignored
    assert found["accent"].name() == "#3584e4"  # through a reference to rgb()
    assert found["text"].name() == "#eeeeec"  # filled from GTK 3
    assert "base" not in found  # mix() is not evaluated


def test_portal_accent():
    from emojify import syscolors

    assert syscolors.accent_from_portal((0.2, 0.5, 1.0)).name() == "#3380ff"
    assert syscolors.accent_from_portal((2.0, -1.0, 0.0)) is None  # out of range: no accent set
    assert syscolors.accent_from_portal(None) is None


def _system(monkeypatch, **found):
    from emojify import syscolors

    monkeypatch.setattr(syscolors, "_cache", syscolors.Desktop(**found))
    return theme.colors("system")


def test_system_colors_fill_gaps_and_stay_readable(monkeypatch):
    # Only an accent and dark from the portal: the app's dark palette around the desktop accent.
    c = _system(monkeypatch, dark=True, accent=QColor("#e01b24"))
    assert c.dark and c.window.name() == theme.APP_DARK.window.name() and c.accent.name() == "#e01b24"
    assert theme.contrast(c.accent_text, c.accent) >= 4.5
    # A gtk.css with unreadable text: the text is replaced, the window kept.
    c = _system(monkeypatch, window=QColor("#f0f0f0"), text=QColor("#d0d0d0"))
    assert not c.dark and c.window.name() == "#f0f0f0" and theme.contrast(c.text, c.window) >= 4.5
    # Nothing from the desktop: the app palette.
    c = _system(monkeypatch, dark=False)
    assert c.window.name() == theme.APP_LIGHT.window.name()


def test_app_palettes_are_readable():
    for mode in ("light", "dark"):
        c = theme.colors(mode)
        assert theme.contrast(c.text, c.window) >= 4.5
        assert theme.contrast(c.accent_text, c.accent) >= 4.5
        assert c.dark == (mode == "dark")


def test_portal_appearance_and_live_change():
    import os
    import threading

    import pytest

    from emojify import dbusmini, syscolors

    if not os.environ.get("DBUS_SESSION_BUS_ADDRESS"):
        pytest.skip("no session bus")
    values = {"color-scheme": dbusmini.Variant("u", 1), "accent-color": dbusmini.Variant("(ddd)", (0.0, 0.5, 0.0))}
    fake = dbusmini.Bus()
    fake.request_name(syscolors.PORTAL)
    fake.export(syscolors.SETTINGS, "ReadOne", lambda m: ("v", [values[m.body[1]]]))
    try:
        assert syscolors.portal_appearance()[0] is True
        assert syscolors.portal_appearance()[1].name() == "#008000"
        changed = threading.Event()
        assert syscolors.watch_portal(changed.set)
        fake.emit(syscolors.OBJ, syscolors.SETTINGS, "SettingChanged", "ssv", syscolors.APPEARANCE, "color-scheme",
                  dbusmini.Variant("u", 2))
        assert changed.wait(3)
    finally:
        fake.close()
