"""Keyboard capture while the picker is open (Linux, evdev).

The picker works like an on-screen keyboard: it never takes the focus from the chat. While
it is open the physical keyboards are grabbed (EVIOCGRAB), so no key can reach the chat (a
fast second Enter can't send the message); the keys are translated with the user's layout
(xkbcommon, including dead keys) and posted to the search field as Qt events. The emoji
is pasted with our own virtual keyboard (or ydotool's), which is never grabbed.

Pointer devices are only read (not grabbed) to notice a click outside our windows: that
means the user wants to type in the chat, so the keyboard is handed back.

Needs read access to /dev/input (group `input`).
"""

from __future__ import annotations

import ctypes
import ctypes.util
import os
import subprocess
import threading
import time
from typing import Callable

from PySide6.QtCore import QCoreApplication, QEvent, QObject, QSocketNotifier, Qt, QTimer, Signal
from PySide6.QtDBus import QDBusConnection, QDBusMessage
from PySide6.QtGui import QKeyEvent, QKeySequence
from PySide6.QtWidgets import QApplication, QWidget

from . import inputdev as ev_
from .debug import log

WATCHDOG_S = 3.0  # the event loop froze this long while grabbed: give the keyboard back
TAP_MAX_S = 0.3  # touchpad touch shorter than this, without moving, is a tap (click)
MOD_KEYS = {29, 97, 42, 54, 56, 100, 125, 126, 58, 69}  # ctrl, shift, alt, meta, caps, num lock


def watch_own_presses(capture: QObject, on: bool) -> None:
    """`capture.eventFilter` sees every event of the app: in Python that doubles the time to open the settings,
    so it is only there while a click outside the picker matters."""
    app = QCoreApplication.instance()
    if app is not None:
        app.removeEventFilter(capture)
        if on:
            app.installEventFilter(capture)


class _RuleNames(ctypes.Structure):
    _fields_ = [(n, ctypes.c_char_p) for n in ("rules", "model", "layout", "variant", "options")]


def _kconfig(file: str, group: str, key: str) -> str:
    try:
        out = subprocess.run(["kreadconfig6", "--file", file, "--group", group, "--key", key],
                             capture_output=True, text=True, timeout=2)
        return out.stdout.strip()
    except (OSError, subprocess.TimeoutExpired):
        return ""


def _config_stamp(file: str) -> int:
    """Changes when Plasma's keyboard settings are saved (cheaper than running kreadconfig6 at every use)."""
    try:
        return os.stat(os.path.join(os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config"),
                                    file)).st_mtime_ns
    except OSError:
        return 0


def current_layout() -> int:
    """Index of the active keyboard layout (Plasma's layout switcher)."""
    msg = QDBusMessage.createMethodCall("org.kde.keyboard", "/Layouts", "org.kde.KeyboardLayouts", "getLayout")
    reply = QDBusConnection.sessionBus().call(msg, timeout=200)
    args = reply.arguments()
    return int(args[0]) if args else 0


class Xkb:
    """Translates evdev keycodes with the configured layouts (kxkbrc), dead keys included."""

    MODS = (("Shift", Qt.KeyboardModifier.ShiftModifier), ("Control", Qt.KeyboardModifier.ControlModifier),
            ("Mod1", Qt.KeyboardModifier.AltModifier), ("Mod4", Qt.KeyboardModifier.MetaModifier))
    KEYS = {
        0xff0d: Qt.Key.Key_Return, 0xff8d: Qt.Key.Key_Enter, 0xff1b: Qt.Key.Key_Escape, 0xff08: Qt.Key.Key_Backspace,
        0xff09: Qt.Key.Key_Tab, 0xfe20: Qt.Key.Key_Backtab, 0xff51: Qt.Key.Key_Left, 0xff52: Qt.Key.Key_Up,
        0xff53: Qt.Key.Key_Right, 0xff54: Qt.Key.Key_Down, 0xff55: Qt.Key.Key_PageUp, 0xff56: Qt.Key.Key_PageDown,
        0xff50: Qt.Key.Key_Home, 0xff57: Qt.Key.Key_End, 0xffff: Qt.Key.Key_Delete, 0x20: Qt.Key.Key_Space,
        0xffe1: Qt.Key.Key_Shift, 0xffe2: Qt.Key.Key_Shift, 0xffe3: Qt.Key.Key_Control, 0xffe4: Qt.Key.Key_Control,
        0xffe9: Qt.Key.Key_Alt, 0xffea: Qt.Key.Key_Alt, 0xffeb: Qt.Key.Key_Meta, 0xffec: Qt.Key.Key_Meta,
        0xfe03: Qt.Key.Key_AltGr, 0xffe7: Qt.Key.Key_Meta, 0xffe8: Qt.Key.Key_Meta,
        0xff95: Qt.Key.Key_Home, 0xff96: Qt.Key.Key_Left, 0xff97: Qt.Key.Key_Up, 0xff98: Qt.Key.Key_Right,
        0xff99: Qt.Key.Key_Down, 0xff9a: Qt.Key.Key_PageUp, 0xff9b: Qt.Key.Key_PageDown, 0xff9c: Qt.Key.Key_End,
        0xff9f: Qt.Key.Key_Delete,
    }
    COMPOSING, COMPOSED, CANCELLED = 1, 2, 3

    def __init__(self) -> None:
        lib = ctypes.CDLL(ctypes.util.find_library("xkbcommon") or "libxkbcommon.so.0")
        vp, u32 = ctypes.c_void_p, ctypes.c_uint32
        for fn, res, args in (
            ("xkb_context_new", vp, [ctypes.c_int]),
            ("xkb_keymap_new_from_names", vp, [vp, ctypes.POINTER(_RuleNames), ctypes.c_int]),
            ("xkb_keymap_mod_get_index", u32, [vp, ctypes.c_char_p]),
            ("xkb_keymap_unref", None, [vp]),
            ("xkb_state_new", vp, [vp]),
            ("xkb_state_unref", None, [vp]),
            ("xkb_state_update_key", ctypes.c_int, [vp, u32, ctypes.c_int]),
            ("xkb_state_update_mask", ctypes.c_int, [vp, u32, u32, u32, u32, u32, u32]),
            ("xkb_state_key_get_one_sym", u32, [vp, u32]),
            ("xkb_state_key_get_utf8", ctypes.c_int, [vp, u32, ctypes.c_char_p, ctypes.c_size_t]),
            ("xkb_state_mod_name_is_active", ctypes.c_int, [vp, ctypes.c_char_p, ctypes.c_int]),
            ("xkb_keymap_key_repeats", ctypes.c_int, [vp, u32]),
            ("xkb_compose_table_new_from_locale", vp, [vp, ctypes.c_char_p, ctypes.c_int]),
            ("xkb_compose_state_new", vp, [vp, ctypes.c_int]),
            ("xkb_compose_state_feed", ctypes.c_int, [vp, u32]),
            ("xkb_compose_state_get_status", ctypes.c_int, [vp]),
            ("xkb_compose_state_get_utf8", ctypes.c_int, [vp, ctypes.c_char_p, ctypes.c_size_t]),
            ("xkb_compose_state_get_one_sym", u32, [vp]),
            ("xkb_compose_state_reset", None, [vp]),
        ):
            f = getattr(lib, fn)
            f.restype, f.argtypes = res, args
        self.lib = lib
        self.ctx = lib.xkb_context_new(0)
        self.keymap = None
        self.state = None
        self._stamp = 0  # kxkbrc when the keymap was made
        locale = (os.environ.get("LC_ALL") or os.environ.get("LC_CTYPE") or os.environ.get("LANG") or "C").encode()
        table = lib.xkb_compose_table_new_from_locale(self.ctx, locale, 0)
        self.compose = lib.xkb_compose_state_new(table, 0) if table else None

    def reset(self, group: int = 0, caps: bool = False, num: bool = False) -> None:
        """Fresh state with no keys down, on layout `group`, with the lock keys as the LEDs show."""
        stamp = _config_stamp("kxkbrc")
        if self.keymap is None or stamp != self._stamp:  # the user may change the layouts at any time
            names = _RuleNames(b"evdev", (_kconfig("kxkbrc", "Layout", "Model") or "pc105").encode(),
                               _kconfig("kxkbrc", "Layout", "LayoutList").encode() or None,
                               _kconfig("kxkbrc", "Layout", "VariantList").encode() or None,
                               _kconfig("kxkbrc", "Layout", "Options").encode() or None)
            keymap = self.lib.xkb_keymap_new_from_names(self.ctx, ctypes.byref(names), 0)
            if not keymap:
                raise OSError("xkb keymap")
            if self.keymap:
                self.lib.xkb_keymap_unref(self.keymap)
            self.keymap, self._stamp = keymap, stamp
        if self.state:
            self.lib.xkb_state_unref(self.state)
        self.state = self.lib.xkb_state_new(self.keymap)
        locked = 0
        for on, name in ((caps, b"Lock"), (num, b"Mod2")):
            idx = self.lib.xkb_keymap_mod_get_index(self.keymap, name)
            if on and idx < 32:
                locked |= 1 << idx
        self.lib.xkb_state_update_mask(self.state, 0, 0, locked, 0, 0, group)
        if self.compose:
            self.lib.xkb_compose_state_reset(self.compose)

    def keycode_for(self, keysym: int, group: int = 0) -> int | None:
        """The evdev key that types `keysym` with no modifiers on layout `group`, else on any other layout
        (a Latin one, for shortcuts on a Cyrillic or Greek layout); None if no layout has it."""
        self.reset(group)
        groups = [group] + [g for g in range(4) if g != group]
        for g in groups:
            self.lib.xkb_state_update_mask(self.state, 0, 0, 0, 0, 0, g)
            for code in range(1, 248):
                if self.lib.xkb_state_key_get_one_sym(self.state, code + 8) == keysym:
                    return code
        return None

    def repeats(self, code: int) -> bool:
        return bool(self.lib.xkb_keymap_key_repeats(self.keymap, code + 8))

    def event(self, code: int, down: bool, autorepeat: bool = False) -> QKeyEvent | None:
        """Qt event for an evdev key; None while a dead key sequence is being composed."""
        kc = code + 8  # evdev -> xkb keycode
        sym = self.lib.xkb_state_key_get_one_sym(self.state, kc)
        buf = ctypes.create_string_buffer(64)
        self.lib.xkb_state_key_get_utf8(self.state, kc, buf, 64)
        text = buf.value.decode(errors="ignore")
        mods = Qt.KeyboardModifier.NoModifier
        for name, flag in self.MODS:
            if self.lib.xkb_state_mod_name_is_active(self.state, name.encode(), 8) > 0:  # XKB_STATE_MODS_EFFECTIVE
                mods |= flag
        if not autorepeat:
            self.lib.xkb_state_update_key(self.state, kc, 1 if down else 0)
        if down and self.compose and sym and not (mods & Qt.KeyboardModifier.ControlModifier):
            self.lib.xkb_compose_state_feed(self.compose, sym)
            status = self.lib.xkb_compose_state_get_status(self.compose)
            if status == self.COMPOSING:
                return None
            if status == self.CANCELLED:
                self.lib.xkb_compose_state_reset(self.compose)
                return None
            if status == self.COMPOSED:
                self.lib.xkb_compose_state_get_utf8(self.compose, buf, 64)
                text = buf.value.decode(errors="ignore")
                sym = self.lib.xkb_compose_state_get_one_sym(self.compose)
                self.lib.xkb_compose_state_reset(self.compose)
        key = self.KEYS.get(sym)
        if key is None:
            if len(text) == 1 and 0x20 < ord(text) < 0x7f:
                key = Qt.Key(ord(text.upper()))
            elif len(text) == 1 and text.isalpha():
                key = Qt.Key(ord(text.upper())) if ord(text.upper()) < 0x10000 else Qt.Key.Key_unknown
            else:
                key = Qt.Key.Key_unknown
        if not text.isprintable():
            text = ""
        etype = QKeyEvent.Type.KeyPress if down else QKeyEvent.Type.KeyRelease
        return QKeyEvent(etype, key, mods, text, autorepeat)


class _Touch:
    """Tap detection on one touchpad (libinput turns taps into clicks, the kernel doesn't)."""

    def __init__(self, dev: ev_.InputDevice) -> None:
        self.span = max(1, dev.abs_span(ev_.ABS_X) or 1000, dev.abs_span(ev_.ABS_Y) or 1000)
        self.start = 0.0
        self.origin: list[int | None] = [None, None]
        self.pos: list[int | None] = [None, None]
        self.moved = 0

    def event(self, ev) -> bool:
        """True when a tap just ended."""
        if ev.type == ev_.EV_ABS and ev.code in (ev_.ABS_X, ev_.ABS_Y):
            i = 0 if ev.code == ev_.ABS_X else 1
            if self.origin[i] is None:
                self.origin[i] = ev.value
            self.moved = max(self.moved, abs(ev.value - self.origin[i]))
        elif ev.type == ev_.EV_KEY and ev.code == ev_.BTN_TOUCH:
            if ev.value == 1:
                self.start, self.origin, self.moved = time.monotonic(), [None, None], 0
            elif ev.value == 0:
                return time.monotonic() - self.start < TAP_MAX_S and self.moved < self.span * 0.03
        return False


class KeyCapture(QObject):
    shortcut = Signal()  # the configured shortcut (e.g. Meta+.) was pressed while captured
    system_key = Signal()  # Meta+other key, Meta alone, Alt+Tab: the user is leaving the picker
    outside_click = Signal()  # a click that did not land on one of our windows
    grabbed_changed = Signal(bool)

    def __init__(self, target: Callable[[], QWidget]) -> None:
        super().__init__()
        self.target = target
        self.available = False
        self._keyboards: list = []
        self._pointers: list = []
        self._touch: dict[int, _Touch] = {}
        self._notifiers: dict[int, QSocketNotifier] = {}
        self._scanned = 0.0
        self._grabbed = False
        self._wanted = False  # start() called, waiting for the keys to be released
        self._watch_pointer = False
        self._down: set[int] = set()  # keys pressed while grabbed (posted to Qt)
        self._meta_alone = False
        self._combo = (Qt.Key.Key_Period, Qt.KeyboardModifier.MetaModifier)
        self._xkb: Xkb | None = None
        self._repeat_key = 0
        self._repeat_delay, self._repeat_rate = 600, 25
        self._repeat = QTimer(self, singleShot=True, timeout=self._do_repeat)
        self._beat = time.monotonic()
        self._heartbeat = QTimer(self, interval=250, timeout=self._tick)
        self._watch = threading.Event()  # set while grabbed: the watchdog sleeps on it otherwise
        self._outside_check = QTimer(self, singleShot=True, interval=40, timeout=self._check_outside)
        self._own_press = 0.0  # last mouse/touch press Qt delivered to one of our windows
        self._click_at = 0.0  # last press read from the pointer devices
        self._repeat_stamp = -1  # kcminputrc when _repeat_delay and _repeat_rate were read from it
        try:
            self._xkb = Xkb()
            self._xkb.reset()
            self._scan()
            self.available = bool(self._keyboards)
        except (OSError, AttributeError) as exc:
            log("keyboard capture unavailable:", exc)
        log("keyboard capture", "available" if self.available else "unavailable", [d.name for d in self._keyboards])
        if self.available:
            threading.Thread(target=self._watchdog, daemon=True).start()

    # -- devices ------------------------------------------------------------------

    def _scan(self) -> None:
        for n in self._notifiers.values():
            n.setEnabled(False)
            n.deleteLater()
        self._notifiers.clear()
        for d in self._keyboards + self._pointers:
            d.close()
        self._keyboards, self._pointers, self._touch = [], [], {}
        for path in ev_.list_devices():
            try:
                dev = ev_.InputDevice(path)
                keys, props = dev.keys(), dev.props()
            except OSError:
                continue
            if "ydotool" in dev.name.lower() or dev.name == ev_.VIRTUAL_KEYBOARD:
                dev.close()  # our own virtual keyboard must keep working while we hold the real ones
                continue
            elif ev_.KEY_ENTER in keys and ev_.KEY_A in keys:
                self._keyboards.append(dev)
            elif ev_.INPUT_PROP_DIRECT not in props and (ev_.BTN_LEFT in keys or ev_.BTN_TOUCH in keys):
                self._pointers.append(dev)
                if ev_.BTN_TOUCH in keys:
                    self._touch[dev.fd] = _Touch(dev)
            else:
                dev.close()
                continue
            n = QSocketNotifier(dev.fd, QSocketNotifier.Type.Read, self)
            n.activated.connect(lambda *_args, d=dev: self._read(d))
            n.setEnabled(False)
            self._notifiers[dev.fd] = n
        self._scanned = time.monotonic()

    def _drop(self, dev) -> None:
        """Unplugged, or a Bluetooth keyboard gone to sleep: its descriptor is always "ready" and would spin."""
        n = self._notifiers.pop(dev.fd, None)
        if n is not None:
            n.setEnabled(False)
            n.deleteLater()
        self._touch.pop(dev.fd, None)
        self._keyboards = [d for d in self._keyboards if d is not dev]
        self._pointers = [d for d in self._pointers if d is not dev]
        dev.close()
        self._repeat.stop()  # the key it was repeating will never be released
        self._scanned = -1e9  # look for it again when the picker opens
        if not self._keyboards:
            self.stop()

    def _enable(self, devices: list, on: bool) -> None:
        for d in devices:
            n = self._notifiers.get(d.fd)
            if n is not None:
                n.setEnabled(on)

    def _keys_down(self) -> bool:
        try:
            return any(d.pressed() for d in self._keyboards)
        except OSError:
            self._scan()
            return False

    # -- public -------------------------------------------------------------------

    @property
    def grabbed(self) -> bool:
        return self._grabbed

    def set_shortcut(self, shortcut: str) -> None:
        seq = QKeySequence(shortcut)
        if seq.count():
            combo = seq[0]
            self._combo = (combo.key(), combo.keyboardModifiers())

    def start(self) -> None:
        """Take the keyboard as soon as no key is held (the shortcut's keys are usually still
        down: grabbing them would leave the compositor thinking they never went up)."""
        if not self.available or self._grabbed:
            return
        if time.monotonic() - self._scanned > 30:
            self._scan()
            self.available = bool(self._keyboards)
            if not self.available:
                return
        self._wanted = True
        if self._keys_down():
            log("capture: waiting for the keys to be released")
            self._enable(self._keyboards, True)  # read (not grab) until they are released
            return
        self._grab()

    def stop(self) -> None:
        self._wanted = False
        if not self._grabbed:
            self._enable(self._keyboards, False)
            return
        self._repeat.stop()
        self._heartbeat.stop()
        self._watch.clear()
        for d in self._keyboards:
            try:
                d.ungrab()
            except OSError:
                pass
        self._grabbed = False
        self._enable(self._keyboards, False)
        for code in list(self._down):  # keep Qt's idea of the keys consistent
            self._post(code, False)
        self._down.clear()
        log("keyboard released")
        self.grabbed_changed.emit(False)

    def watch_pointer(self, on: bool) -> None:
        self._watch_pointer = on
        self._enable(self._pointers, on)
        watch_own_presses(self, on)

    # -- grab ---------------------------------------------------------------------

    def _read_repeat(self) -> None:
        """Plasma's key repeat, read again only when its settings are saved."""
        stamp = _config_stamp("kcminputrc")
        if stamp == self._repeat_stamp:
            return
        self._repeat_stamp = stamp
        delay = _kconfig("kcminputrc", "Keyboard", "RepeatDelay")
        rate = _kconfig("kcminputrc", "Keyboard", "RepeatRate")
        self._repeat_delay = int(delay) if delay.isdigit() else 600
        self._repeat_rate = max(1, int(float(rate))) if rate.replace(".", "", 1).isdigit() else 25
        self._no_repeat = _kconfig("kcminputrc", "Keyboard", "KeyRepeat") == "nothing"

    def _grab(self) -> None:
        grabbed = []
        try:
            for d in self._keyboards:
                d.grab()
                grabbed.append(d)
        except OSError as exc:
            log("grab failed:", exc)
            for d in grabbed:
                try:
                    d.ungrab()
                except OSError:
                    pass
            self._wanted = False
            return
        self._wanted = False
        self._grabbed = True
        self._down.clear()
        self._meta_alone = False
        leds = set()
        for d in self._keyboards:
            try:
                leds.update(d.leds())
            except OSError:
                pass
        try:
            group = current_layout()
        except Exception:
            group = 0
        self._xkb.reset(group, caps=ev_.LED_CAPSL in leds, num=ev_.LED_NUML in leds)
        self._read_repeat()
        self._enable(self._keyboards, True)
        self._beat = time.monotonic()
        self._heartbeat.start()
        self._watch.set()
        log("keyboard grabbed")
        self.grabbed_changed.emit(True)

    def _read(self, dev) -> None:
        try:
            events = dev.read()
        except (BlockingIOError, InterruptedError):
            return
        except OSError as exc:
            log("input device gone:", dev.name, exc)
            self._drop(dev)
            return
        if dev in self._pointers:
            self._pointer_events(dev, events)
            return
        for ev in events:
            if ev.type != ev_.EV_KEY or ev.value == 2:  # kernel autorepeat: we repeat with Plasma's rate
                continue
            if not self._grabbed:
                if self._wanted and not self._keys_down():
                    self._grab()
                continue
            self._key(ev.code, ev.value == 1)

    def _key(self, code: int, down: bool) -> None:
        if down:
            self._down.add(code)
        elif code not in self._down:
            return  # pressed before the grab
        else:
            self._down.discard(code)
        event = self._xkb.event(code, down)
        if event is None:
            return
        mods = event.modifiers()
        if down:
            key = event.key()
            if key == Qt.Key.Key_Meta:
                self._meta_alone = True
            else:
                self._meta_alone = False
            if (key, mods) == self._combo or (key == self._combo[0] and mods == self._combo[1]):
                self.shortcut.emit()
                return
            if key != Qt.Key.Key_Meta and (mods & Qt.KeyboardModifier.MetaModifier or
                                           (mods & Qt.KeyboardModifier.AltModifier and key in (Qt.Key.Key_Tab, Qt.Key.Key_F4))):
                self.system_key.emit()
                return
        elif event.key() == Qt.Key.Key_Meta and self._meta_alone:
            self.system_key.emit()  # Meta tapped alone: the launcher
            return
        self._send(event)
        self._repeat.stop()
        if down and code not in MOD_KEYS and not self._no_repeat and self._xkb.repeats(code):
            self._repeat_key = code
            self._repeat.start(self._repeat_delay)

    def _do_repeat(self) -> None:
        code = self._repeat_key
        if not self._grabbed or code not in self._down:
            return
        event = self._xkb.event(code, True, autorepeat=True)
        if event is not None:
            self._send(event)
        self._repeat.start(max(10, 1000 // self._repeat_rate))

    def _send(self, event: QKeyEvent) -> None:
        widget = self.target()
        if widget is not None:
            QCoreApplication.postEvent(widget, event)

    def _post(self, code: int, down: bool) -> None:
        event = self._xkb.event(code, down)
        if event is not None:
            self._send(event)

    # -- pointer --------------------------------------------------------------------

    def _pointer_events(self, dev, events) -> None:
        if not self._watch_pointer:
            return
        touch = self._touch.get(dev.fd)
        for ev in events:
            clicked = ev.type == ev_.EV_KEY and ev.value == 1 and ev.code in (ev_.BTN_LEFT, ev_.BTN_RIGHT, ev_.BTN_MIDDLE)
            if touch is not None and touch.event(ev):
                clicked = True
            if clicked:
                self._click_at = time.monotonic()
                self._outside_check.start()  # let Qt process the pointer events first

    def eventFilter(self, obj: QObject, event: QEvent) -> bool:
        if event.type() in (QEvent.Type.MouseButtonPress, QEvent.Type.TouchBegin):
            self._own_press = time.monotonic()
        return False

    def _check_outside(self) -> None:
        # A press on our own window counts as inside even if the pointer is gone by now: dragging the
        # picker hands the pointer to the compositor (Qt sees it leave) before this check runs.
        if self._own_press >= self._click_at - 0.15:
            return
        if not any(w.isVisible() and w.underMouse() for w in QApplication.topLevelWidgets()):
            log("click outside")
            self.outside_click.emit()

    def close(self) -> None:
        """At quit: give the keyboard back and close the devices."""
        if self.available:
            self.stop()
            self.watch_pointer(False)
        for d in self._keyboards + self._pointers:
            try:
                d.close()
            except OSError:
                pass
        self._keyboards, self._pointers = [], []

    # -- safety -----------------------------------------------------------------------

    def _tick(self) -> None:
        self._beat = time.monotonic()

    def _watchdog(self) -> None:
        """Runs in a thread: if the UI hangs while holding the keyboard, release it. Sleeps on an event
        while nothing is grabbed, so an idle Emojify never wakes up."""
        while True:
            self._watch.wait()
            time.sleep(0.5)
            if self._grabbed and time.monotonic() - self._beat > WATCHDOG_S:
                for d in list(self._keyboards):
                    try:
                        d.ungrab()
                    except OSError:
                        pass
                self._grabbed = False
                self._watch.clear()
