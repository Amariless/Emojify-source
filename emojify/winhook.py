"""Windows: global shortcut, keyboard capture and typing (low-level hooks and SendInput).

Same model as on Linux (keygrab.py): the picker never takes the focus (WS_EX_NOACTIVATE),
so the chat keeps it. A WH_KEYBOARD_LL hook, running in its own thread, sees every key
first: it takes the configured shortcut (Win+. included, ahead of the system emoji panel)
and, while the picker is open, swallows the keys and sends them to the search field instead.
Modifiers always go through, so the system never ends up with a stuck key. A WH_MOUSE_LL
hook notices clicks outside our windows, and the picker also closes if another window takes the
focus by itself (a dialog that pops up): the emoji would be written there. Emojis are typed
with SendInput (Unicode), so the clipboard is not touched.
"""

from __future__ import annotations

import ctypes
import os
import threading
from ctypes import wintypes

from PySide6.QtCore import QCoreApplication, QObject, Qt, QTimer, Signal, Slot
from PySide6.QtGui import QKeyEvent, QKeySequence
from PySide6.QtWidgets import QWidget

from .debug import log

user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

WH_KEYBOARD_LL, WH_MOUSE_LL = 13, 14
WM_KEYDOWN, WM_KEYUP, WM_SYSKEYDOWN, WM_SYSKEYUP = 0x100, 0x101, 0x104, 0x105
WM_LBUTTONDOWN, WM_RBUTTONDOWN, WM_MBUTTONDOWN = 0x201, 0x204, 0x207
WM_QUIT = 0x12
LLKHF_EXTENDED = 0x01
INPUT_KEYBOARD = 1
KEYEVENTF_KEYUP, KEYEVENTF_UNICODE = 0x2, 0x4
GA_ROOT = 2

VK_SHIFT, VK_CONTROL, VK_MENU, VK_CAPITAL = 0x10, 0x11, 0x12, 0x14
VK_LSHIFT, VK_RSHIFT, VK_LCONTROL, VK_RCONTROL, VK_LMENU, VK_RMENU = 0xA0, 0xA1, 0xA2, 0xA3, 0xA4, 0xA5
VK_LWIN, VK_RWIN = 0x5B, 0x5C
VK_MASK = 0xE8  # unassigned: tapped while Win is down so that releasing Win doesn't open Start
OWN_INPUT = 0x454D4A59  # dwExtraInfo of the input we send ourselves ("EMJY"); other injected input
# (on-screen keyboard, remote desktop, automation) counts as typing
MODIFIERS = {VK_SHIFT, VK_CONTROL, VK_MENU, VK_LSHIFT, VK_RSHIFT, VK_LCONTROL, VK_RCONTROL, VK_LMENU, VK_RMENU,
             VK_LWIN, VK_RWIN, VK_CAPITAL}

QT_KEYS = {
    0x0D: Qt.Key.Key_Return, 0x1B: Qt.Key.Key_Escape, 0x08: Qt.Key.Key_Backspace, 0x09: Qt.Key.Key_Tab,
    0x20: Qt.Key.Key_Space, 0x21: Qt.Key.Key_PageUp, 0x22: Qt.Key.Key_PageDown, 0x23: Qt.Key.Key_End,
    0x24: Qt.Key.Key_Home, 0x25: Qt.Key.Key_Left, 0x26: Qt.Key.Key_Up, 0x27: Qt.Key.Key_Right,
    0x28: Qt.Key.Key_Down, 0x2E: Qt.Key.Key_Delete, 0xBC: Qt.Key.Key_Comma, 0xBE: Qt.Key.Key_Period,
    0xA0: Qt.Key.Key_Shift, 0xA1: Qt.Key.Key_Shift, 0xA2: Qt.Key.Key_Control, 0xA3: Qt.Key.Key_Control,
    0xA4: Qt.Key.Key_Alt, 0xA5: Qt.Key.Key_AltGr, 0x5B: Qt.Key.Key_Meta, 0x5C: Qt.Key.Key_Meta,
}
QT_TO_VK = {Qt.Key.Key_Period: 0xBE, Qt.Key.Key_Comma: 0xBC, Qt.Key.Key_Space: 0x20, Qt.Key.Key_Semicolon: 0xBA,
            Qt.Key.Key_Minus: 0xBD, Qt.Key.Key_Plus: 0xBB, Qt.Key.Key_Slash: 0xBF}

LRESULT = ctypes.c_ssize_t
HOOKPROC = ctypes.WINFUNCTYPE(LRESULT, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM)


class KBDLLHOOKSTRUCT(ctypes.Structure):
    _fields_ = [("vkCode", wintypes.DWORD), ("scanCode", wintypes.DWORD), ("flags", wintypes.DWORD),
                ("time", wintypes.DWORD), ("dwExtraInfo", ctypes.c_size_t)]


class MSLLHOOKSTRUCT(ctypes.Structure):
    _fields_ = [("pt", wintypes.POINT), ("mouseData", wintypes.DWORD), ("flags", wintypes.DWORD),
                ("time", wintypes.DWORD), ("dwExtraInfo", ctypes.c_size_t)]


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [("wVk", wintypes.WORD), ("wScan", wintypes.WORD), ("dwFlags", wintypes.DWORD),
                ("time", wintypes.DWORD), ("dwExtraInfo", ctypes.c_size_t)]


class MOUSEINPUT(ctypes.Structure):
    _fields_ = [("dx", wintypes.LONG), ("dy", wintypes.LONG), ("mouseData", wintypes.DWORD),
                ("dwFlags", wintypes.DWORD), ("time", wintypes.DWORD), ("dwExtraInfo", ctypes.c_size_t)]


class _INPUTUNION(ctypes.Union):
    _fields_ = [("ki", KEYBDINPUT), ("mi", MOUSEINPUT)]


class INPUT(ctypes.Structure):
    _fields_ = [("type", wintypes.DWORD), ("u", _INPUTUNION)]


user32.SetWindowsHookExW.argtypes = [ctypes.c_int, HOOKPROC, wintypes.HINSTANCE, wintypes.DWORD]
user32.SetWindowsHookExW.restype = wintypes.HHOOK
user32.CallNextHookEx.argtypes = [wintypes.HHOOK, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM]
user32.CallNextHookEx.restype = LRESULT
user32.UnhookWindowsHookEx.argtypes = [wintypes.HHOOK]
user32.GetMessageW.argtypes = [ctypes.POINTER(wintypes.MSG), wintypes.HWND, wintypes.UINT, wintypes.UINT]
user32.PostThreadMessageW.argtypes = [wintypes.DWORD, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
user32.SendInput.argtypes = [wintypes.UINT, ctypes.POINTER(INPUT), ctypes.c_int]
user32.ToUnicodeEx.argtypes = [wintypes.UINT, wintypes.UINT, ctypes.POINTER(ctypes.c_ubyte * 256), wintypes.LPWSTR,
                               ctypes.c_int, wintypes.UINT, wintypes.HKL]
user32.GetKeyboardLayout.argtypes = [wintypes.DWORD]
user32.GetKeyboardLayout.restype = wintypes.HKL
user32.GetForegroundWindow.restype = wintypes.HWND
user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
user32.GetWindowThreadProcessId.restype = wintypes.DWORD
user32.WindowFromPoint.argtypes = [wintypes.POINT]
user32.WindowFromPoint.restype = wintypes.HWND
user32.GetAncestor.argtypes = [wintypes.HWND, wintypes.UINT]
user32.GetAncestor.restype = wintypes.HWND
user32.GetKeyState.argtypes = [ctypes.c_int]
user32.GetKeyState.restype = ctypes.c_short
kernel32.GetModuleHandleW.argtypes = [wintypes.LPCWSTR]
kernel32.GetModuleHandleW.restype = wintypes.HMODULE


def _send(events: list[tuple[int, int, int]]) -> None:
    """events: (vk, scan, flags)"""
    arr = (INPUT * len(events))()
    for i, (vk, scan, flags) in enumerate(events):
        arr[i].type = INPUT_KEYBOARD
        arr[i].u.ki = KEYBDINPUT(vk, scan, flags, 0, OWN_INPUT)
    user32.SendInput(len(events), arr, ctypes.sizeof(INPUT))


def type_text(text: str) -> None:
    """Type `text` into the focused window (as Unicode characters, any keyboard layout)."""
    units = text.encode("utf-16-le")
    events = []
    for i in range(0, len(units), 2):
        unit = units[i] | units[i + 1] << 8
        events.append((0, unit, KEYEVENTF_UNICODE))
        events.append((0, unit, KEYEVENTF_UNICODE | KEYEVENTF_KEYUP))
    if events:
        _send(events)


def foreground_is_ours() -> bool:
    pid = wintypes.DWORD()
    user32.GetWindowThreadProcessId(user32.GetForegroundWindow(), ctypes.byref(pid))
    return pid.value == os.getpid()


class WinCapture(QObject):
    """Counterpart of keygrab.KeyCapture on Windows, plus the global shortcut."""

    hotkey = Signal()  # the shortcut, while not capturing (open the picker / take the keyboard back)
    shortcut = Signal()  # the shortcut while capturing (close)
    system_key = Signal()  # Win+key or Alt+Tab while capturing: let the system have it and close
    outside_click = Signal()
    grabbed_changed = Signal(bool)
    _key = Signal(int, bool, bool, str, int, bool)  # vk, extended, down, text, modifiers, autorepeat

    def __init__(self, target) -> None:
        super().__init__()
        self.target = target
        self.available = True
        self._capturing = False
        self._watch = False
        self._active = 0  # the window that had the focus at the last look
        self._focus_timer = QTimer(self, interval=100, timeout=self.check_focus)
        self._vk, self._mods = 0xBE, frozenset({"win"})  # Win+.
        self._down: set[int] = set()  # non-modifier keys currently held
        self._passed: set[int] = set()  # their key-down went to the system: so must the key-up
        self._swallowed: set[int] = set()  # their key-down was ours: so is the key-up
        self._state = (ctypes.c_ubyte * 256)()
        self._key.connect(self._post)
        self._ready = threading.Event()
        self._thread = threading.Thread(target=self._run, name="emojify-hooks", daemon=True)
        self._thread.start()
        self._ready.wait(2)

    # -- public (same interface as KeyCapture) ---------------------------------------

    @property
    def grabbed(self) -> bool:
        return self._capturing

    def set_shortcut(self, shortcut: str) -> None:
        seq = QKeySequence(shortcut)
        if not seq.count():
            return
        combo = seq[0]
        key, mods = combo.key(), combo.keyboardModifiers()
        if Qt.Key.Key_A <= key <= Qt.Key.Key_Z or Qt.Key.Key_0 <= key <= Qt.Key.Key_9:
            vk = int(key)
        elif Qt.Key.Key_F1 <= key <= Qt.Key.Key_F24:
            vk = 0x70 + int(key) - int(Qt.Key.Key_F1)
        else:
            vk = QT_TO_VK.get(key, 0xBE)
        names = set()
        for flag, name in ((Qt.KeyboardModifier.MetaModifier, "win"), (Qt.KeyboardModifier.ControlModifier, "ctrl"),
                           (Qt.KeyboardModifier.AltModifier, "alt"), (Qt.KeyboardModifier.ShiftModifier, "shift")):
            if mods & flag:
                names.add(name)
        self._vk, self._mods = vk, frozenset(names)

    def start(self) -> None:
        if not self._capturing:
            self._active = user32.GetForegroundWindow() or 0
            self._capturing = True
            self.grabbed_changed.emit(True)

    def stop(self) -> None:
        if self._capturing:
            self._capturing = False
            self.grabbed_changed.emit(False)

    def watch_pointer(self, on: bool) -> None:
        self._watch = on
        if on:
            self._focus_timer.start()
        else:
            self._focus_timer.stop()

    def check_focus(self) -> bool:
        """False if another window has taken the focus since the picker took the keyboard. Also called right
        before typing: SendInput writes in whatever window has the focus."""
        active = user32.GetForegroundWindow() or 0  # none while Windows moves the focus
        if not active or active == self._active or foreground_is_ours():
            return True
        before, self._active = self._active, active
        if before and self._capturing:
            log("another window took the focus")
            self.outside_click.emit()
            return False
        return True

    # -- hook thread --------------------------------------------------------------------

    def _run(self) -> None:
        self._tid = kernel32.GetCurrentThreadId()
        self._kproc = HOOKPROC(self._keyboard)
        self._mproc = HOOKPROC(self._mouse)
        module = kernel32.GetModuleHandleW(None)
        kh = user32.SetWindowsHookExW(WH_KEYBOARD_LL, self._kproc, module, 0)
        mh = user32.SetWindowsHookExW(WH_MOUSE_LL, self._mproc, module, 0)
        if not kh:
            log("keyboard hook failed", ctypes.get_last_error())
            self.available = False
        log("hooks installed", bool(kh), bool(mh))
        self._ready.set()
        msg = wintypes.MSG()
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            pass
        for h in (kh, mh):
            if h:
                user32.UnhookWindowsHookEx(h)

    def _held(self, *vks: int) -> bool:
        return any(self._state[vk] & 0x80 for vk in vks)

    def _mods_now(self) -> frozenset[str]:
        names = set()
        if self._held(VK_LWIN, VK_RWIN):
            names.add("win")
        if self._held(VK_LCONTROL, VK_RCONTROL) and not self._held(VK_RMENU):
            names.add("ctrl")
        if self._held(VK_LMENU):
            names.add("alt")
        if self._held(VK_LSHIFT, VK_RSHIFT):
            names.add("shift")
        return frozenset(names)

    def _keyboard(self, code: int, wparam: int, lparam: int) -> int:
        try:
            if code == 0:
                k = KBDLLHOOKSTRUCT.from_address(lparam)
                if k.dwExtraInfo != OWN_INPUT and self._handle(k, wparam in (WM_KEYDOWN, WM_SYSKEYDOWN)):
                    return 1
        except Exception as exc:  # never let an exception break the system's keyboard
            log("keyboard hook error", exc)
        return user32.CallNextHookEx(None, code, wparam, lparam)

    def _handle(self, k: KBDLLHOOKSTRUCT, down: bool) -> bool:
        """True = swallow the key."""
        vk = k.vkCode
        if vk in MODIFIERS:
            self._state[vk] = 0x80 if down else 0
            for generic, pair in ((VK_SHIFT, (VK_LSHIFT, VK_RSHIFT)), (VK_CONTROL, (VK_LCONTROL, VK_RCONTROL)),
                                  (VK_MENU, (VK_LMENU, VK_RMENU))):
                self._state[generic] = 0x80 if self._held(*pair) else 0
            if self._capturing and vk in (VK_LSHIFT, VK_RSHIFT, VK_LCONTROL, VK_RCONTROL):
                self._key.emit(vk, False, down, "", self._qt_mods().value, False)
            return False  # modifiers always reach the system: nothing can get stuck
        if not down:
            self._down.discard(vk)
            if vk in self._passed:
                self._passed.discard(vk)
                return False
            if vk in self._swallowed:
                self._swallowed.discard(vk)
                if self._capturing:
                    self._key.emit(vk, bool(k.flags & LLKHF_EXTENDED), False, "", self._qt_mods().value, False)
                return True
            return False
        repeat = vk in self._down
        self._down.add(vk)
        if not repeat and vk == self._vk and self._mods_now() == self._mods:
            self._swallowed.add(vk)
            if self._held(VK_LWIN, VK_RWIN):
                _send([(VK_MASK, 0, 0), (VK_MASK, 0, KEYEVENTF_KEYUP)])  # Win released later: no Start menu
            (self.shortcut if self._capturing else self.hotkey).emit()
            return True
        if not self._capturing or vk in self._passed:
            if not repeat:
                self._passed.add(vk)
            return False
        if self._held(VK_LWIN, VK_RWIN) or (self._held(VK_LMENU) and not self._held(VK_RMENU)):
            self._passed.add(vk)  # Alt+Tab, Win+D…: the system's; the picker steps aside
            self.system_key.emit()
            return False
        self._swallowed.add(vk)
        self._key.emit(vk, bool(k.flags & LLKHF_EXTENDED), True, self._text(vk, k.scanCode), self._qt_mods().value,
                       repeat)
        return True

    def _text(self, vk: int, scan: int) -> str:
        if self._held(VK_LCONTROL, VK_RCONTROL) and not self._held(VK_RMENU):
            return ""  # Ctrl+letter: a shortcut, not text
        self._state[VK_CAPITAL] = user32.GetKeyState(VK_CAPITAL) & 1
        thread = user32.GetWindowThreadProcessId(user32.GetForegroundWindow(), None)
        buf = ctypes.create_unicode_buffer(8)
        n = user32.ToUnicodeEx(vk, scan, ctypes.byref(self._state), buf, 8, 0, user32.GetKeyboardLayout(thread))
        return buf.value[:n] if n > 0 else ""  # n < 0: dead key, composed with the next one

    def _qt_mods(self) -> Qt.KeyboardModifier:
        mods = Qt.KeyboardModifier.NoModifier
        names = self._mods_now()
        for name, flag in (("shift", Qt.KeyboardModifier.ShiftModifier), ("ctrl", Qt.KeyboardModifier.ControlModifier),
                           ("alt", Qt.KeyboardModifier.AltModifier), ("win", Qt.KeyboardModifier.MetaModifier)):
            if name in names:
                mods |= flag
        return mods

    def _mouse(self, code: int, wparam: int, lparam: int) -> int:
        try:
            if code == 0 and self._watch and wparam in (WM_LBUTTONDOWN, WM_RBUTTONDOWN, WM_MBUTTONDOWN):
                m = MSLLHOOKSTRUCT.from_address(lparam)
                root = user32.GetAncestor(user32.WindowFromPoint(m.pt), GA_ROOT)
                pid = wintypes.DWORD()
                user32.GetWindowThreadProcessId(root, ctypes.byref(pid))
                if pid.value != os.getpid():
                    self.outside_click.emit()
        except Exception as exc:
            log("mouse hook error", exc)
        return user32.CallNextHookEx(None, code, wparam, lparam)

    # -- Qt thread ------------------------------------------------------------------------

    @Slot(int, bool, bool, str, int, bool)
    def _post(self, vk: int, extended: bool, down: bool, text: str, mods: int, repeat: bool) -> None:
        widget: QWidget | None = self.target()
        if widget is None:
            return
        modifiers = Qt.KeyboardModifier(mods)
        key = QT_KEYS.get(vk)
        if key == Qt.Key.Key_Return and extended:
            key = Qt.Key.Key_Enter
        elif key == Qt.Key.Key_Tab and modifiers & Qt.KeyboardModifier.ShiftModifier:
            key = Qt.Key.Key_Backtab
        if key is None:
            if 0x30 <= vk <= 0x39 or 0x41 <= vk <= 0x5A:
                key = Qt.Key(vk)
            elif len(text) == 1 and 0x20 < ord(text) < 0x7f:
                key = Qt.Key(ord(text.upper()))
            else:
                key = Qt.Key.Key_unknown
        etype = QKeyEvent.Type.KeyPress if down else QKeyEvent.Type.KeyRelease
        QCoreApplication.postEvent(widget, QKeyEvent(etype, key, modifiers, text if text.isprintable() else "", repeat))

    def close(self) -> None:
        user32.PostThreadMessageW(self._tid, WM_QUIT, 0, 0)


class WinInserter(QObject):
    """Counterpart of insert.Inserter: types the emoji into the focused window."""

    finished = Signal(bool, str)
    batch_done = Signal()
    need_target_focus = Signal()
    keyboard = None  # SendInput types directly: no virtual keyboard to look for

    def __init__(self, cfg) -> None:
        super().__init__()
        self.cfg = cfg
        self.busy = False

    def snapshot(self) -> None:
        pass

    def insert(self, text: str, target_class: str = "", focused: bool = True) -> None:
        from PySide6.QtGui import QGuiApplication

        if self.cfg.insertion.method == "clipboard" or self.cfg.insertion.keep_in_clipboard:
            QGuiApplication.clipboard().setText(text)
        if self.cfg.insertion.method != "clipboard":
            type_text(text)
        log("typed", text)
        self.finished.emit(True, "")
