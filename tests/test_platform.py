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


@pytest.mark.skipif(sys.platform == "win32", reason="Wayland only")
def test_paste_served_by_clipboard_keeper():
    """wl-clip-persist copies every new clipboard and owns it from then on: that's not a failed paste."""
    from types import SimpleNamespace

    from PySide6.QtCore import QEventLoop, QTimer
    from PySide6.QtWidgets import QApplication

    from emojify import config, insert

    class Keeper:
        available = True
        sets: list[dict[str, bytes]] = []
        selection_changed = SimpleNamespace(connect=lambda slot: None)

        def set(self, data, on_send=None, settle_ms=0, on_taken=None):
            self.sets.append(data)
            if on_taken is not None:
                on_taken()
            return True

        def snapshot(self, done):
            done({"text/plain": b"mine"})

    app = QApplication.instance() or QApplication([])
    dc = Keeper()
    ins = insert.Inserter(config.Config(), clip=dc)
    keys = []
    ins.keyboard = SimpleNamespace(available=lambda: True, combo=lambda *codes: keys.append(codes))
    results = []
    loop = QEventLoop()
    ins.finished.connect(lambda ok, msg: (results.append((ok, msg)), loop.quit()))
    QTimer.singleShot(3000, loop.quit)
    for text in ("a", "b", "c"):
        ins.insert(text, "app", focused=True)
    loop.exec()
    assert app is not None
    assert results == [(True, "")]
    assert len(keys) == 2  # "a", then the queued "bc"
    assert [d["text/plain"] for d in dc.sets] == [b"a", b"bc", b"mine"]


@pytest.mark.skipif(sys.platform == "win32", reason="Linux only")
def test_inputdev_ioctls():
    from emojify import inputdev

    assert inputdev.EVIOCGRAB == 0x40044590  # values from <linux/input.h>
    assert inputdev._ioc(inputdev._READ, 0x06, 256) == 0x81004506  # EVIOCGNAME(256)
    assert inputdev._bits(b"\x00\x05\x80") == {8, 10, 23}


@pytest.mark.skipif(sys.platform == "win32", reason="Linux only")
def test_dragging_the_picker_is_not_a_click_outside():
    """Dragging hands the pointer to the compositor: Qt sees it leave before the outside-click check
    runs. The press Qt got on our window must still count as inside, or the keyboard is released."""
    import time

    from PySide6.QtCore import QEvent, QObject
    from PySide6.QtWidgets import QApplication, QWidget

    from emojify.keygrab import KeyCapture

    QApplication.instance() or QApplication([])
    cap = KeyCapture.__new__(KeyCapture)  # no input devices: only the click logic
    QObject.__init__(cap)
    cap._own_press = 0.0
    outside = []
    cap.outside_click.connect(lambda: outside.append(True))
    window = QWidget()
    window.show()  # visible, but the pointer is not over it (as during a drag)

    cap._click_at = time.monotonic()
    cap._check_outside()
    assert outside == [True]  # a click elsewhere still counts

    outside.clear()
    cap._click_at = time.monotonic()
    cap.eventFilter(window, QEvent(QEvent.Type.MouseButtonPress))  # Qt delivered the press to us
    cap._check_outside()
    assert outside == []
    window.close()
