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


# -- keyboard ----------------------------------------------------------------------------------------


@linux_only
def test_plasma_layout_change_is_noticed(tmp_path, monkeypatch):
    from emojify import keygrab

    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    conf = {"LayoutList": "us", "VariantList": ""}
    monkeypatch.setattr(keygrab, "_kconfig", lambda _file, _group, key: conf.get(key, ""))
    rc = tmp_path / "kxkbrc"
    rc.write_text("1")
    xkb = keygrab.Xkb()
    assert xkb.keycode_for(0x76) == 47
    conf["VariantList"] = "dvorak"
    rc.write_text("2")
    os.utime(rc, ns=(1, 1))
    assert xkb.keycode_for(0x76) == 52


@linux_only
def test_x11_shortcut_follows_the_layout(monkeypatch, app):
    from emojify import x11

    monkeypatch.delenv("DISPLAY", raising=False)
    cap = x11.X11Capture(lambda: None)
    keys = {"codes": [60]}
    grabbed = []
    cap._xkb = SimpleNamespace(reset=lambda: None, keycodes=lambda _sym: list(keys["codes"]))
    cap.conn, cap.available = SimpleNamespace(), True
    monkeypatch.setattr(cap, "_ungrab_hotkey", lambda: None)
    monkeypatch.setattr(cap, "_try_keys", lambda codes, mods: grabbed.append(codes) or True)
    cap._remap.setInterval(1)
    note = bytes([x11.MAPPING_NOTIFY]) + bytes(31)
    cap._map_conn = SimpleNamespace(events=lambda: [note, note])
    try:
        cap.set_shortcut("Meta+.")
        cap._read_mapping()
        spin(30)
        assert grabbed == [[60]]  # same key: nothing to do
        keys["codes"] = [26]  # Dvorak
        cap._read_mapping()
        spin(30)
        assert grabbed == [[60], [26]] and cap._hot_codes == [26]
    finally:
        cap.conn = cap._map_conn = None


# -- the user's own shortcuts and rules ------------------------------------------------------------------


@linux_only
def test_gnome_shortcut_list_is_not_rewritten_blindly(monkeypatch):
    from emojify import wayland

    sets = []

    def gs(*args):
        if args[0] == "set":
            sets.append(args)
        return None if args[-1] == "custom-keybindings" and args[0] == "get" else ""

    g = wayland.GnomeDesktop()
    monkeypatch.setattr(wayland.shutil, "which", lambda name: "/usr/bin/" + name)
    monkeypatch.setattr(g, "_gs", gs)
    g._register("Meta+.", "emojify")
    g.unsetup()
    assert not [s for s in sets if "custom-keybindings" in s]


@linux_only
def test_kwin_rules_and_other_shortcuts_are_not_rewritten_blindly(monkeypatch):
    from emojify import kde

    ran, calls = [], []
    monkeypatch.setattr(kde, "_run", lambda *cmd, **_k: ran.append(cmd) or (None if cmd[0] == "kreadconfig6" else ""))
    kde.install_focus_rule()
    assert not [c for c in ran if c[0] == "kwriteconfig6" and "Order" in c]

    def dbus(_dest, _path, method, *args):
        calls.append(method.rsplit(".", 1)[-1])
        if method.endswith(".action"):
            return 'string "x.desktop"\n string "open"\n string "X"\n string "Abrir X"'
        return None  # kglobalaccel stopped answering

    monkeypatch.setattr(kde, "_dbus", dbus)
    kde.free_shortcut("Meta+.")
    assert calls and not [c for c in calls if c.startswith("set")]


# -- AppImage and updates ---------------------------------------------------------------------------------


@linux_only
def test_appimage_in_a_folder_with_spaces(tmp_path, monkeypatch):
    from emojify import app as appmod
    from emojify import desktop, wayland

    monkeypatch.setenv("APPIMAGE", "/home/x/Mis apps/100%/Emojify.AppImage")
    path = appmod.exec_path()
    assert path == '"/home/x/Mis apps/100%/Emojify.AppImage"'
    monkeypatch.setattr(desktop, "AUTOSTART_FILE", tmp_path / "autostart" / "emojify.desktop")
    d = desktop.Desktop()
    monkeypatch.setattr(d, "_systemd_unit_exists", lambda: False)
    d.set_autostart(True, path)
    assert 'Exec="/home/x/Mis apps/100%%/Emojify.AppImage" --daemon\n' in desktop.AUTOSTART_FILE.read_text()

    sway, sent = wayland.SwayDesktop(), []
    monkeypatch.setattr(wayland.shutil, "which", lambda name: "/usr/bin/" + name)
    monkeypatch.setattr(sway, "_msg", lambda *a: sent.append(a) or "")
    sway._register("Meta+.", path)
    assert [a[-1] for a in sent if "bindsym" in a] == ["env " + path]
    monkeypatch.setenv("APPIMAGE", "/opt/Emojify.AppImage")
    assert appmod.exec_path() == "/opt/Emojify.AppImage"


@linux_only
def test_hyprland_knows_its_own_appimage(monkeypatch):
    from emojify import wayland

    h = wayland.HyprlandDesktop()
    bind = {"modmask": 64, "key": "period", "dispatcher": "exec", "arg": "/opt/Emojify-1.3.2-x86_64.AppImage"}
    monkeypatch.setattr(h, "_ctl", lambda *_a: json.dumps([bind]))
    assert h.shortcut_conflict("Meta+.") == ""


@linux_only
def test_update_download_gets_more_time_than_a_check(app, monkeypatch):
    from emojify import app as appmod

    limits = []
    monkeypatch.setattr(appmod.QTimer, "singleShot", lambda ms, *_a: limits.append(ms))
    monkeypatch.setattr(appmod.QProcess, "start", lambda *_a: None)
    for job in ("app-version", "app-update"):
        appmod.EmojifyApp._network_job(None, job, lambda *_a: None)
    assert limits[0] == 300_000 and limits[1] >= 1800_000
