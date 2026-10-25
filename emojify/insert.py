"""Inserting text into the previously focused window.

KDE Wayland has no API to type arbitrary Unicode into another app, so we:
1. put the emoji on the clipboard while our window still has focus (tagged so
   Klipper keeps it out of the history),
2. hide our window; KWin returns focus to the previous window and our KWin
   script reports that activation,
3. send Ctrl+V (Ctrl+Shift+V in terminals) through ydotoold's uinput device,
4. once the target has actually read the clipboard, restore the previous
   clipboard content (or keep the emoji, if configured).
If something fails the emoji stays on the clipboard and the user is notified.
"""

from __future__ import annotations

import os
import socket
import struct
from pathlib import Path
from typing import Callable

from PySide6.QtCore import QByteArray, QMimeData, QObject, QTimer, Signal
from PySide6.QtGui import QGuiApplication

from .config import Config
from .debug import log
from .i18n import _
from .paths import runtime_dir

KLIPPER_HINT = "x-kde-passwordManagerHint"
TEXT_FORMATS = ("text/plain;charset=utf-8", "text/plain", "UTF8_STRING", "STRING", "TEXT")

EV_SYN, EV_KEY = 0, 1
KEY_LEFTCTRL, KEY_LEFTSHIFT, KEY_V = 29, 42, 47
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
    for fmt in md.formats():
        if fmt == KLIPPER_HINT:
            continue
        copy.setData(fmt, md.data(fmt))
    return copy


def set_clipboard_text(text: str) -> None:
    md = QMimeData()
    md.setText(text)
    QGuiApplication.clipboard().setMimeData(md)


class Inserter(QObject):
    """Inserts emojis one after another into the focused window.

    `insert()` is called while our window is focused. The caller then hides the picker or
    asks KWin to focus the target, and forwards KWin's activation report to
    `target_activated()`. Emojis chosen while a paste is still running are queued and pasted
    right after it, while the target keeps the focus.
    """

    finished = Signal(bool, str)  # whole batch done: success, message for the user (empty on success)
    batch_done = Signal()  # last queued emoji was pasted (the picker can take the focus back)
    need_target_focus = Signal()  # the picker grabbed the focus mid-batch: give it back to the target

    ACTIVATION_TIMEOUT_MS = 300  # paste anyway if KWin never reports the new focus
    TERMINAL_MIN_DELAY_MS = 20  # Konsole ignores a paste that arrives together with the focus
    READ_TIMEOUT_MS = 1500  # target did not paste -> assume failure
    RESTORE_DELAY_MS = 150  # let the target finish reading before we swap the clipboard
    REFOCUS_DELAY_MS = 60  # the target must keep the focus until it finished pasting (Chromium needs ~10 ms)

    IDLE, WAIT_FOCUS, PASTING, RESTORE = range(4)

    def __init__(self, cfg: Config, picker_active: Callable[[], bool] = lambda: False) -> None:
        super().__init__()
        self.cfg = cfg
        self.picker_active = picker_active
        self.ydotool = Ydotool()
        self._state = self.IDLE
        self._text = ""
        self._queue: list[str] = []
        self._saved: QMimeData | None = None
        self._terminal = False
        self._activation_timer = QTimer(self, singleShot=True, timeout=lambda: self._paste(None))
        self._read_timer = QTimer(self, singleShot=True, timeout=self._read_timeout)
        self._restore_timer = QTimer(self, singleShot=True, timeout=self._restore)

    @property
    def busy(self) -> bool:
        """A paste is in flight (the target window has, or is getting, the focus)."""
        return self._state in (self.WAIT_FOCUS, self.PASTING)

    def snapshot(self) -> None:
        """Remember the user's clipboard. Called right after the picker shows (we need focus
        to read it), so choosing an emoji doesn't wait for slow clipboard owners."""
        if self._state != self.IDLE or self.cfg.insertion.keep_in_clipboard or self.cfg.insertion.method != "paste":
            return
        self._saved = _copy_mime(QGuiApplication.clipboard().mimeData())
        log("clipboard snapshot", len(self._saved.formats()) if self._saved else 0, "formats")

    def _is_terminal(self, window_class: str) -> bool:
        return window_class.lower() in {c.lower() for c in self.cfg.insertion.terminals}

    def insert(self, text: str, target_class: str, focused: bool = False) -> None:
        """`focused`: the target already has the keyboard (passive picker), paste right away."""
        if self.cfg.insertion.method == "clipboard":
            set_clipboard_text(text)
            self.finished.emit(True, "")
            return
        if self.busy:
            log("queued", text)
            self._queue.append(text)
            return
        if not self.ydotool.available():
            set_clipboard_text(text)
            self.finished.emit(False, _("ydotoold no está disponible: el emoji quedó en el portapapeles."))
            return
        log("insert", text, "target", target_class)
        self._restore_timer.stop()  # still holding the user's original clipboard from the last batch
        if self.cfg.insertion.keep_in_clipboard:
            self._saved = None
        elif self._saved is None:
            self.snapshot()
        self._terminal = self._is_terminal(target_class)
        self._offer(text)
        if focused:
            self._paste(target_class)
            return
        self._state = self.WAIT_FOCUS
        self._activation_timer.start(self.ACTIVATION_TIMEOUT_MS)

    def _offer(self, text: str) -> None:
        self._text = text
        QGuiApplication.clipboard().setMimeData(_EmojiMime(text, self._on_read, secret=True))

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
        if self._terminal:
            delay = max(delay, self.TERMINAL_MIN_DELAY_MS)
        self._state = self.PASTING
        if delay:
            QTimer.singleShot(delay, self._send_keys)
        else:
            self._send_keys()

    def _send_keys(self) -> None:
        if self._state != self.PASTING:
            return
        if self.picker_active():
            # A click on the picker took the focus back: paste only once the target has it again.
            self._state = self.WAIT_FOCUS
            self._activation_timer.start(self.ACTIVATION_TIMEOUT_MS)
            self.need_target_focus.emit()
            return
        try:
            keys = (KEY_LEFTCTRL, KEY_LEFTSHIFT, KEY_V) if self._terminal else (KEY_LEFTCTRL, KEY_V)
            self.ydotool.combo(*keys)
        except OSError as exc:
            self._fail(_("No se pudo simular el pegado ({error}).").format(error=exc.strerror or exc))
            return
        log("keys sent", self._text)
        self._read_timer.start(self.READ_TIMEOUT_MS)

    def _on_read(self) -> None:
        if self._state != self.PASTING or not self._read_timer.isActive():
            return
        self._read_timer.stop()
        log("target read clipboard", self._text)
        if self._queue:
            # The target still has the focus: offer the next emoji and paste again.
            QTimer.singleShot(self.REFOCUS_DELAY_MS, self._next)  # Chromium drops a paste that overlaps the previous one
            return
        self._state = self.RESTORE
        self._restore_timer.start(self.RESTORE_DELAY_MS)
        # Chromium drops a paste if the window loses the focus while it is still inserting.
        QTimer.singleShot(self.REFOCUS_DELAY_MS, self.batch_done.emit)

    def _next(self) -> None:
        self._offer(self._queue.pop(0))
        self._send_keys()

    def _restore(self) -> None:
        if self._state != self.RESTORE:
            return
        self._state = self.IDLE
        if self.cfg.insertion.keep_in_clipboard:
            set_clipboard_text(self._text)  # plain copy, so it also shows up in Klipper's history
        elif self._saved is not None:
            QGuiApplication.clipboard().setMimeData(self._saved)
        self._saved = None
        self.finished.emit(True, "")

    def _read_timeout(self) -> None:
        self._fail(_("La ventana no aceptó el pegado: el emoji quedó en el portapapeles."))

    def _fail(self, message: str) -> None:
        self._state = self.IDLE
        self._activation_timer.stop()
        self._read_timer.stop()
        self._restore_timer.stop()
        self._saved = None
        text = self._text + "".join(self._queue)
        self._queue.clear()
        set_clipboard_text(text)
        self.batch_done.emit()
        self.finished.emit(False, message)
