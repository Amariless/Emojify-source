"""Things that went wrong in real use: damaged files, full disks, other programs copying at the same time,
keyboards that disappear, desktop tools that don't answer."""

import json
import os
import sys
import threading
import time
from types import SimpleNamespace

import pytest
from PySide6.QtCore import QEventLoop, QMimeData, QObject, QSocketNotifier, QTimer, Signal
from PySide6.QtWidgets import QApplication

from emojify import config, paths, state

linux_only = pytest.mark.skipif(sys.platform == "win32", reason="Linux only")


@pytest.fixture
def app():
    yield QApplication.instance() or QApplication([])


def spin(ms):
    loop = QEventLoop()
    QTimer.singleShot(ms, loop.quit)
    loop.exec()


# -- files -----------------------------------------------------------------------------------------


@pytest.mark.parametrize("damage", [lambda raw: raw[:-30], lambda raw: b"[]", lambda raw: b"\xff\xfe" + raw])
def test_damaged_state_is_kept_aside(tmp_path, damage):
    """Half-written favorites used to load as empty, and the next emoji used wiped them for good."""
    path = tmp_path / "state.json"
    state.save(state.State(favorites=["🐙"], texts=["mi firma"]), path)
    damaged = damage(path.read_bytes())
    path.write_bytes(damaged)
    st = state.load(path)
    st.record("😀", 36)
    state.save(st, path)
    assert (tmp_path / "state.json.damaged").read_bytes() == damaged
    assert json.loads(path.read_text(encoding="utf-8"))["recents"] == ["😀"]


@pytest.mark.parametrize("extra", ["\nbroken = = 1\n".encode(), b'\nx = "\xe9"\n'])
def test_config_with_a_typo_survives_a_save(tmp_path, extra):
    path = tmp_path / "config.toml"
    cfg = config.Config()
    cfg.general.shortcut = "Ctrl+Alt+E"
    config.save(cfg, path)
    path.write_bytes(path.read_bytes() + extra)
    mine = path.read_bytes()
    assert not config.readable(path)
    config.save(config.load(path), path)
    assert (tmp_path / "config.toml.damaged").read_bytes() == mine
    assert config.readable(path)


def test_disk_full_is_reported_and_not_fatal(tmp_path, monkeypatch):
    path = tmp_path / "state.json"
    state.save(state.State(favorites=["🐙"]), path)
    before = path.read_bytes()
    seen = []
    monkeypatch.setattr(paths, "on_write_error", seen.append)

    def full(*_args):
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(paths.os, "replace", full)
    assert not state.save(state.State(), path)
    assert not config.save(config.Config(), tmp_path / "config.toml")
    assert [exc.errno for exc in seen] == [28, 28]
    assert path.read_bytes() == before
    assert [p.name for p in tmp_path.iterdir()] == ["state.json"]  # no .tmp left


@linux_only
def test_symlinked_config_stays_a_symlink(tmp_path):
    real, link = tmp_path / "dotfiles.toml", tmp_path / "config.toml"
    config.save(config.Config(), real)
    link.symlink_to(real)
    cfg = config.Config()
    cfg.window.columns = 11
    config.save(cfg, link)
    assert link.is_symlink() and config.load(real).window.columns == 11


# -- clipboard ---------------------------------------------------------------------------------------


class FakeClipboard(QObject):
    """data-control as the compositor behaves: one owner, a signal for every change."""

    selection_changed = Signal()
    available = True

    def __init__(self, content):
        super().__init__()
        self.content = {"text/plain": content}
        self.own_selection = False
        self._taken = None

    def set(self, data, on_send=None, settle_ms=0, on_taken=None):
        self.content, self._taken, self.own_selection = dict(data), on_taken, True
        self.on_send = on_send
        self.selection_changed.emit()
        return True

    def clear(self):
        self.content = {}

    def snapshot(self, done):
        data = dict(self.content)
        QTimer.singleShot(5, lambda: done(data))

    def copied_elsewhere(self, content):
        taken, self._taken, self.own_selection = self._taken, None, False
        self.content = {"text/plain": content}
        if taken:
            taken()
        self.selection_changed.emit()


def _inserter(dc, reads=True):
    from emojify import insert

    def combo(*_codes):
        if reads:
            QTimer.singleShot(1, lambda: dc.on_send("text/plain"))

    ins = insert.Inserter(config.Config(), clip=dc)
    ins.keyboard = SimpleNamespace(available=lambda: True, combo=combo)
    ins.READ_TIMEOUT_MS = 120
    return ins


@linux_only
def test_what_was_copied_after_opening_the_picker_comes_back(app):
    dc = FakeClipboard(b"old")
    ins = _inserter(dc)
    ins.snapshot()
    spin(20)
    dc.copied_elsewhere(b"new")
    ins.insert("😀", "", focused=True)
    spin(300)
    assert dc.content == {"text/plain": b"new"}


@linux_only
@pytest.mark.parametrize("reads", [True, False])
def test_what_is_copied_during_a_paste_stays(app, reads):
    dc = FakeClipboard(b"old")
    ins = _inserter(dc, reads)
    ins.snapshot()
    spin(20)
    ins.insert("😀", "", focused=True)
    spin(20)
    dc.copied_elsewhere(b"new")
    spin(400)
    assert dc.content == {"text/plain": b"new"} and not dc.own_selection


@linux_only
def test_clipboard_keeper_still_gives_the_old_clipboard_back(app):
    dc = FakeClipboard(b"old")
    ins = _inserter(dc)
    ins.snapshot()
    spin(20)
    ins.insert("😀", "", focused=True)
    dc.copied_elsewhere("😀".encode())  # wl-clip-persist owns our emoji now
    spin(400)
    assert dc.content == {"text/plain": b"old"}


@linux_only
def test_qt_clipboard_keeps_new_copies_and_password_marks(app, monkeypatch):
    from emojify import insert

    cb = QApplication.clipboard()

    def copy(text, secret=False):
        md = QMimeData()
        md.setText(text)
        if secret:
            md.setData(insert.KLIPPER_HINT, b"secret")
        cb.setMimeData(md)

    kb = SimpleNamespace(available=lambda: True,
                         combo=lambda *_c: QTimer.singleShot(1, lambda: cb.mimeData().data("text/plain")))
    ins = insert.Inserter(config.Config(), keyboard=kb)
    copy("contraseña", secret=True)
    ins.snapshot()
    ins.insert("😀", "", focused=True)
    spin(300)
    assert cb.text() == "contraseña"
    assert cb.mimeData().hasFormat(insert.KLIPPER_HINT)  # or it ends up in the clipboard history

    copy("old")
    ins.snapshot()
    copy("new")
    ins.insert("😀", "", focused=True)
    spin(300)
    assert cb.text() == "new"
    ins.snapshot()
    ins.insert("😀", "", focused=True)
    copy("newer")
    spin(400)
    assert cb.text() == "newer"
    cb.clear()  # Qt would destroy our data after Python is gone


@linux_only
def test_slow_clipboard_owner_is_waited_for(app):
    """An app that needs more than a second to hand over its clipboard lost it."""
    from emojify import wlclip

    dc = wlclip.DataControl.__new__(wlclip.DataControl)
    QObject.__init__(dc)
    dc._snapshot_ready.connect(lambda cb, data: cb(data))
    dc.selection, dc.own_selection, dc._current, dc.sock = 7, False, None, object()
    dc._offers = {7: ["text/plain"]}

    def slow(_obj, _op, _payload=b"", fd=None):
        fd = os.dup(fd)
        threading.Timer(1.3, lambda: (os.write(fd, b"LENTO"), os.close(fd))).start()

    dc._send = slow
    got = []
    dc.snapshot(got.append)
    end = time.monotonic() + 4
    while not got and time.monotonic() < end:
        spin(50)
    assert got == [{"text/plain": b"LENTO"}]
    dc.sock = None
