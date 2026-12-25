"""X11 desktops (Cinnamon, XFCE, MATE, LXQt, GNOME and Plasma on X11): everything goes through the X
server, so nothing needs root or /dev/input.

- Global shortcut: a passive key grab on the root window (XGrabKey). If another program already holds
  that key the server refuses it (BadAccess): that is how a taken shortcut is detected.
- Keyboard capture: while the picker is open, an active keyboard grab (XGrabKeyboard) brings every key
  to us instead of the focused window, so the chat keeps the focus. Keys are translated with the
  server's own keymap (xkbcommon-x11) and posted to the search field, like keygrab.py does with evdev.
- Clicks outside the picker: the pointer buttons are polled while it is open (no global mouse grab).
- Typing: Ctrl+V through XTest. The grab would catch those keys too, so it is released around them.
  The clipboard is an X selection, which works without the focus.
- Window: the picker places itself and asks not to take the focus (WM_HINTS input = False).

The capture's X connection is also used from the watchdog thread; libxcb is thread-safe.
"""

from __future__ import annotations

import ctypes
import ctypes.util
import os
import struct
import threading
import time
from typing import Callable

from PySide6.QtCore import QCoreApplication, QEvent, QObject, QSocketNotifier, Qt, QTimer, Signal
from PySide6.QtGui import QCursor, QKeySequence
from PySide6.QtWidgets import QApplication, QWidget

from .debug import log
from .desktop import Desktop
from .i18n import _
from .keygrab import WATCHDOG_S, KeyCapture, Xkb

KEY_PRESS, KEY_RELEASE = 2, 3
MAPPING_NOTIFY = 34
BAD_ACCESS = 10
GRAB_SUCCESS = 0
SHIFT, LOCK, CONTROL, MOD1, MOD2, MOD4 = 1, 2, 4, 8, 16, 64
LOCK_VARIANTS = (0, LOCK, MOD2, LOCK | MOD2)  # Caps Lock / Num Lock must not break the shortcut
BUTTONS_MASK = 256 | 512 | 1024  # Button1..3
POINTER_POLL_MS = 25
IDLE_RELEASE_S = 45  # shorter than any automatic screen lock, which can't start while we hold the keyboard
XKB_STATE_MODS_LOCKED = 1 << 2
XKB_STATE_LAYOUT_EFFECTIVE = 1 << 7

vp, u8, u16, u32 = ctypes.c_void_p, ctypes.c_uint8, ctypes.c_uint16, ctypes.c_uint32


class _Cookie(ctypes.Structure):
    _fields_ = [("sequence", ctypes.c_uint)]


class _ScreenIter(ctypes.Structure):
    _fields_ = [("data", vp), ("rem", ctypes.c_int), ("index", ctypes.c_int)]


def _load(names: tuple[str, ...]) -> ctypes.CDLL:
    for name in names:
        path = ctypes.util.find_library(name) if "." not in name else name
        if path:
            try:
                return ctypes.CDLL(path)
            except OSError:
                continue
    raise OSError(f"missing library: {names[0]}")


_xcb = None
_libc = ctypes.CDLL(None)
_libc.free.argtypes = [vp]


def xcb() -> ctypes.CDLL:
    global _xcb
    if _xcb is None:
        lib = _load(("xcb", "libxcb.so.1"))
        for fn, res, args in (
            ("xcb_connect", vp, [ctypes.c_char_p, ctypes.POINTER(ctypes.c_int)]),
            ("xcb_connection_has_error", ctypes.c_int, [vp]),
            ("xcb_disconnect", None, [vp]),
            ("xcb_get_setup", vp, [vp]),
            ("xcb_setup_roots_iterator", _ScreenIter, [vp]),
            ("xcb_screen_next", None, [ctypes.POINTER(_ScreenIter)]),
            ("xcb_get_file_descriptor", ctypes.c_int, [vp]),
            ("xcb_flush", ctypes.c_int, [vp]),
            ("xcb_poll_for_event", vp, [vp]),
            ("xcb_request_check", vp, [vp, _Cookie]),
            ("xcb_grab_key_checked", _Cookie, [vp, u8, u32, u16, u8, u8, u8]),
            ("xcb_ungrab_key", _Cookie, [vp, u8, u32, u16]),
            ("xcb_grab_keyboard", _Cookie, [vp, u8, u32, u32, u8, u8]),
            ("xcb_grab_keyboard_reply", vp, [vp, _Cookie, vp]),
            ("xcb_ungrab_keyboard", _Cookie, [vp, u32]),
            ("xcb_query_pointer", _Cookie, [vp, u32]),
            ("xcb_query_pointer_reply", vp, [vp, _Cookie, vp]),
            ("xcb_intern_atom", _Cookie, [vp, u8, u16, ctypes.c_char_p]),
            ("xcb_intern_atom_reply", vp, [vp, _Cookie, vp]),
            ("xcb_get_property", _Cookie, [vp, u8, u32, u32, u32, u32, u32]),
            ("xcb_get_property_reply", vp, [vp, _Cookie, vp]),
            ("xcb_get_property_value", vp, [vp]),
            ("xcb_get_property_value_length", ctypes.c_int, [vp]),
        ):
            f = getattr(lib, fn)
            f.restype, f.argtypes = res, args
        _xcb = lib
    return _xcb


class XConn:
    """One xcb connection with the few requests Emojify needs."""

    def __init__(self) -> None:
        self.lib = xcb()
        screen = ctypes.c_int(0)
        self.c = self.lib.xcb_connect(None, ctypes.byref(screen))
        if not self.c or self.lib.xcb_connection_has_error(self.c):
            raise OSError("cannot connect to the X server")
        it = self.lib.xcb_setup_roots_iterator(self.lib.xcb_get_setup(self.c))
        for _i in range(screen.value):
            self.lib.xcb_screen_next(ctypes.byref(it))
        self.root = struct.unpack_from("<I", ctypes.string_at(it.data, 4))[0]
        self._atoms: dict[str, int] = {}

    def fileno(self) -> int:
        return self.lib.xcb_get_file_descriptor(self.c)

    def flush(self) -> None:
        self.lib.xcb_flush(self.c)

    def events(self) -> list[bytes]:
        out = []
        while True:
            ev = self.lib.xcb_poll_for_event(self.c)
            if not ev:
                return out
            out.append(ctypes.string_at(ev, 32))
            _libc.free(ev)

    def _reply(self, fn: str, cookie: _Cookie, size: int) -> bytes | None:
        reply = getattr(self.lib, fn)(self.c, cookie, None)
        if not reply:
            return None
        try:
            return ctypes.string_at(reply, size)
        finally:
            _libc.free(reply)

    def check(self, cookie: _Cookie) -> int:
        """0, or the X error code of a checked request."""
        err = self.lib.xcb_request_check(self.c, cookie)
        if not err:
            return 0
        code = ctypes.string_at(err, 2)[1]
        _libc.free(err)
        return code

    def atom(self, name: str) -> int:
        if name not in self._atoms:
            raw = name.encode()
            data = self._reply("xcb_intern_atom_reply", self.lib.xcb_intern_atom(self.c, 0, len(raw), raw), 12)
            self._atoms[name] = struct.unpack_from("<I", data, 8)[0] if data else 0
        return self._atoms[name]

    def get_property(self, window: int, prop: str, type_atom: int = 0, length: int = 256) -> bytes:
        cookie = self.lib.xcb_get_property(self.c, 0, window, self.atom(prop), type_atom, 0, length)
        reply = self.lib.xcb_get_property_reply(self.c, cookie, None)
        if not reply:
            return b""
        try:
            n = self.lib.xcb_get_property_value_length(reply)
            return ctypes.string_at(self.lib.xcb_get_property_value(reply), n) if n > 0 else b""
        finally:
            _libc.free(reply)

    def pointer(self) -> tuple[int, int, int]:
        """Root x, y and the button mask."""
        data = self._reply("xcb_query_pointer_reply", self.lib.xcb_query_pointer(self.c, self.root), 26)
        if not data:
            return 0, 0, 0
        x, y = struct.unpack_from("<hh", data, 16)
        (mask,) = struct.unpack_from("<H", data, 24)
        return x, y, mask

    def grab_keyboard(self) -> bool:
        cookie = self.lib.xcb_grab_keyboard(self.c, 0, self.root, 0, 1, 1)  # CurrentTime, async, async
        data = self._reply("xcb_grab_keyboard_reply", cookie, 2)
        return bool(data) and data[1] == GRAB_SUCCESS

    def ungrab_keyboard(self) -> None:
        self.lib.xcb_ungrab_keyboard(self.c, 0)
        self.flush()

    def sync(self) -> None:
        """Round trip: every request sent before has been processed by the server."""
        self.pointer()

    def active_window(self) -> int:
        """The focused window (the window manager's _NET_ACTIVE_WINDOW), 0 if unknown."""
        raw = self.get_property(self.root, "_NET_ACTIVE_WINDOW", 33, 1)  # XA_WINDOW
        return struct.unpack_from("<I", raw)[0] if len(raw) >= 4 else 0

    def active_window_class(self) -> str:
        """"instance|class" of the focused window."""
        win = self.active_window()
        if not win:
            return ""
        parts = [p.decode(errors="replace") for p in self.get_property(win, "WM_CLASS", 31).split(b"\0") if p]
        return "|".join(parts[:2])

    def close(self) -> None:
        if self.c:
            self.lib.xcb_disconnect(self.c)
            self.c = None


# -- keys -------------------------------------------------------------------------------

_SPECIAL_KEYSYMS = {
    Qt.Key.Key_Space: 0x20, Qt.Key.Key_Return: 0xff0d, Qt.Key.Key_Enter: 0xff8d, Qt.Key.Key_Escape: 0xff1b,
    Qt.Key.Key_Tab: 0xff09, Qt.Key.Key_Backspace: 0xff08, Qt.Key.Key_Insert: 0xff63, Qt.Key.Key_Delete: 0xffff,
    Qt.Key.Key_Home: 0xff50, Qt.Key.Key_End: 0xff57, Qt.Key.Key_PageUp: 0xff55, Qt.Key.Key_PageDown: 0xff56,
    Qt.Key.Key_Left: 0xff51, Qt.Key.Key_Up: 0xff52, Qt.Key.Key_Right: 0xff53, Qt.Key.Key_Down: 0xff54,
    Qt.Key.Key_Print: 0xff61, Qt.Key.Key_Pause: 0xff13, Qt.Key.Key_Menu: 0xff67,
}


def keysym_for(key: Qt.Key) -> int:
    k = int(key.value if hasattr(key, "value") else key)
    if k in {int(q.value) for q in _SPECIAL_KEYSYMS}:
        return next(v for q, v in _SPECIAL_KEYSYMS.items() if int(q.value) == k)
    if 0x21 <= k <= 0x7e:
        return ord(chr(k).lower())
    if int(Qt.Key.Key_F1.value) <= k <= int(Qt.Key.Key_F35.value):
        return 0xffbe + k - int(Qt.Key.Key_F1.value)
    if 0xa0 <= k <= 0xff:
        return ord(chr(k).lower())
    if 0x100 <= k < 0x110000:
        return 0x1000000 + ord(chr(k).lower())
    return 0


def x_modifiers(mods: Qt.KeyboardModifier) -> int:
    out = 0
    for qt, x in ((Qt.KeyboardModifier.ShiftModifier, SHIFT), (Qt.KeyboardModifier.ControlModifier, CONTROL),
                  (Qt.KeyboardModifier.AltModifier, MOD1), (Qt.KeyboardModifier.MetaModifier, MOD4)):
        if mods & qt:
            out |= x
    return out


def shortcut_text(sequence: str) -> str:
    """"Meta+." → "Super+." (the name X11 desktops use)."""
    return QKeySequence(sequence).toString(QKeySequence.SequenceFormat.NativeText).replace("Meta", "Super")


class X11Xkb(Xkb):
    """Xkb with the keymap and lock state of the X server (whatever the desktop configured)."""

    def __init__(self, conn: XConn) -> None:
        super().__init__()
        lib = _load(("xkbcommon-x11", "libxkbcommon-x11.so.0"))
        for fn, res, args in (
            ("xkb_x11_setup_xkb_extension", ctypes.c_int, [vp, u16, u16, ctypes.c_int, vp, vp, vp, vp]),
            ("xkb_x11_get_core_keyboard_device_id", ctypes.c_int32, [vp]),
            ("xkb_x11_keymap_new_from_device", vp, [vp, vp, ctypes.c_int32, ctypes.c_int]),
            ("xkb_x11_state_new_from_device", vp, [vp, vp, ctypes.c_int32]),
        ):
            f = getattr(lib, fn)
            f.restype, f.argtypes = res, args
        for fn, res, args in (
            ("xkb_keymap_unref", None, [vp]),
            ("xkb_keymap_min_keycode", u32, [vp]),
            ("xkb_keymap_max_keycode", u32, [vp]),
            ("xkb_keymap_key_get_syms_by_level", ctypes.c_int, [vp, u32, u32, u32, ctypes.POINTER(ctypes.POINTER(u32))]),
            ("xkb_state_serialize_mods", u32, [vp, ctypes.c_int]),
            ("xkb_state_serialize_layout", u32, [vp, ctypes.c_int]),
        ):
            f = getattr(self.lib, fn)
            f.restype, f.argtypes = res, args
        self.x11 = lib
        self.conn = conn
        self.group = 0  # the layout in use at the last reset
        if not lib.xkb_x11_setup_xkb_extension(conn.c, 1, 0, 0, None, None, None, None):
            raise OSError("no XKB extension")
        self.device = lib.xkb_x11_get_core_keyboard_device_id(conn.c)
        if self.device < 0:
            raise OSError("no core keyboard")

    def reset(self, group: int = 0, caps: bool = False, num: bool = False) -> None:
        """Current keymap and lock keys of the server, with no key held."""
        keymap = self.x11.xkb_x11_keymap_new_from_device(self.ctx, self.conn.c, self.device, 0)
        if not keymap:
            raise OSError("xkb keymap")
        live = self.x11.xkb_x11_state_new_from_device(keymap, self.conn.c, self.device)
        locked = self.lib.xkb_state_serialize_mods(live, XKB_STATE_MODS_LOCKED) if live else 0
        group = self.lib.xkb_state_serialize_layout(live, XKB_STATE_LAYOUT_EFFECTIVE) if live else 0
        self.group = group
        if live:
            self.lib.xkb_state_unref(live)
        if self.state:
            self.lib.xkb_state_unref(self.state)
        if self.keymap:
            self.lib.xkb_keymap_unref(self.keymap)
        self.keymap = keymap
        self.state = self.lib.xkb_state_new(keymap)
        self.lib.xkb_state_update_mask(self.state, 0, 0, locked, 0, 0, group)
        if self.compose:
            self.lib.xkb_compose_state_reset(self.compose)

    def keycodes(self, keysym: int) -> list[int]:
        """X keycodes that produce `keysym` on the first layout (first or shifted level)."""
        if not self.keymap:
            self.reset()
        found = []
        syms = ctypes.POINTER(u32)()
        for kc in range(self.lib.xkb_keymap_min_keycode(self.keymap), self.lib.xkb_keymap_max_keycode(self.keymap) + 1):
            for level in (0, 1):
                n = self.lib.xkb_keymap_key_get_syms_by_level(self.keymap, kc, 0, level, ctypes.byref(syms))
                if any(syms[i] == keysym for i in range(n)):
                    found.append(kc)
                    break
        return found


class X11Capture(KeyCapture):
    """KeyCapture through the X server: same signals, same key handling (keygrab.py), other source.

    With `hotkey=True` it also owns the global shortcut (like WinCapture on Windows) and emits `hotkey`."""

    hotkey = Signal()

    def __init__(self, target: Callable[[], QWidget], hotkey: bool = True) -> None:
        QObject.__init__(self)
        self.target = target
        self.available = False
        self.conflict = ""  # the shortcut is held by another program
        self.shortcut_ok = False
        self._own_hotkey = hotkey
        self._grabbed = False
        self._wanted = False
        self._watch_pointer = False
        self._down: set[int] = set()
        self._meta_alone = False
        self._combo = (Qt.Key.Key_Period, Qt.KeyboardModifier.MetaModifier)
        self._no_repeat = True  # the X server repeats keys itself
        self._repeat_key = 0
        self._repeat_delay, self._repeat_rate = 600, 25
        self._repeat = QTimer(self, singleShot=True, timeout=self._do_repeat)
        self._beat = time.monotonic()
        self._heartbeat = QTimer(self, interval=250, timeout=self._tick)
        self._outside_check = QTimer(self, singleShot=True, interval=40, timeout=self._check_outside)
        self._own_press = 0.0
        self._click_at = 0.0
        self._buttons = 0
        self._pointer_timer = QTimer(self, interval=POINTER_POLL_MS, timeout=self._poll_pointer)
        self._grab_retry = QTimer(self, singleShot=True, interval=50, timeout=self._try_grab)
        self._grab_tries = 0
        self._paused = False
        self._hot_codes: list[int] = []
        self._hot_mods = 0
        self._hot_down = False
        self._watch = threading.Event()  # set while grabbed: the watchdog thread only runs then
        self._last_input = time.monotonic()  # last key or pointer movement while grabbed
        self._pointer_at = (0, 0)
        self._active = 0  # the window that gets the emoji: the focused one when the picker opened
        self._shortcut = ""
        self._remap = QTimer(self, singleShot=True, interval=300, timeout=self._layout_changed)
        self._map_conn: XConn | None = None
        self.conn: XConn | None = None
        self._xkb: X11Xkb | None = None
        self._notifier: QSocketNotifier | None = None
        app = QCoreApplication.instance()
        if app is not None:
            app.installEventFilter(self)
        try:
            self.conn = XConn()
            self._xkb = X11Xkb(self.conn)
            self._xkb.reset()
            self._notifier = QSocketNotifier(self.conn.fileno(), QSocketNotifier.Type.Read, self)
            self._notifier.activated.connect(lambda *_a: self._read_x())
            self.available = True
            # The server only tells clients that don't speak XKB (self.conn does) about a new keymap this way.
            self._map_conn = XConn()
            self._map_notifier = QSocketNotifier(self._map_conn.fileno(), QSocketNotifier.Type.Read, self)
            self._map_notifier.activated.connect(lambda *_a: self._read_mapping())
        except (OSError, AttributeError) as exc:
            log("X11 keyboard capture unavailable:", exc)
        log("X11 keyboard capture", "available" if self.available else "unavailable")
        if self.available:
            threading.Thread(target=self._watchdog, name="emojify-x11-watchdog", daemon=True).start()

    # -- global shortcut ------------------------------------------------------------

    def set_shortcut(self, shortcut: str) -> None:
        super().set_shortcut(shortcut)
        self._shortcut = shortcut
        if self._own_hotkey and self.available:
            self._grab_hotkey(shortcut)

    def _read_mapping(self) -> None:
        if self._map_conn is not None and any(ev[0] & 0x7f == MAPPING_NOTIFY for ev in self._map_conn.events()):
            self._remap.start()

    def _layout_changed(self) -> None:
        """The layout changed: the shortcut may be on another physical key now."""
        if self.conn is None or not self._own_hotkey or not self._shortcut:
            return
        if self._grabbed or self._paused:
            self._remap.start()  # the picker is using the keymap: when it closes
            return
        try:
            self._xkb.reset()
        except OSError as exc:
            log("xkb reset failed:", exc)
            return
        if self._hotkey_codes(self._shortcut) != (self._hot_codes, self._hot_mods):
            self._grab_hotkey(self._shortcut)

    def _hotkey_codes(self, shortcut: str) -> tuple[list[int], int]:
        seq = QKeySequence(shortcut)
        if not seq.count():
            return [], 0
        combo = seq[0]
        sym = keysym_for(combo.key())
        return (self._xkb.keycodes(sym) if sym else []), x_modifiers(combo.keyboardModifiers())

    def _ungrab_hotkey(self) -> None:
        for kc in self._hot_codes:
            for extra in LOCK_VARIANTS:
                self.conn.lib.xcb_ungrab_key(self.conn.c, kc, self.conn.root, self._hot_mods | extra)
        self.conn.flush()
        self._hot_codes = []

    def _try_keys(self, codes: list[int], mods: int) -> bool:
        """Grabs the keys; False (and nothing grabbed) if another client holds any of them."""
        lib, c, root = self.conn.lib, self.conn.c, self.conn.root
        cookies = [(kc, extra, lib.xcb_grab_key_checked(c, 1, root, mods | extra, kc, 1, 1))
                   for kc in codes for extra in LOCK_VARIANTS]
        failed = [(kc, extra) for kc, extra, cookie in cookies if self.conn.check(cookie) == BAD_ACCESS]
        if failed:
            for kc, extra, _cookie in cookies:
                if (kc, extra) not in failed:
                    lib.xcb_ungrab_key(c, kc, root, mods | extra)
            self.conn.flush()
            return False
        return True

    def _grab_hotkey(self, shortcut: str) -> None:
        self._ungrab_hotkey()
        self.conflict = ""
        self.shortcut_ok = False
        codes, mods = self._hotkey_codes(shortcut)
        if not codes:
            log("shortcut has no key on this keymap:", shortcut)
            return
        if self._try_keys(codes, mods):
            self._hot_codes, self._hot_mods = codes, mods
            self.shortcut_ok = True
            log("shortcut grabbed:", shortcut, codes)
        else:
            self.conflict = _("otro programa")
            log("shortcut taken by another client:", shortcut)

    def is_free(self, shortcut: str) -> bool:
        """Whether the X server would give us `shortcut` (ours counts as free)."""
        if not self.available:
            return False
        codes, mods = self._hotkey_codes(shortcut)
        if not codes:
            return False
        if self.shortcut_ok and (codes, mods) == (self._hot_codes, self._hot_mods):
            return True
        if self._try_keys(codes, mods):
            for kc in codes:
                for extra in LOCK_VARIANTS:
                    self.conn.lib.xcb_ungrab_key(self.conn.c, kc, self.conn.root, mods | extra)
            self.conn.flush()
            return True
        return False

    # -- capture --------------------------------------------------------------------

    def start(self) -> None:
        if not self.available or self._grabbed:
            return
        self._wanted = True
        self._grab_tries = 0
        self._try_grab()

    def _try_grab(self) -> None:
        if not self._wanted or self._grabbed:
            return
        if not self.conn.grab_keyboard():
            self._grab_tries += 1
            if self._grab_tries < 10:  # a menu or the window manager holds the keyboard right now
                self._grab_retry.start()
            else:
                log("X keyboard grab failed")
                self._wanted = False
            return
        self._wanted = False
        self._grabbed = True
        self._down.clear()
        self._hot_down = False  # the shortcut's own release now goes to the grab, not to _read_x's hotkey branch
        self._meta_alone = False
        try:
            self._xkb.reset()  # layout and lock keys as they are now
        except OSError as exc:
            log("xkb reset failed:", exc)
        self._beat = self._last_input = time.monotonic()
        self._heartbeat.start()
        self._watch.set()
        if not self._paused:
            log("keyboard grabbed (X11)")
            self.grabbed_changed.emit(True)

    def stop(self) -> None:
        self._wanted = False
        self._grab_retry.stop()
        if self._paused:
            self._paused = False
            self.grabbed_changed.emit(False)
            return
        if not self._grabbed:
            return
        self._release()
        for code in list(self._down):
            self._post(code, False)
        self._down.clear()
        log("keyboard released (X11)")
        self.grabbed_changed.emit(False)

    def _release(self) -> None:
        self._repeat.stop()
        self._heartbeat.stop()
        self._watch.clear()
        self._grabbed = False
        self.conn.ungrab_keyboard()

    def paste_window(self, send: Callable[[], None]) -> None:
        """Runs `send` (synthetic keys for the chat) with the keyboard released, then takes it back.
        The keys go through the server's input queue, so the grab returns a moment later."""
        if not self._grabbed:
            send()
            return
        self._paused = True
        self._release()
        self.conn.sync()
        try:
            send()
        finally:
            QTimer.singleShot(60, self._resume)

    def _resume(self) -> None:
        if not self._paused:
            return
        self._wanted = True
        self._grab_tries = 0
        self._try_grab()
        self._paused = False

    def _keys_down(self) -> bool:
        return False

    def watch_pointer(self, on: bool) -> None:
        self._watch_pointer = on
        if on and self.available:
            self._buttons = self.conn.pointer()[2] & BUTTONS_MASK
            self._active = 0
            self._pointer_timer.start()
        else:
            self._pointer_timer.stop()

    def _poll_pointer(self) -> None:
        x, y, mask = self.conn.pointer()
        if (x, y) != self._pointer_at:
            self._pointer_at = (x, y)
            self._last_input = time.monotonic()
        pressed = mask & BUTTONS_MASK & ~self._buttons
        self._buttons = mask & BUTTONS_MASK
        if pressed:
            self._click_at = time.monotonic()
            self._outside_check.start()
        self._check_active()

    def _check_active(self) -> None:
        """Another window took the focus (a chat that pops up): the emoji would be written there."""
        active = self.conn.active_window()
        if not active or active == self._active or active in {
                int(w.internalWinId() or 0) for w in QApplication.topLevelWidgets()}:
            return
        before, self._active = self._active, active
        if before and self._grabbed:
            log("another window took the focus")
            self.outside_click.emit()

    def _check_outside(self) -> None:
        if self._own_press >= self._click_at - 0.15:
            return
        pos = QCursor.pos()
        if not any(w.isVisible() and w.frameGeometry().contains(pos) for w in QApplication.topLevelWidgets()):
            log("click outside")
            self.outside_click.emit()

    # -- events ---------------------------------------------------------------------

    def _read_x(self) -> None:
        events = self.conn.events()
        for i, ev in enumerate(events):
            kind = ev[0] & 0x7f
            if kind not in (KEY_PRESS, KEY_RELEASE):
                continue
            code = ev[1]
            (stamp,) = struct.unpack_from("<I", ev, 4)
            if kind == KEY_RELEASE and i + 1 < len(events):
                nxt = events[i + 1]
                if nxt[0] & 0x7f == KEY_PRESS and nxt[1] == code and struct.unpack_from("<I", nxt, 4)[0] == stamp:
                    events[i + 1] = b"\0" * 32  # autorepeat: the server sends release + press together
                    if self._grabbed and code - 8 in self._down:
                        event = self._xkb.event(code - 8, True, autorepeat=True)
                        if event is not None:
                            self._send(event)
                    continue
            if self._grabbed:
                self._last_input = time.monotonic()
                if kind == KEY_PRESS and code - 8 in self._down:
                    event = self._xkb.event(code - 8, True, autorepeat=True)  # detectable autorepeat
                    if event is not None:
                        self._send(event)
                    continue
                self._key(code - 8, kind == KEY_PRESS)
            elif self._own_hotkey and code in self._hot_codes:
                (state,) = struct.unpack_from("<H", ev, 28)
                if kind == KEY_RELEASE:
                    self._hot_down = False
                elif not self._hot_down and state & ~(LOCK | MOD2) & 0xff == self._hot_mods:
                    self._hot_down = True
                    self.hotkey.emit()

    def eventFilter(self, obj: QObject, event: QEvent) -> bool:
        if event.type() in (QEvent.Type.MouseButtonPress, QEvent.Type.TouchBegin):
            self._own_press = time.monotonic()
        return False

    # -- safety -----------------------------------------------------------------------

    def _tick(self) -> None:
        super()._tick()
        if self._grabbed and time.monotonic() - self._last_input > IDLE_RELEASE_S:
            # A screen locker can't take the keyboard from us: the screen would stay unlocked.
            log("nobody at the keyboard: giving it back")
            self.outside_click.emit()

    def _watchdog(self) -> None:
        """If the UI hangs while holding the keyboard, give it back (runs in a thread, only while grabbed)."""
        while self.conn is not None:
            self._watch.wait()
            time.sleep(0.5)
            if self._grabbed and time.monotonic() - self._beat > WATCHDOG_S and self.conn is not None:
                self.conn.lib.xcb_ungrab_keyboard(self.conn.c, 0)
                self.conn.flush()
                self._grabbed = False
                self._watch.clear()

    def close(self) -> None:
        self._pointer_timer.stop()
        self._remap.stop()
        if self._map_conn is not None:
            self._map_notifier.setEnabled(False)
            self._map_conn.close()
            self._map_conn = None
        if self.conn is None:
            return
        if self._grabbed:
            self._release()
        if self._hot_codes:
            self._ungrab_hotkey()
        conn, self.conn = self.conn, None
        self._watch.set()  # let the watchdog see conn is gone
        conn.close()


class XTestKeyboard:
    """Synthetic keys through the XTEST extension (any X11 session, no permissions needed)."""

    def __init__(self, capture: X11Capture | None = None) -> None:
        self.capture = capture
        self._dpy = None
        self._xkb: X11Xkb | None = None
        try:
            x11 = _load(("X11", "libX11.so.6"))
            xtst = _load(("Xtst", "libXtst.so.6"))
            x11.XOpenDisplay.restype, x11.XOpenDisplay.argtypes = vp, [ctypes.c_char_p]
            x11.XFlush.argtypes = [vp]
            x11.XSync.argtypes = [vp, ctypes.c_int]
            xtst.XTestFakeKeyEvent.argtypes = [vp, ctypes.c_uint, ctypes.c_int, ctypes.c_ulong]
            x11.XKeysymToKeycode.restype, x11.XKeysymToKeycode.argtypes = ctypes.c_ubyte, [vp, ctypes.c_ulong]
            xtst.XTestQueryExtension.argtypes = [vp] + [ctypes.POINTER(ctypes.c_int)] * 4
            dpy = x11.XOpenDisplay(None)
            ints = [ctypes.c_int() for _i in range(4)]
            if dpy and xtst.XTestQueryExtension(dpy, *[ctypes.byref(i) for i in ints]):
                self._x11, self._xtst, self._dpy = x11, xtst, dpy
            log("XTest", "available" if self._dpy else "unavailable")
        except (OSError, AttributeError) as exc:
            log("XTest unavailable:", exc)

    @property
    def own(self) -> bool:
        return self._dpy is not None

    def available(self) -> bool:
        return self._dpy is not None

    def v_key(self) -> int | None:
        """The key the X server maps to V right now (any layout), as an evdev code."""
        if self._dpy is None:
            return None
        try:
            if self._xkb is None:
                self._xkb = X11Xkb(XConn())
            self._xkb.reset()  # Xlib keeps the keymap of when we started: it misses a new layout
            return self._xkb.keycode_for(0x76, self._xkb.group)
        except (OSError, AttributeError) as exc:
            log("no XKB keymap:", exc)
        code = self._x11.XKeysymToKeycode(self._dpy, 0x76)
        return code - 8 if code > 8 else None

    def combo(self, *codes: int) -> None:
        """evdev key codes, pressed in order and released in reverse. Raises OSError."""
        if self._dpy is None:
            raise OSError("XTest unavailable")

        def send() -> None:
            for code in codes:
                self._xtst.XTestFakeKeyEvent(self._dpy, code + 8, 1, 0)
            for code in reversed(codes):
                self._xtst.XTestFakeKeyEvent(self._dpy, code + 8, 0, 0)
            self._x11.XSync(self._dpy, 0)

        if self.capture is not None and self.capture.available:
            self.capture.paste_window(send)
        else:
            send()


class X11Desktop(Desktop):
    """Any X11 desktop that is not Plasma: the app does everything itself (x11.py)."""

    id = "x11"
    shortcut_kind = "hook"
    places_window = True
    focus_free = True

    def __init__(self) -> None:
        super().__init__()
        self._conn: XConn | None = None

    def _x(self) -> XConn | None:
        if self._conn is None:
            try:
                self._conn = XConn()
            except OSError as exc:
                log("X connection failed:", exc)
        return self._conn

    def make_capture(self, target):
        self.capture = X11Capture(target, hotkey=True)
        return self.capture

    def keyboard(self):
        return XTestKeyboard(self.capture if isinstance(self.capture, X11Capture) else None)

    def clipboard_without_focus(self, dc) -> bool:
        return True

    def get_shortcut(self) -> str:
        return ""

    def set_shortcut(self, sequence: str) -> list[str]:
        cap = self.capture
        self.conflict = cap.conflict if isinstance(cap, X11Capture) else ""
        return []

    def shortcut_conflict(self, sequence: str) -> str:
        cap = self.capture
        if not isinstance(cap, X11Capture) or not cap.available:
            return ""
        return "" if cap.is_free(sequence) else _("otro programa")

    def shortcut_help(self, sequence: str) -> str:
        return _("{key} ya lo usa otro programa (a menudo el propio escritorio). Elige otro atajo en Emojify "
                 "o libéralo en la configuración de teclado del sistema.").format(key=shortcut_text(sequence))

    def window_class(self) -> str:
        conn = self._x()
        return conn.active_window_class() if conn else ""

    def setup(self, first_run, cfg, exec_path, done) -> None:
        notes = []
        cap = self.capture
        if not (isinstance(cap, X11Capture) and cap.available):
            notes.append((_("Emojify: el atajo no funciona"),
                          _("Falta la biblioteca libxkbcommon-x11: instálala con el gestor de paquetes. Mientras tanto, "
                            "crea un atajo en la configuración de teclado del sistema que ejecute «emojify».")))
        elif not cap.shortcut_ok:
            notes.append((_("Emojify: {key} está ocupado").format(key=shortcut_text(cfg.general.shortcut)),
                          self.shortcut_help(cfg.general.shortcut)))
        done(notes)

    def diagnostics(self, app) -> list[tuple[str, bool, str]]:
        cap = app.capture
        grabbed = isinstance(cap, X11Capture) and cap.shortcut_ok
        return [
            (_("Atajo global"), grabbed, self.shortcut_help(app.cfg.general.shortcut)),
            (_("Captura del teclado"), bool(cap and cap.available), _("Falta libxkbcommon-x11 o el servidor X no la permite.")),
            (_("Pegado (teclado virtual)"), app.inserter.keyboard.available(),
             _("Falta la extensión XTEST (libXtst); los emojis se copiarán al portapapeles.")),
        ]

    def close(self) -> None:
        if self._conn is not None:
            self._conn.close()
            self._conn = None


def x11_available() -> bool:
    return bool(os.environ.get("DISPLAY"))
