import sys

import pytest

from emojify import appupdate


def test_is_newer():
    assert appupdate.is_newer("1.0.1", "1.0.0")
    assert appupdate.is_newer("v1.1", "1.0.9")
    assert not appupdate.is_newer("1.0.0", "1.0.0")
    assert not appupdate.is_newer("0.3.0", "1.0.0")


@pytest.mark.skipif(sys.platform == "win32", reason="Wayland only")
def test_wayland_string_roundtrip():
    from emojify import wlclip

    for text in ("", "text/plain;charset=utf-8", "ñ🇨🇴"):
        raw = wlclip._string(text)
        assert len(raw) % 4 == 0
        assert wlclip._read_string(raw + b"tail", 0) == (text, len(raw))


def test_placement_stays_on_screen():
    from PySide6.QtWidgets import QApplication

    from emojify.ui import placement

    app = QApplication.instance() or QApplication([])
    screen = app.primaryScreen().availableGeometry()
    for mode in ("tray", "center", "cursor"):
        pos, _name = placement.position((300, 200), 18, mode, False, {})
        assert screen.x() - 18 <= pos.x() <= screen.right() - 300 + 19
        assert screen.y() - 18 <= pos.y() <= screen.bottom() - 200 + 19
    pos, name = placement.position((300, 200), 18, "tray", True, {})
    pinned, _ = placement.position((300, 200), 18, "tray", True, {name: [5, 7]})
    geo = app.primaryScreen().geometry()
    assert (pinned.x(), pinned.y()) == (max(geo.x() + 5, screen.x() - 18), max(geo.y() + 7, screen.y() - 18))
