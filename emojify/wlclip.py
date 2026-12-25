"""Clipboard access that doesn't need the keyboard focus (Wayland ext/wlr data-control).

The picker never takes the focus away from the chat, so Qt's clipboard (which only works
for the focused client) can't be used. This is a minimal client for the data-control
protocol, the one clipboard managers like Klipper use, speaking the Wayland wire format
directly over our own connection to the compositor.
"""

from __future__ import annotations

import os
import select
import socket
import struct
import threading
import time
from typing import Callable

from PySide6.QtCore import QObject, QSocketNotifier, Signal

from .debug import log

MANAGERS = ("ext_data_control_manager_v1", "zwlr_data_control_manager_v1")  # same requests and events
# application/x-kde-onlyReplaceEmpty: Klipper's marker; KWin ignores a source offering it when the clipboard isn't empty
SKIP_TYPES = {"TARGETS", "MULTIPLE", "TIMESTAMP", "SAVE_TARGETS", "DELETE", "application/x-kde-onlyReplaceEmpty"}
MAX_SNAPSHOT_BYTES = 64 * 1024 * 1024
SNAPSHOT_TIMEOUT_S = 5.0  # a big image, an app over the network or in swap: giving up loses what the user had

# Opcodes (identical in both data-control flavours)
DISPLAY_SYNC, DISPLAY_GET_REGISTRY = 0, 1
REGISTRY_BIND = 0
MANAGER_CREATE_SOURCE, MANAGER_GET_DEVICE = 0, 1
DEVICE_SET_SELECTION = 0
SOURCE_OFFER, SOURCE_DESTROY = 0, 1
OFFER_RECEIVE, OFFER_DESTROY = 0, 1


def _string(s: str) -> bytes:
    raw = s.encode() + b"\0"
    return struct.pack("<I", len(raw)) + raw + b"\0" * (-len(raw) % 4)


def _read_string(body: bytes, pos: int) -> tuple[str, int]:
    (n,) = struct.unpack_from("<I", body, pos)
    s = body[pos + 4:pos + 4 + n - 1].decode(errors="replace")
    return s, pos + 4 + ((n + 3) & ~3)


class DataControl(QObject):
    """Selection (Ctrl+C/Ctrl+V clipboard) read/write without focus."""

    selection_changed = Signal()
    _snapshot_ready = Signal(object, object)  # callback, {mime: bytes}

    def __init__(self) -> None:
        super().__init__()
        self.sock: socket.socket | None = None
        self._next_id = 2
        self._buf = b""
        self._fds: list[int] = []
        self._kinds: dict[int, str] = {}  # object id -> "registry" | "device" | "source" | "offer" | "callback"
        self._done: set[int] = set()  # finished callbacks
        self._globals: dict[str, tuple[int, int]] = {}
        self._offers: dict[int, list[str]] = {}  # server offers -> mime types
        self._sources: dict[int, tuple[dict[str, bytes], Callable[[str], None] | None, Callable[[], None] | None]] = {}
        self.selection: int = 0  # current offer id (0 = empty)
        self.own_selection = False
        self._current: int | None = None  # our source that owns the clipboard
        self.device = 0
        self._notifier: QSocketNotifier | None = None
        self._snapshot_ready.connect(lambda cb, data: cb(data))
        try:
            self._connect()
        except (OSError, KeyError, RuntimeError) as exc:
            log("data-control unavailable:", exc)
            self.close()

    @property
    def available(self) -> bool:
        return self.device != 0

    # -- wire -------------------------------------------------------------------

    def _new_id(self, kind: str) -> int:
        oid = self._next_id
        self._next_id += 1
        self._kinds[oid] = kind
        return oid

    def _send(self, obj: int, op: int, payload: bytes = b"", fd: int | None = None) -> None:
        msg = struct.pack("<IHH", obj, op, 8 + len(payload)) + payload
        if fd is None:
            self.sock.sendall(msg)
        else:
            socket.send_fds(self.sock, [msg], [fd])

    def _connect(self) -> None:
        name = os.environ.get("WAYLAND_DISPLAY")
        if not name:
            raise RuntimeError("no Wayland session")
        path = name if os.path.isabs(name) else os.path.join(os.environ["XDG_RUNTIME_DIR"], name)
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM | socket.SOCK_CLOEXEC)
        self.sock.connect(path)
        registry = self._new_id("registry")
        self._send(1, DISPLAY_GET_REGISTRY, struct.pack("<I", registry))
        self.roundtrip()
        manager = next((m for m in MANAGERS if m in self._globals), None)
        if manager is None or "wl_seat" not in self._globals:
            raise RuntimeError("compositor has no data-control")
        seat = self._bind(registry, "wl_seat", 1, "seat")
        mgr = self._bind(registry, manager, 1, "manager")
        self.manager = mgr
        self.device = self._new_id("device")
        self._send(mgr, MANAGER_GET_DEVICE, struct.pack("<II", self.device, seat))
        self.roundtrip()  # receives the current selection
        self.sock.setblocking(False)
        self._notifier = QSocketNotifier(self.sock.fileno(), QSocketNotifier.Type.Read, self)
        self._notifier.activated.connect(lambda *_a: self._dispatch())
        log("data-control via", manager)

    def _bind(self, registry: int, interface: str, version: int, kind: str) -> int:
        name, _ver = self._globals[interface]
        oid = self._new_id(kind)
        self._send(registry, REGISTRY_BIND, struct.pack("<I", name) + _string(interface) + struct.pack("<II", version, oid))
        return oid

    def roundtrip(self, timeout: float = 0.5) -> bool:
        """Wait until the compositor processed everything sent so far."""
        cb = self._new_id("callback")
        self._send(1, DISPLAY_SYNC, struct.pack("<I", cb))
        deadline = time.monotonic() + timeout
        while cb not in self._done:
            left = deadline - time.monotonic()
            if left <= 0 or not select.select([self.sock], [], [], left)[0]:
                return False
            self._dispatch()
        self._done.discard(cb)
        return True

    def _dispatch(self) -> None:
        try:
            data, fds, _flags, _addr = socket.recv_fds(self.sock, 65536, 16)
        except (BlockingIOError, InterruptedError):
            return
        except OSError as exc:
            log("data-control connection lost:", exc)
            self.close()
            return
        if not data:
            self.close()
            return
        self._buf += data
        self._fds.extend(fds)
        while len(self._buf) >= 8:
            obj, op, size = struct.unpack_from("<IHH", self._buf)
            if len(self._buf) < size:
                break
            body, self._buf = self._buf[8:size], self._buf[size:]
            self._event(obj, op, body)

    def _event(self, obj: int, op: int, body: bytes) -> None:
        kind = self._kinds.get(obj)
        if obj == 1 and op == 0:  # wl_display.error
            log("wayland error:", _read_string(body, 8)[0])
        elif kind == "registry" and op == 0:
            (name,) = struct.unpack_from("<I", body)
            iface, pos = _read_string(body, 4)
            (ver,) = struct.unpack_from("<I", body, pos)
            self._globals[iface] = (name, ver)
        elif kind == "callback":
            self._done.add(obj)
        elif kind == "device":
            if op == 0:  # data_offer(new_id)
                (oid,) = struct.unpack_from("<I", body)
                self._kinds[oid] = "offer"
                self._offers[oid] = []
            elif op == 1:  # selection(offer or null)
                (oid,) = struct.unpack_from("<I", body)
                if self.selection and self.selection != oid:
                    self._destroy_offer(self.selection)
                self.selection = oid
                # The compositor cancels the previous owner before announcing the new one.
                self.own_selection = self._current is not None
                log("clipboard changed", "(ours)" if self.own_selection else "", self._offers.get(oid))
                self.selection_changed.emit()
            elif op == 3:  # primary_selection: not used
                (oid,) = struct.unpack_from("<I", body)
                if oid and oid != self.selection:
                    self._destroy_offer(oid)
            elif op == 2:  # finished
                self.device = 0
        elif kind == "offer" and op == 0:
            self._offers.setdefault(obj, []).append(_read_string(body, 0)[0])
        elif kind == "source":
            if op == 0:  # send(mime, fd)
                mime, _pos = _read_string(body, 0)
                fd = self._fds.pop(0)
                self._serve(obj, mime, fd)
            elif op == 1 and obj in self._sources:  # cancelled (KWin may send it twice)
                _data, _on_send, on_taken = self._sources.pop(obj)
                self._send(obj, SOURCE_DESTROY)
                if self._current == obj:
                    self._current = None
                    if on_taken is not None:
                        on_taken()

    def _destroy_offer(self, oid: int) -> None:
        if self._offers.pop(oid, None) is not None:
            self._send(oid, OFFER_DESTROY)

    def close(self) -> None:
        if self._notifier is not None:
            self._notifier.setEnabled(False)
        if self.sock is not None:
            self.sock.close()
        self.sock = None
        self.device = 0

    # -- writing ------------------------------------------------------------------

    def set(self, data: dict[str, bytes], on_send: Callable[[str], None] | None = None, settle_ms: int = 0,
            on_taken: Callable[[], None] | None = None) -> bool:
        """Own the clipboard with `data`; `on_send(mime)` runs whenever an app reads it, and
        `on_taken()` if another client replaces it (not when a later `set` of ours does).

        Clipboard managers (Klipper, KDE Connect) read a new clipboard right away. With
        `settle_ms`, wait until those reads stop for that long (25 ms at most), so the
        caller can tell them apart from the paste it is about to trigger."""
        if not self.available:
            return False
        try:
            src = self._new_id("source")
            self._send(self.manager, MANAGER_CREATE_SOURCE, struct.pack("<I", src))
            for mime in data:
                self._send(src, SOURCE_OFFER, _string(mime))
            self._sources[src] = (data, on_send, on_taken)
            self._current = src
            self._send(self.device, DEVICE_SET_SELECTION, struct.pack("<I", src))
            self.roundtrip()  # the target sees the new clipboard before our Ctrl+V arrives
            if settle_ms:
                start = last = time.monotonic()
                while time.monotonic() - start < 0.025:
                    left = settle_ms / 1000 - (time.monotonic() - last)
                    if left <= 0:
                        break
                    if select.select([self.sock], [], [], left)[0]:
                        self._dispatch()
                        last = time.monotonic()
        except OSError as exc:
            log("data-control set failed:", exc)
            return False
        self.own_selection = self._current == src
        return True

    def clear(self) -> None:
        if self.available:
            try:
                self._send(self.device, DEVICE_SET_SELECTION, struct.pack("<I", 0))
            except OSError:
                pass

    def _serve(self, src: int, mime: str, fd: int) -> None:
        data, on_send, _on_taken = self._sources.get(src, ({}, None, None))
        payload = data.get(mime, b"")
        if on_send is not None:
            on_send(mime)

        def write() -> None:
            try:
                with os.fdopen(fd, "wb") as fh:
                    fh.write(payload)
            except OSError:
                pass

        if len(payload) < 32768:
            write()  # fits in the pipe buffer: never blocks
        else:
            threading.Thread(target=write, daemon=True).start()

    # -- reading ------------------------------------------------------------------

    def snapshot(self, done: Callable[[dict[str, bytes]], None]) -> None:
        """Read every format of the current clipboard in the background; `done({})` if empty."""
        oid = self.selection
        if self.own_selection and self._current in self._sources:
            done(dict(self._sources[self._current][0]))  # still the content we put there
            return
        types = [t for t in self._offers.get(oid, []) if t not in SKIP_TYPES] if oid else []
        if not types:
            done({})
            return
        pipes: dict[int, str] = {}
        try:
            for mime in types:
                r, w = os.pipe2(os.O_CLOEXEC)
                self._send(oid, OFFER_RECEIVE, _string(mime), fd=w)
                os.close(w)
                pipes[r] = mime
        except OSError as exc:
            log("snapshot failed:", exc)
            for r in pipes:
                os.close(r)
            done({})
            return

        def read_all() -> None:
            chunks: dict[int, list[bytes]] = {r: [] for r in pipes}
            total = 0
            deadline = time.monotonic() + SNAPSHOT_TIMEOUT_S
            open_fds = set(pipes)
            while open_fds and time.monotonic() < deadline and total < MAX_SNAPSHOT_BYTES:
                ready, _w, _x = select.select(list(open_fds), [], [], max(0.0, deadline - time.monotonic()))
                for r in ready:
                    block = os.read(r, 65536)
                    if block:
                        chunks[r].append(block)
                        total += len(block)
                    else:
                        open_fds.discard(r)
            result = {pipes[r]: b"".join(c) for r, c in chunks.items() if r not in open_fds}
            for r in pipes:
                os.close(r)
            if self.sock is None:
                return  # closed meanwhile: the app is quitting
            try:
                self._snapshot_ready.emit(done, result)
            except RuntimeError:  # the Qt object was deleted while we read (shutdown)
                pass

        threading.Thread(target=read_all, daemon=True).start()
