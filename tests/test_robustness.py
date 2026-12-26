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


class GoneKeyboard:
    """A device whose keyboard was unplugged: its descriptor is always readable and every read fails."""

    name = "kbd"

    def __init__(self):
        self.fd, w = os.pipe()
        os.close(w)
        self.reads = 0

    def read(self):
        self.reads += 1
        raise OSError(19, "No such device")

    def grab(self):
        pass

    ungrab = grab

    def leds(self):
        return set()

    pressed = leds

    def close(self):
        if self.fd >= 0:
            os.close(self.fd)
            self.fd = -1


@linux_only
def test_unplugged_keyboard_does_not_spin(app, monkeypatch):
    from emojify import keygrab

    monkeypatch.setattr(keygrab.ev_, "list_devices", lambda: [])
    monkeypatch.setattr(keygrab, "_kconfig", lambda *_a: "")
    monkeypatch.setattr(keygrab, "current_layout", lambda: 0)
    cap = keygrab.KeyCapture(lambda: None)
    dev = GoneKeyboard()
    n = QSocketNotifier(dev.fd, QSocketNotifier.Type.Read, cap)
    n.setEnabled(False)
    n.activated.connect(lambda *_a: cap._read(dev))
    cap._keyboards, cap._notifiers = [dev], {dev.fd: n}
    cap.available, cap._scanned = True, time.monotonic()
    cap.start()
    assert cap.grabbed
    spin(60)
    assert dev.reads == 1
    assert not cap.grabbed and dev.fd == -1
    assert time.monotonic() - cap._scanned > 30  # looked for again the next time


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


@linux_only
def test_x11_gives_the_keyboard_back_when_nobody_is_there(monkeypatch, app):
    """No screen locker can start while we hold the keyboard."""
    from emojify import x11

    monkeypatch.delenv("DISPLAY", raising=False)
    cap = x11.X11Capture(lambda: None)
    left = []
    cap.outside_click.connect(lambda: left.append(1))
    cap._grabbed, cap._last_input = True, time.monotonic()
    cap._tick()
    assert left == []
    cap._last_input -= x11.IDLE_RELEASE_S + 1
    cap._tick()
    assert left == [1]
    cap._grabbed = False


@linux_only
def test_x11_closes_when_another_window_takes_the_focus(monkeypatch, app):
    """The emoji was written in whatever window popped up while the picker was open."""
    from emojify import x11

    monkeypatch.delenv("DISPLAY", raising=False)
    cap = x11.X11Capture(lambda: None)
    left, active = [], [0]
    cap.outside_click.connect(lambda: left.append(1))
    cap.conn, cap._grabbed = SimpleNamespace(pointer=lambda: (5, 5, 0), active_window=lambda: active[0]), True
    try:
        for active[0] in (0, 70, 70, 0, 70):  # the chat; 0: the window manager is busy
            cap._poll_pointer()
        assert left == []
        active[0] = 80
        cap._poll_pointer()
        cap._poll_pointer()
        assert left == [1]
    finally:
        cap.conn, cap._grabbed = None, False


@pytest.mark.skipif(sys.platform != "win32", reason="Windows only")
def test_windows_closes_when_another_window_takes_the_focus(monkeypatch, app):
    """SendInput writes in whatever window has the focus: a dialog that popped up got the emoji."""
    from emojify import winhook

    active, ours = [70], [False]
    fake = SimpleNamespace(GetForegroundWindow=lambda: active[0])
    monkeypatch.setattr(winhook.WinCapture, "_run", lambda self: self._ready.set())  # no real hooks
    monkeypatch.setattr(winhook, "user32", fake)
    monkeypatch.setattr(winhook, "foreground_is_ours", lambda: ours[0])
    cap, left = winhook.WinCapture(lambda: None), []
    cap.outside_click.connect(lambda: (left.append(1), cap.stop()))
    cap.start()
    for active[0] in (70, None, 70):  # None: Windows is moving the focus
        assert cap.check_focus()
    active[0], ours[0] = 90, True  # our own menu
    assert cap.check_focus()
    active[0], ours[0] = 80, False
    assert not cap.check_focus()
    assert left == [1]
    assert cap.check_focus()  # staying open, clicks on emojis write in the new window
    cap.start()  # the shortcut takes the keyboard back there
    assert cap.check_focus() and left == [1]
    cap.watch_pointer(True)  # and nobody has to choose an emoji for it to notice
    active[0] = 70
    spin(250)
    cap.watch_pointer(False)
    assert left == [1, 1]


@pytest.mark.skipif(not os.environ.get("DBUS_SESSION_BUS_ADDRESS"), reason="needs a session bus")
@linux_only
def test_screen_lock_and_sleep_are_noticed(monkeypatch):
    from emojify import dbusmini

    monkeypatch.setenv("DBUS_SYSTEM_BUS_ADDRESS", os.environ["DBUS_SESSION_BUS_ADDRESS"])
    locked = []
    dbusmini.watch_lock(lambda: locked.append(1))
    desktop_bus = dbusmini.Bus()
    try:
        for path, iface, member, args in (
            ("/org/xfce/ScreenSaver", "org.xfce.ScreenSaver", "ActiveChanged", ("b", True)),
            ("/org/freedesktop/login1", "org.freedesktop.login1.Manager", "PrepareForSleep", ("b", True)),
            ("/org/freedesktop/login1/session/_31", "org.freedesktop.login1.Session", "Lock", ()),
            ("/ScreenSaver", "org.freedesktop.ScreenSaver", "ActiveChanged", ("b", False)),  # unlocked
            ("/org/freedesktop/login1", "org.freedesktop.login1.Manager", "PrepareForSleep", ("b", False)),  # awake
        ):
            desktop_bus.emit(path, iface, member, *args)
        end = time.monotonic() + 3
        while len(locked) < 3 and time.monotonic() < end:
            time.sleep(0.02)
        time.sleep(0.1)
        assert len(locked) == 3
    finally:
        desktop_bus.close()


@linux_only
def test_portal_that_stops_answering_does_not_leave_ctrl_down(monkeypatch):
    from emojify import portal

    sent = []

    class Bus:
        def call(self, _dest, path, _iface, method, _sig="", *args, timeout=0):
            sent.append((method, *args[2:]) if method.startswith("Notify") else (method, path))
            if args[2:] == (portal.KEYSYMS.get(47, 47), 1):
                raise TimeoutError("no answer")
            return []

    monkeypatch.setattr(portal.dbusmini, "session", lambda: Bus())
    kb = portal.PortalKeyboard()
    kb._session = "/session"
    with pytest.raises(OSError):
        kb.combo(29, 47)
    end = time.monotonic() + 2
    while ("Close", "/session") not in sent and time.monotonic() < end:
        time.sleep(0.01)
    ups = [s[1] for s in sent if s[0].startswith("Notify") and s[2] == 0]
    assert portal.KEYSYMS.get(29, 29) in ups and sent[-1] == ("Close", "/session")
    assert not kb.available()


def test_picker_does_not_stay_open_off_screen(monkeypatch):
    """The laptop is unplugged from its big monitor with the picker open."""
    from PySide6.QtCore import QRect

    from emojify import app as appmod

    monkeypatch.setattr(appmod, "desk", SimpleNamespace(places_window=True))
    closed = []
    picker = SimpleNamespace(isVisible=lambda: True, dismiss=lambda: closed.append(1),
                             frameGeometry=lambda: QRect(752, 273, 484, 505))
    screen = [QRect(0, 0, 1366, 800)]
    fake = SimpleNamespace(picker=picker, qapp=SimpleNamespace(
        screens=lambda: [SimpleNamespace(geometry=lambda: screen[0])]))
    appmod.EmojifyApp._screens_changed(fake)
    assert closed == []
    screen[0] = QRect(0, 0, 800, 600)
    appmod.EmojifyApp._screens_changed(fake)
    assert closed == [1]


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
