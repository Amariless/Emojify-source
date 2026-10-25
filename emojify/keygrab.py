"""Short exclusive keyboard grab used while the chat window holds the focus to paste.

In "stay open" mode the target window has the keyboard focus for a few tens of
milliseconds per emoji. Keys pressed in that instant (another Enter, an arrow) would
reach the chat and could send the message. While the grab is active the physical
keyboards are read directly (evdev EVIOCGRAB); afterwards the captured keys are
translated with the user's layout (xkbcommon) and replayed into the picker as Qt events.

Optional: without python-evdev or without read access to /dev/input (group `input`),
`available` is False and insertion works as before.
"""

from __future__ import annotations

import ctypes
import ctypes.util
import subprocess
import time
from typing import Callable

from PySide6.QtCore import QCoreApplication, QObject, QSocketNotifier, Qt, QTimer
from PySide6.QtGui import QKeyEvent
from PySide6.QtWidgets import QWidget

from .debug import log

try:
    import evdev
    from evdev import ecodes
except ImportError:  # pragma: no cover - optional dependency
    evdev = None
    ecodes = None

MAX_GRAB_MS = 800  # never hold the keyboard longer than this
WAIT_KEYS_UP_MS = 400  # keys held when the grab is requested: wait this long for them to be released


class _RuleNames(ctypes.Structure):
    _fields_ = [(n, ctypes.c_char_p) for n in ("rules", "model", "layout", "variant", "options")]


class Xkb:
    """Translates evdev keycodes with the configured layout (kxkbrc)."""

    MODS = (("Shift", Qt.KeyboardModifier.ShiftModifier), ("Control", Qt.KeyboardModifier.ControlModifier),
            ("Mod1", Qt.KeyboardModifier.AltModifier), ("Mod4", Qt.KeyboardModifier.MetaModifier))
    KEYS = {
        0xff0d: Qt.Key.Key_Return, 0xff8d: Qt.Key.Key_Enter, 0xff1b: Qt.Key.Key_Escape, 0xff08: Qt.Key.Key_Backspace,
        0xff09: Qt.Key.Key_Tab, 0xfe20: Qt.Key.Key_Backtab, 0xff51: Qt.Key.Key_Left, 0xff52: Qt.Key.Key_Up,
        0xff53: Qt.Key.Key_Right, 0xff54: Qt.Key.Key_Down, 0xff55: Qt.Key.Key_PageUp, 0xff56: Qt.Key.Key_PageDown,
        0xff50: Qt.Key.Key_Home, 0xff57: Qt.Key.Key_End, 0xffff: Qt.Key.Key_Delete, 0x20: Qt.Key.Key_Space,
        0xffe1: Qt.Key.Key_Shift, 0xffe2: Qt.Key.Key_Shift, 0xffe3: Qt.Key.Key_Control, 0xffe4: Qt.Key.Key_Control,
        0xffe9: Qt.Key.Key_Alt, 0xffea: Qt.Key.Key_Alt, 0xffeb: Qt.Key.Key_Meta, 0xffec: Qt.Key.Key_Meta,
        0xfe03: Qt.Key.Key_AltGr,
    }

    def __init__(self) -> None:
        name = ctypes.util.find_library("xkbcommon") or "libxkbcommon.so.0"
        lib = ctypes.CDLL(name)
        lib.xkb_context_new.restype = ctypes.c_void_p
        lib.xkb_keymap_new_from_names.restype = ctypes.c_void_p
        lib.xkb_keymap_new_from_names.argtypes = [ctypes.c_void_p, ctypes.POINTER(_RuleNames), ctypes.c_int]
        lib.xkb_state_new.restype = ctypes.c_void_p
        lib.xkb_state_new.argtypes = [ctypes.c_void_p]
        lib.xkb_state_unref.argtypes = [ctypes.c_void_p]
        lib.xkb_state_update_key.argtypes = [ctypes.c_void_p, ctypes.c_uint32, ctypes.c_int]
        lib.xkb_state_key_get_one_sym.restype = ctypes.c_uint32
        lib.xkb_state_key_get_one_sym.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
        lib.xkb_state_key_get_utf8.argtypes = [ctypes.c_void_p, ctypes.c_uint32, ctypes.c_char_p, ctypes.c_size_t]
        lib.xkb_state_mod_name_is_active.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_int]
        self.lib = lib
        self.ctx = lib.xkb_context_new(0)
        self.keymap = None
        self.state = None

    @staticmethod
    def _kxkb(key: str) -> str:
        try:
            out = subprocess.run(["kreadconfig6", "--file", "kxkbrc", "--group", "Layout", "--key", key],
                                 capture_output=True, text=True, timeout=2)
            return out.stdout.strip()
        except (OSError, subprocess.TimeoutExpired):
            return ""

    def reset(self) -> None:
        """Fresh state with no keys down, using the first configured layout."""
        if self.keymap is None:
            layout = (self._kxkb("LayoutList").split(",") or [""])[0]
            variant = (self._kxkb("VariantList").split(",") or [""])[0]
            names = _RuleNames(b"evdev", (self._kxkb("Model") or "pc105").encode(), layout.encode() or None,
                               variant.encode() or None, self._kxkb("Options").encode() or None)
            self.keymap = self.lib.xkb_keymap_new_from_names(self.ctx, ctypes.byref(names), 0)
        if self.state:
            self.lib.xkb_state_unref(self.state)
        self.state = self.lib.xkb_state_new(self.keymap)

    def event(self, code: int, down: bool) -> QKeyEvent:
        kc = code + 8  # evdev -> xkb keycode
        sym = self.lib.xkb_state_key_get_one_sym(self.state, kc)
        buf = ctypes.create_string_buffer(16)
        self.lib.xkb_state_key_get_utf8(self.state, kc, buf, 16)
        text = buf.value.decode(errors="ignore")
        mods = Qt.KeyboardModifier.NoModifier
        for name, flag in self.MODS:
            if self.lib.xkb_state_mod_name_is_active(self.state, name.encode(), 8) > 0:  # XKB_STATE_MODS_EFFECTIVE
                mods |= flag
        self.lib.xkb_state_update_key(self.state, kc, 1 if down else 0)
        key = self.KEYS.get(sym)
        if key is None:
            key = Qt.Key(ord(text.upper())) if len(text) == 1 and text.isascii() and text.isalnum() else Qt.Key.Key_unknown
        if not text.isprintable():
            text = ""
        etype = QKeyEvent.Type.KeyPress if down else QKeyEvent.Type.KeyRelease
        return QKeyEvent(etype, key, mods, text)


class KeyGrab(QObject):
    def __init__(self, target: Callable[[], QWidget]) -> None:
        super().__init__()
        self.target = target
        self._devices: list = []
        self._notifiers: list[QSocketNotifier] = []
        self._scanned = 0.0
        self._grabbed = False
        self._buffer: list[tuple[int, int]] = []
        self._held: set[int] = set()  # pressed during the grab and not released yet
        self._xkb: Xkb | None = None
        self._safety = QTimer(self, singleShot=True, interval=MAX_GRAB_MS, timeout=self.release)
        self.available = False
        if evdev is not None:
            try:
                self._xkb = Xkb()
                self._scan()
                self.available = bool(self._devices)
            except (OSError, AttributeError) as exc:
                log("keygrab unavailable", exc)
        log("keygrab", "available" if self.available else "unavailable", [d.name for d in self._devices])

    def _scan(self) -> None:
        for n in self._notifiers:
            n.setEnabled(False)
        self._notifiers.clear()
        for d in self._devices:
            d.close()
        self._devices = []
        for path in evdev.list_devices():
            try:
                dev = evdev.InputDevice(path)
            except OSError:
                continue
            keys = dev.capabilities().get(ecodes.EV_KEY, [])
            if ecodes.KEY_ENTER in keys and ecodes.KEY_A in keys and "ydotool" not in dev.name.lower():
                self._devices.append(dev)
                n = QSocketNotifier(dev.fd, QSocketNotifier.Type.Read, self)
                n.activated.connect(lambda *_args, d=dev: self._read(d))
                n.setEnabled(False)
                self._notifiers.append(n)
            else:
                dev.close()
        self._scanned = time.monotonic()

    @property
    def grabbed(self) -> bool:
        return self._grabbed

    def _keys_down(self) -> bool:
        try:
            return any(d.active_keys() for d in self._devices)
        except OSError:
            self._scan()
            return False

    def acquire(self, ready: Callable[[], None]) -> None:
        """Grab the keyboards (waiting briefly if keys are still held), then call `ready`."""
        if not self.available or self._grabbed:
            ready()
            return
        if time.monotonic() - self._scanned > 30:
            self._scan()
        start = time.monotonic()

        def attempt() -> None:
            if self._keys_down() and (time.monotonic() - start) * 1000 < WAIT_KEYS_UP_MS:
                QTimer.singleShot(8, attempt)
                return
            if not self._keys_down():
                self._grab()
            ready()

        attempt()

    def _grab(self) -> None:
        grabbed = []
        try:
            for d in self._devices:
                d.grab()
                grabbed.append(d)
        except OSError as exc:
            log("grab failed", exc)
            for d in grabbed:
                try:
                    d.ungrab()
                except OSError:
                    pass
            return
        self._grabbed = True
        self._buffer.clear()
        self._xkb.reset()
        for n in self._notifiers:
            n.setEnabled(True)
        self._safety.start()
        log("keyboard grabbed")

    def _read(self, dev) -> None:
        try:
            for ev in dev.read():
                if ev.type != ecodes.EV_KEY or ev.value == 2:
                    continue
                if self._grabbed:
                    self._buffer.append((ev.code, ev.value))
                elif ev.code in self._held and ev.value == 0:
                    # Released after the grab ended: the compositor never saw the press, so we finish it.
                    self._held.discard(ev.code)
                    self._post(ev.code, False)
        except (OSError, BlockingIOError):
            pass
        if not self._grabbed and not self._held:
            for n in self._notifiers:
                n.setEnabled(False)

    def _post(self, code: int, down: bool) -> None:
        widget = self.target()
        if widget is not None:
            QCoreApplication.postEvent(widget, self._xkb.event(code, down))

    def release(self) -> None:
        """Give the keyboards back and replay what was typed meanwhile into the picker."""
        if not self._grabbed:
            return
        self._safety.stop()
        for d in self._devices:
            try:
                for ev in d.read():  # drain what arrived just now
                    if ev.type == ecodes.EV_KEY and ev.value != 2:
                        self._buffer.append((ev.code, ev.value))
            except (OSError, BlockingIOError):
                pass
            try:
                d.ungrab()
            except OSError:
                pass
        self._grabbed = False
        down: set[int] = set()
        for code, value in self._buffer:
            self._post(code, value == 1)
            (down.add if value == 1 else down.discard)(code)
        self._held = down
        log("keyboard released; replayed", len(self._buffer), "events; still held", sorted(down))
        self._buffer.clear()
        if not self._held:
            for n in self._notifiers:
                n.setEnabled(False)
