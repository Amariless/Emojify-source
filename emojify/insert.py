"""Inserting text into the window that has the keyboard (Linux).

KDE Wayland has no API to type arbitrary Unicode into another app, so we:
1. remember the user's clipboard and put the emoji there (tagged so Klipper keeps it
   out of the history), through data-control, which works without the focus,
2. if the picker had the focus, give it back to the chat (normally it never takes it:
   see keygrab.py),
3. send Ctrl+V (Ctrl+Shift+V in terminals) through our own uinput keyboard (or ydotoold's,
   if /dev/uinput is closed to us),
4. once the target has actually read the clipboard, restore the previous
   clipboard content (or keep the emoji, if configured).
Emojis chosen while a paste is in flight are pasted together right after it.
If something fails the emoji stays on the clipboard and the user is notified.
Without data-control, Qt's clipboard is used (it needs the picker to have the focus).
"""

from __future__ import annotations

import fcntl
import os
import socket
import struct
from functools import partial
from pathlib import Path
from typing import Callable

from PySide6.QtCore import QByteArray, QMimeData, QObject, QTimer, Signal
from PySide6.QtGui import QGuiApplication

from .config import Config
from .debug import log
from .i18n import _
from .inputdev import VIRTUAL_KEYBOARD
from .paths import runtime_dir
from .wlclip import DataControl

KLIPPER_HINT = "x-kde-passwordManagerHint"
TEXT_FORMATS = ("text/plain;charset=utf-8", "text/plain", "UTF8_STRING", "STRING", "TEXT")

EV_SYN, EV_KEY = 0, 1
KEY_LEFTCTRL, KEY_LEFTSHIFT, KEY_V = 29, 42, 47
XK_V = 0x76  # the keysym of a lowercase v
_EVENT = struct.Struct("llHHi")  # struct input_event on 64-bit Linux


class Ydotool:
    """Minimal client for ydotoold's datagram socket (sends raw input_event structs)."""

    def __init__(self) -> None:
        self._sock: socket.socket | None = None

    @staticmethod
    def socket_path() -> Path:
        env = os.environ.get("YDOTOOL_SOCKET")
        if env:
            return Path(env)
        for candidate in (runtime_dir() / ".ydotool_socket", Path("/tmp/.ydotool_socket")):
            if candidate.exists():
                return candidate
        return runtime_dir() / ".ydotool_socket"

    def _connect(self) -> socket.socket:
        if self._sock is None:
            sock = socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM)
            sock.connect(str(self.socket_path()))
            self._sock = sock
        return self._sock

    def available(self) -> bool:
        try:
            self._connect()
            return True
        except OSError:
            self._sock = None
            return False

    def _emit(self, sock: socket.socket, code: int, value: int) -> None:
        sock.send(_EVENT.pack(0, 0, EV_KEY, code, value))
        sock.send(_EVENT.pack(0, 0, EV_SYN, 0, 0))

    def combo(self, *codes: int) -> None:
        """Press the keys in order and release them in reverse. Raises OSError."""
        try:
            sock = self._connect()
            for code in codes:
                self._emit(sock, code, 1)
            for code in reversed(codes):
                self._emit(sock, code, 0)
        except OSError:
            self._sock = None
            raise


def _uinput_ioc(direction: int, nr: int, size: int) -> int:
    return (direction << 30) | (size << 16) | (ord("U") << 8) | nr


UI_SET_EVBIT, UI_SET_KEYBIT = _uinput_ioc(1, 100, 4), _uinput_ioc(1, 101, 4)
UI_DEV_SETUP, UI_DEV_CREATE = _uinput_ioc(1, 3, 92), _uinput_ioc(0, 1, 0)
BUS_VIRTUAL = 0x06


class Keyboard:
    """Our own virtual keyboard (uinput), created once and kept, so a new device never has to
    be noticed by the compositor right before a paste. Falls back to ydotoold's socket."""

    def __init__(self) -> None:
        self._fd: int | None = None
        self.ydotool = Ydotool()
        self._xkb = None
        self._open()

    def v_key(self) -> int | None:
        """The key KWin turns into V with the active Plasma layout (kxkbrc); None outside Plasma."""
        if "KDE" not in os.environ.get("XDG_CURRENT_DESKTOP", "").upper():
            return None
        from .keygrab import Xkb, current_layout

        if self._xkb is None:
            self._xkb = Xkb()
        return self._xkb.keycode_for(XK_V, current_layout())

    def _open(self) -> bool:
        if self._fd is not None:
            return True
        try:
            fd = os.open("/dev/uinput", os.O_WRONLY | os.O_NONBLOCK | os.O_CLOEXEC)
        except OSError as exc:
            log("uinput unavailable:", exc)
            return False
        try:
            fcntl.ioctl(fd, UI_SET_EVBIT, EV_KEY)
            for code in range(1, 249):  # a full keyboard, so libinput and KWin treat it as one
                fcntl.ioctl(fd, UI_SET_KEYBIT, code)
            setup = struct.pack("HHHH80sI", BUS_VIRTUAL, 0x454D, 0x4A59, 1, VIRTUAL_KEYBOARD.encode(), 0)
            fcntl.ioctl(fd, UI_DEV_SETUP, setup)
            fcntl.ioctl(fd, UI_DEV_CREATE)
        except OSError as exc:
            log("uinput setup failed:", exc)
            os.close(fd)
            return False
        self._fd = fd
        log("virtual keyboard created")
        return True

    @property
    def own(self) -> bool:
        return self._fd is not None

    def available(self) -> bool:
        return self._open() or self.ydotool.available()

    def combo(self, *codes: int) -> None:
        """Press the keys in order and release them in reverse. Raises OSError."""
        if not self._open():
            self.ydotool.combo(*codes)
            return
        events = [(code, 1) for code in codes] + [(code, 0) for code in reversed(codes)]
        os.write(self._fd, b"".join(_EVENT.pack(0, 0, EV_KEY, code, value) + _EVENT.pack(0, 0, EV_SYN, 0, 0)
                                    for code, value in events))


class _EmojiMime(QMimeData):
    """Clipboard payload that reports when another app reads it."""

    def __init__(self, text: str, on_read: Callable[[], None], secret: bool) -> None:
        super().__init__()
        self._data = text.encode()
        self._on_read = on_read
        self._formats = list(TEXT_FORMATS) + ([KLIPPER_HINT] if secret else [])

    def formats(self) -> list[str]:
        return self._formats

    def hasFormat(self, mimetype: str) -> bool:
        return mimetype in self._formats

    def retrieveData(self, mimetype: str, _type: object) -> QByteArray:
        if mimetype == KLIPPER_HINT:
            return QByteArray(b"secret")
        if mimetype in TEXT_FORMATS:
            self._on_read()
            return QByteArray(self._data)
        return QByteArray()


def _copy_mime(md: QMimeData | None) -> QMimeData | None:
    if md is None or not md.formats():
        return None
    copy = QMimeData()
    for fmt in md.formats():  # KLIPPER_HINT too: a password put back must stay out of the history
        copy.setData(fmt, md.data(fmt))
    return copy


class Inserter(QObject):
    """Inserts emojis one after another into the window that has the keyboard.

    `insert(focused=True)`: the target already has the keyboard (the picker never took it).
    `insert(focused=False)`: called while the picker has the focus; the caller then hides
    the picker or asks KWin to focus the target, and forwards KWin's activation report to
    `target_activated()`.
    """

    finished = Signal(bool, str)  # whole batch done: success, message for the user (empty on success)
    batch_done = Signal()  # last queued emoji was pasted (the picker can take the focus back)
    need_target_focus = Signal()  # the picker grabbed the focus mid-batch: give it back to the target

    ACTIVATION_TIMEOUT_MS = 300  # paste anyway if KWin never reports the new focus
    TERMINAL_MIN_DELAY_MS = 20  # Konsole ignores a paste that arrives together with the focus
    READ_TIMEOUT_MS = 1500  # target did not paste -> assume failure
    RESTORE_DELAY_MS = 150  # let the target finish reading before we swap the clipboard
    REFOCUS_DELAY_MS = 60  # the target must keep the focus until it finished pasting (Chromium needs ~10 ms)
    PASTE_GAP_MS = 40  # between two pastes into the same window (Chromium drops overlapping pastes)
    SETTLE_MS = 4  # clipboard managers read a new clipboard within a few ms (see DataControl.set)
    UNOBSERVED_READ_MS = 60  # time given to the target when a clipboard keeper serves the paste for us

    IDLE, WAIT_FOCUS, PASTING, RESTORE = range(4)

    def __init__(self, cfg: Config, picker_active: Callable[[], bool] = lambda: False,
                 clip: DataControl | None = None, keyboard=None, restore_ok: bool = True) -> None:
        """`keyboard`: the desktop's own virtual keyboard (XTest, Wayland virtual-keyboard), used when it
        works; otherwise our uinput keyboard (or ydotoold). `restore_ok`: the clipboard can be set without
        the focus (data-control, X11), so the user's clipboard can be put back after pasting."""
        super().__init__()
        self.cfg = cfg
        self.picker_active = picker_active
        self.dc = clip if clip is not None and clip.available else None
        # A keyboard with ensure() (the RemoteDesktop portal) becomes available once the user allows it.
        usable = keyboard is not None and (keyboard.available() or hasattr(keyboard, "ensure"))
        self.keyboard = keyboard if usable else Keyboard()
        self.restore_ok = restore_ok
        self._state = self.IDLE
        self._text = ""
        self._queue: list[str] = []
        self._saved: QMimeData | dict[str, bytes] | None = None
        self._copied = False  # _saved holds what the user copied in the picker, not a snapshot
        self._snapshotting = False
        self._snapshot_no = 0  # a snapshot that arrives with an older number is out of date
        self._offer_no = 0  # emojis put on the clipboard so far
        self._checking = 0  # reads of what another program put on the clipboard during a paste
        self._theirs = False  # the clipboard holds what the user copied elsewhere during the paste: leave it
        self._setting = False  # we are changing Qt's clipboard ourselves
        self._focused = False
        self._keys_sent = False
        self._taken = False
        self._terminal = False
        self._activation_timer = QTimer(self, singleShot=True, timeout=lambda: self._paste(None))
        self._read_timer = QTimer(self, singleShot=True, timeout=self._read_timeout)
        self._restore_timer = QTimer(self, singleShot=True, timeout=self._restore)
        if self.dc is not None:
            self.dc.selection_changed.connect(self._dc_changed)
        else:
            QGuiApplication.clipboard().dataChanged.connect(self._qt_changed)

    @property
    def busy(self) -> bool:
        """A paste is in flight (the target window has, or is getting, the focus)."""
        return self._state in (self.WAIT_FOCUS, self.PASTING)

    # -- clipboard ------------------------------------------------------------------

    def snapshot(self) -> None:
        """Remember the user's clipboard (in the background), to put it back after pasting."""
        if (self._state != self.IDLE or self._snapshotting or self._keep
                or self.cfg.insertion.method != "paste"):
            return
        self._copied = False  # a new snapshot: whatever is on the clipboard now is what goes back
        if self.dc is not None:
            self._snapshotting = True
            self._snapshot_no += 1
            self.dc.snapshot(lambda data, no=self._snapshot_no: self._got_snapshot(data, no))
        else:
            self._saved = _copy_mime(QGuiApplication.clipboard().mimeData())
            log("clipboard snapshot", len(self._saved.formats()) if self._saved else 0, "formats")

    def _got_snapshot(self, data: dict[str, bytes], no: int) -> None:
        if no != self._snapshot_no:
            return
        self._snapshotting = False
        if self._copied:
            return  # the user copied something meanwhile: that is what goes back
        self._saved = data
        log("clipboard snapshot", len(data), "formats")

    def _dc_changed(self) -> None:
        if not self.dc.own_selection:
            self._changed_by_others()

    def _qt_changed(self) -> None:
        # Wayland also reports our own changes, a moment later.
        if not self._setting and not QGuiApplication.clipboard().ownsClipboard():
            self._changed_by_others()

    def _changed_by_others(self) -> None:
        """Another program changed the clipboard: what the user copies last is what must stay there."""
        if self._state == self.IDLE:
            self._saved = None  # remembered when the picker opened; insert() reads the new content
            self._copied = False
            self._snapshotting = False
            self._snapshot_no += 1
            return
        self._checking += 1
        done = partial(self._got_others, self._text, self._offer_no)
        if self.dc is not None:
            self.dc.snapshot(done)
        else:
            self._on_taken()
            QTimer.singleShot(0, lambda: done(_copy_mime(QGuiApplication.clipboard().mimeData())))

    def _got_others(self, emoji: str, offer_no: int, data: QMimeData | dict[str, bytes] | None) -> None:
        self._checking -= 1
        if isinstance(data, dict):
            texts = [data[fmt] for fmt in TEXT_FORMATS if fmt in data]
        else:
            texts = [data.text().encode()] if data is not None and data.hasText() else []
        if not data or emoji.encode() in texts:
            return  # emptied, or a clipboard keeper that now serves our emoji: the user copied nothing
        log("the user copied something during the paste")
        self._saved = data
        self._copied = True
        self._theirs = offer_no == self._offer_no

    def _set_qt(self, md: QMimeData) -> None:
        self._setting = True
        try:
            QGuiApplication.clipboard().setMimeData(md)
        finally:
            self._setting = False

    def _offer(self, text: str) -> None:
        self._text = text
        self._offer_no += 1
        self._theirs = False
        self._keys_sent = False
        self._taken = False
        if self.dc is not None:
            raw = text.encode()
            data = {fmt: raw for fmt in TEXT_FORMATS}
            data[KLIPPER_HINT] = b"secret"
            if self.dc.set(data, self._on_send, settle_ms=self.SETTLE_MS, on_taken=self._on_taken):
                return
        self._set_qt(_EmojiMime(text, self._on_read, secret=True))

    def _on_send(self, mime: str) -> None:
        log("clipboard read:", mime, "after keys" if self._keys_sent else "before keys")
        if mime in TEXT_FORMATS:
            self._on_read()

    def _on_taken(self) -> None:
        """A clipboard keeper (wl-clip-persist, ...) copied the emoji and now owns the clipboard.

        The target reads from it, so its read can't be seen: the paste is assumed to work."""
        log("clipboard taken over by another client")
        self._taken = True
        if self._read_timer.isActive():
            self._read_timer.start(self.UNOBSERVED_READ_MS)

    def copy(self, text: str) -> None:
        """The user copied `text` (Ctrl+C in the picker): it stays on the clipboard, also after the next
        insertion, which would otherwise put back the clipboard from before the picker opened."""
        self.set_plain(text)
        if self._state != self.IDLE or self._snapshotting or self._saved is not None:
            if self.dc is not None:
                self._saved = {fmt: text.encode() for fmt in TEXT_FORMATS}
            else:
                md = QMimeData()
                md.setText(text)
                self._saved = md
            self._copied = True

    def set_plain(self, text: str) -> None:
        """Plain copy (it shows up in Klipper's history)."""
        if self.dc is not None and self.dc.set({fmt: text.encode() for fmt in TEXT_FORMATS}):
            return
        md = QMimeData()
        md.setText(text)
        self._set_qt(md)

    @property
    def _keep(self) -> bool:
        """The emoji stays on the clipboard (configured, or the clipboard can't be set without the focus)."""
        return self.cfg.insertion.keep_in_clipboard or not self.restore_ok

    def _is_terminal(self, window_class: str) -> bool:
        """`window_class` may hold several names separated by "|" (X11: instance|class)."""
        terminals = {c.lower() for c in self.cfg.insertion.terminals}
        return any(name.lower() in terminals for name in window_class.split("|") if name)

    # -- pasting --------------------------------------------------------------------

    def insert(self, text: str, target_class: str, focused: bool = False) -> None:
        if self.cfg.insertion.method == "clipboard":
            self.set_plain(text)
            self.finished.emit(True, "")
            return
        if self.busy:
            log("queued", text)
            self._queue.append(text)
            return
        if not self.keyboard.available():
            self.set_plain(text)
            ensure = getattr(self.keyboard, "ensure", None)
            if ensure is not None and not getattr(self.keyboard, "denied", False):
                ensure()  # asks the user for keyboard access (once): the next emoji is pasted
            self.finished.emit(False, getattr(self.keyboard, "hint", "") or
                               _("Copiado al portapapeles: pégalo con Ctrl+V (Emojify no puede pegar solo aquí)."))
            return
        log("insert", text, "target", target_class, "focused" if focused else "after focus change")
        self._restore_timer.stop()  # still holding the user's original clipboard from the last batch
        if self._keep:
            self._saved = None
        elif self._saved is None:
            self.snapshot()  # requests the data before we replace it
        self._terminal = self._is_terminal(target_class)
        self._focused = focused
        self._offer(text)
        if focused:
            self._paste(target_class)
            return
        self._state = self.WAIT_FOCUS
        self._activation_timer.start(self.ACTIVATION_TIMEOUT_MS)

    def target_activated(self, window_class: str) -> None:
        """KWin reports that a window other than the picker got the focus."""
        log("activated", window_class, "state", self._state)
        if self._state != self.WAIT_FOCUS:
            return
        self._activation_timer.stop()
        self._paste(window_class)

    def _paste(self, window_class: str | None) -> None:
        if window_class:
            self._terminal = self._is_terminal(window_class)
        delay = max(0, self.cfg.insertion.paste_delay_ms)
        if self._terminal and not self._focused:
            delay = max(delay, self.TERMINAL_MIN_DELAY_MS)
        self._state = self.PASTING
        if delay:
            QTimer.singleShot(delay, self._send_keys)
        else:
            self._send_keys()

    def _v_key(self) -> int:
        """The physical key that is V in the user's layout (Dvorak, Bépo...): keyboards that send physical
        keys say which one; the portal and the wlroots keyboard send V itself."""
        find = getattr(self.keyboard, "v_key", None)
        try:
            return (find() if find else None) or KEY_V
        except Exception as exc:  # noqa: BLE001 - a wrong guess must not stop the paste
            log("V key lookup failed:", exc)
            return KEY_V

    def _send_keys(self) -> None:
        if self._state != self.PASTING:
            return
        if not self._focused and self.picker_active():
            # A click on the picker took the focus back: paste only once the target has it again.
            self._state = self.WAIT_FOCUS
            self._activation_timer.start(self.ACTIVATION_TIMEOUT_MS)
            self.need_target_focus.emit()
            return
        try:
            v = self._v_key()
            keys = (KEY_LEFTCTRL, KEY_LEFTSHIFT, v) if self._terminal else (KEY_LEFTCTRL, v)
            self.keyboard.combo(*keys)
        except OSError as exc:
            self._fail(_("No se pudo simular el pegado ({error}).").format(error=exc.strerror or exc))
            return
        self._keys_sent = True
        log("keys sent", self._text)
        self._read_timer.start(self.UNOBSERVED_READ_MS if self._taken else self.READ_TIMEOUT_MS)

    def _on_read(self) -> None:
        if self._state != self.PASTING or not self._keys_sent or not self._read_timer.isActive():
            return
        self._read_timer.stop()
        self._target_read()

    def _target_read(self) -> None:
        log("target read clipboard", self._text)
        if self._queue:
            # Still in the target: paste everything chosen meanwhile at once.
            QTimer.singleShot(self.PASTE_GAP_MS if self._focused else self.REFOCUS_DELAY_MS, self._next)
            return
        self._state = self.RESTORE
        self._restore_timer.start(self.RESTORE_DELAY_MS)
        if self._focused:
            self.batch_done.emit()
        else:
            # Chromium drops a paste if the window loses the focus while it is still inserting.
            QTimer.singleShot(self.REFOCUS_DELAY_MS, self.batch_done.emit)

    def _next(self) -> None:
        if self._state != self.PASTING:
            return
        text = "".join(self._queue)
        self._queue.clear()
        self._offer(text)
        self._send_keys()

    def _restore(self) -> None:
        if self._state != self.RESTORE:
            return
        if self._snapshotting or self._checking:
            self._restore_timer.start(50)  # the user's clipboard is still being read
            return
        self._state = self.IDLE
        saved, self._saved = self._saved, None
        self._copied = False
        if self._theirs:
            log("clipboard left as the user has it")
            self.finished.emit(True, "")
            return
        log("restore clipboard", "keep emoji" if self._keep else
            f"{len(saved) if isinstance(saved, dict) else len(saved.formats())} formats" if saved is not None
            else "nothing saved")
        if self._keep:
            if self.restore_ok:
                self.set_plain(self._text)  # a plain copy, so clipboard managers keep it
        elif isinstance(saved, dict):
            if saved:
                self.dc.set(saved)
            else:
                self.dc.clear()  # it was empty
        elif saved is not None:
            self._set_qt(saved)
        self.finished.emit(True, "")

    def _read_timeout(self) -> None:
        if self._taken:
            self._target_read()
            return
        self._fail(_("La ventana no aceptó el pegado: el emoji quedó en el portapapeles."))

    def _fail(self, message: str) -> None:
        self._state = self.IDLE
        self._activation_timer.stop()
        self._read_timer.stop()
        self._restore_timer.stop()
        self._saved = None
        text = self._text + "".join(self._queue)
        self._queue.clear()
        self.set_plain(text)
        self.batch_done.emit()
        self.finished.emit(False, message)
