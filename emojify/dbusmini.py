"""A small D-Bus client in pure Python (session bus, Linux).

QtDBus from Python can't send the exact variant types the desktop portals require (a uint inside a{sv}, a
(ddd) struct...), and busctl/notify-send are missing on some systems. This speaks the wire protocol itself:
method calls, replies and signals, with the whole type system except unix fds.
"""

from __future__ import annotations

import os
import socket
import struct
import threading
from collections.abc import Callable
from typing import Any

from .debug import log

ALIGN = {"y": 1, "b": 4, "n": 2, "q": 2, "i": 4, "u": 4, "x": 8, "t": 8, "d": 8, "s": 4, "o": 4, "g": 1,
         "a": 4, "(": 8, "{": 8, "v": 1, "h": 4}
FIXED = {"y": "B", "b": "I", "n": "h", "q": "H", "i": "i", "u": "I", "x": "q", "t": "Q", "d": "d", "h": "I"}

CALL, RETURN, ERROR, SIGNAL = 1, 2, 3, 4
NO_REPLY = 0x1


class DBusError(Exception):
    def __init__(self, name: str, message: str = "") -> None:
        super().__init__(f"{name}: {message}" if message else name)
        self.name = name


class Variant:
    """A value with an explicit D-Bus signature, e.g. Variant("u", 1) inside an a{sv}."""

    __slots__ = ("sig", "value")

    def __init__(self, sig: str, value: Any) -> None:
        self.sig, self.value = sig, value

    def __repr__(self) -> str:
        return f"Variant({self.sig!r}, {self.value!r})"


def split_types(sig: str) -> list[str]:
    """"sa{sv}i" -> ["s", "a{sv}", "i"]."""
    out, i = [], 0
    while i < len(sig):
        j = _complete(sig, i)
        out.append(sig[i:j])
        i = j
    return out


def _complete(sig: str, i: int) -> int:
    c = sig[i]
    if c == "a":
        return _complete(sig, i + 1)
    if c in "({":
        close = ")" if c == "(" else "}"
        depth, j = 0, i
        while True:
            if sig[j] == c:
                depth += 1
            elif sig[j] == close:
                depth -= 1
                if depth == 0:
                    return j + 1
            j += 1
    return i + 1


def guess(value: Any) -> str:
    """Signature for a plain Python value (used for variants given without one)."""
    if isinstance(value, Variant):
        return value.sig
    if isinstance(value, bool):
        return "b"
    if isinstance(value, int):
        return "i"
    if isinstance(value, float):
        return "d"
    if isinstance(value, str):
        return "s"
    if isinstance(value, bytes):
        return "ay"
    if isinstance(value, dict):
        return "a{sv}"
    if isinstance(value, (list, tuple)) and value and all(isinstance(v, str) for v in value):
        return "as"
    raise TypeError(f"no D-Bus type for {value!r}")


class _Writer:
    def __init__(self) -> None:
        self.buf = bytearray()

    def pad(self, n: int) -> None:
        self.buf += b"\0" * (-len(self.buf) % n)

    def write(self, sig: str, value: Any) -> None:
        c = sig[0]
        self.pad(ALIGN[c])
        if c in FIXED:
            self.buf += struct.pack("<" + FIXED[c], int(value) if c != "d" else float(value))
        elif c in "so":
            data = value.encode()
            self.buf += struct.pack("<I", len(data)) + data + b"\0"
        elif c == "g":
            data = value.encode()
            self.buf += struct.pack("<B", len(data)) + data + b"\0"
        elif c == "v":
            if not isinstance(value, Variant):
                value = Variant(guess(value), value)
            self.write("g", value.sig)
            self.write(value.sig, value.value)
        elif c == "a":
            inner = sig[1:]
            self.pad(4)
            at = len(self.buf)
            self.buf += b"\0\0\0\0"
            self.pad(ALIGN[inner[0]])
            start = len(self.buf)
            if inner[0] == "{":
                ksig, vsig = split_types(inner[1:-1])
                for k, v in value.items():
                    self.pad(8)
                    self.write(ksig, k)
                    self.write(vsig, v)
            elif inner == "y":
                self.buf += bytes(value)
            else:
                for v in value:
                    self.write(inner, v)
            struct.pack_into("<I", self.buf, at, len(self.buf) - start)
        elif c == "(":
            for s, v in zip(split_types(sig[1:-1]), value, strict=True):
                self.write(s, v)
        else:
            raise TypeError(f"bad signature {sig!r}")


class _Reader:
    def __init__(self, data: bytes, pos: int = 0) -> None:
        self.data, self.pos = data, pos

    def align(self, n: int) -> None:
        self.pos += -self.pos % n

    def read(self, sig: str) -> Any:
        c = sig[0]
        self.align(ALIGN[c])
        if c in FIXED:
            fmt = "<" + FIXED[c]
            (v,) = struct.unpack_from(fmt, self.data, self.pos)
            self.pos += struct.calcsize(fmt)
            return bool(v) if c == "b" else v
        if c in "so":
            (n,) = struct.unpack_from("<I", self.data, self.pos)
            s = self.data[self.pos + 4:self.pos + 4 + n].decode()
            self.pos += 5 + n
            return s
        if c == "g":
            n = self.data[self.pos]
            s = self.data[self.pos + 1:self.pos + 1 + n].decode()
            self.pos += 2 + n
            return s
        if c == "v":
            return self.read(self.read("g"))
        if c == "a":
            inner = sig[1:]
            (n,) = struct.unpack_from("<I", self.data, self.pos)
            self.pos += 4
            self.align(ALIGN[inner[0]])
            end = self.pos + n
            if inner == "y":
                b = bytes(self.data[self.pos:end])
                self.pos = end
                return b
            if inner[0] == "{":
                ksig, vsig = split_types(inner[1:-1])
                d = {}
                while self.pos < end:
                    self.align(8)
                    k = self.read(ksig)
                    d[k] = self.read(vsig)
                return d
            items = []
            while self.pos < end:
                items.append(self.read(inner))
            return items
        if c == "(":
            return tuple(self.read(s) for s in split_types(sig[1:-1]))
        raise TypeError(f"bad signature {sig!r}")


def _address(addr: str = "") -> tuple[int, Any]:
    addr = addr or os.environ.get("DBUS_SESSION_BUS_ADDRESS", "")
    if not addr:
        runtime = os.environ.get("XDG_RUNTIME_DIR", f"/run/user/{os.getuid()}")
        addr = f"unix:path={runtime}/bus"
    for part in addr.split(";"):
        if not part.startswith("unix:"):
            continue
        kv = dict(p.split("=", 1) for p in part[5:].split(",") if "=" in p)
        if "path" in kv:
            return socket.AF_UNIX, kv["path"]
        if "abstract" in kv:
            return socket.AF_UNIX, "\0" + kv["abstract"]
    raise OSError(f"unsupported D-Bus address {addr!r}")


class Message:
    __slots__ = ("type", "flags", "serial", "fields", "body")

    def __init__(self, type_: int, fields: dict[int, Any], body: list[Any], flags: int = 0, serial: int = 0):
        self.type, self.fields, self.body, self.flags, self.serial = type_, fields, body, flags, serial

    path = property(lambda self: self.fields.get(1, ""))
    interface = property(lambda self: self.fields.get(2, ""))
    member = property(lambda self: self.fields.get(3, ""))
    sender = property(lambda self: self.fields.get(7, ""))


class Bus:
    """One connection to the session bus (or to `address`). Signal handlers run on the reader thread."""

    def __init__(self, timeout: float = 5, address: str = "") -> None:
        family, where = _address(address)
        self.sock = socket.socket(family, socket.SOCK_STREAM | socket.SOCK_CLOEXEC)
        self.sock.settimeout(timeout)
        self.sock.connect(where)
        self._auth()
        self.sock.settimeout(None)
        self._serial = 0
        self._lock = threading.Lock()
        self._pending: dict[int, list] = {}
        self._handlers: list[tuple[dict[str, str], Callable[[Message], None]]] = []
        self._methods: dict[tuple[str, str], Callable[[Message], tuple[str, list] | None]] = {}
        self.closed = False
        self._thread = threading.Thread(target=self._loop, name="emojify-dbus", daemon=True)
        self._thread.start()
        self.unique_name = self.call("org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus",
                                     "Hello")[0]

    # -- connection ---------------------------------------------------------------------

    def _auth(self) -> None:
        self.sock.sendall(b"\0AUTH EXTERNAL " + str(os.getuid()).encode().hex().encode() + b"\r\n")
        line = b""
        while not line.endswith(b"\r\n"):
            chunk = self.sock.recv(256)
            if not chunk:
                raise OSError("D-Bus closed during auth")
            line += chunk
        if not line.startswith(b"OK"):
            raise OSError(f"D-Bus auth rejected: {line!r}")
        self.sock.sendall(b"BEGIN\r\n")

    def close(self) -> None:
        self.closed = True
        try:
            self.sock.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
        self.sock.close()

    def _recv_exact(self, n: int) -> bytes:
        buf = bytearray()
        while len(buf) < n:
            chunk = self.sock.recv(n - len(buf))
            if not chunk:
                raise OSError("D-Bus connection closed")
            buf += chunk
        return bytes(buf)

    def _read_message(self) -> Message:
        head = self._recv_exact(16)
        if head[0:1] != b"l":
            raise OSError("big-endian D-Bus messages are not supported")
        type_, flags = head[1], head[2]
        body_len, serial, fields_len = struct.unpack_from("<III", head, 4)
        rest = self._recv_exact(fields_len + (-(16 + fields_len) % 8) + body_len)
        data = head + rest
        r = _Reader(data, 12)
        fields = {code: value for code, value in r.read("a(yv)")}
        r.align(8)
        sig = fields.get(8, "")
        body = [r.read(t) for t in split_types(sig)] if sig else []
        return Message(type_, fields, body, flags, serial)

    def _loop(self) -> None:
        try:
            while not self.closed:
                msg = self._read_message()
                if msg.type in (RETURN, ERROR):
                    waiter = self._pending.pop(msg.fields.get(5, -1), None)
                    if waiter is not None:
                        waiter[1] = msg
                        waiter[0].set()
                elif msg.type == SIGNAL:
                    for match, handler in list(self._handlers):
                        if all(getattr(msg, k) == v for k, v in match.items()):
                            try:
                                handler(msg)
                            except Exception as exc:  # a bad handler must not kill the connection
                                log("D-Bus signal handler failed:", exc)
                elif msg.type == CALL:
                    self._dispatch(msg)
        except OSError as exc:
            if not self.closed:
                log("D-Bus connection lost:", exc)
        finally:
            self.closed = True
            for waiter in list(self._pending.values()):
                waiter[0].set()

    def _send(self, type_: int, fields: dict[int, Any], sig: str, args: list[Any], flags: int = 0,
              waiter: list | None = None) -> int:
        body = _Writer()
        for t, a in zip(split_types(sig), args, strict=True):
            body.write(t, a)
        with self._lock:
            self._serial += 1
            serial = self._serial
            if waiter is not None:
                self._pending[serial] = waiter
            if sig:
                fields = {**fields, 8: Variant("g", sig)}
            w = _Writer()
            w.buf += struct.pack("<cBBBII", b"l", type_, flags, 1, len(body.buf), serial)
            w.write("a(yv)", [(code, v if isinstance(v, Variant) else Variant(
                "o" if code == 1 else "u" if code == 5 else "s", v)) for code, v in fields.items()])
            w.pad(8)
            self.sock.sendall(bytes(w.buf) + bytes(body.buf))
        return serial

    # -- API ------------------------------------------------------------------------------

    def call(self, dest: str, path: str, iface: str, method: str, sig: str = "", *args: Any,
             timeout: float = 5) -> list[Any]:
        if self.closed:
            raise OSError("D-Bus connection closed")
        waiter: list = [threading.Event(), None]
        serial = self._send(CALL, {1: path, 2: iface, 3: method, 6: dest}, sig, list(args), waiter=waiter)
        if not waiter[0].wait(timeout):
            self._pending.pop(serial, None)
            raise TimeoutError(f"{iface}.{method} timed out")
        reply: Message | None = waiter[1]
        if reply is None:
            raise OSError("D-Bus connection closed")
        if reply.type == ERROR:
            raise DBusError(reply.fields.get(4, "error"), str(reply.body[0]) if reply.body else "")
        return reply.body

    def emit(self, path: str, iface: str, member: str, sig: str = "", *args: Any, dest: str = "") -> None:
        fields: dict[int, Any] = {1: path, 2: iface, 3: member}
        if dest:
            fields[6] = dest
        self._send(SIGNAL, fields, sig, list(args))

    def subscribe(self, handler: Callable[[Message], None], **match: str) -> None:
        """handler(msg) for signals matching e.g. interface=..., member=..., path=... (runs on the reader thread)."""
        rule = ",".join(["type='signal'"] + [f"{k}='{v}'" for k, v in match.items()])
        self._handlers.append((match, handler))
        self.call("org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus", "AddMatch", "s", rule)

    # -- serving (tests: a fake portal) -------------------------------------------------------

    def request_name(self, name: str) -> None:
        self.call("org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus", "RequestName", "su",
                  name, 4)

    def export(self, iface: str, method: str, handler: Callable[[Message], tuple[str, list] | None]) -> None:
        self._methods[(iface, method)] = handler

    def _dispatch(self, msg: Message) -> None:
        handler = self._methods.get((msg.interface, msg.member))
        if handler is None:
            if not msg.flags & NO_REPLY:
                self._send(ERROR, {4: "org.freedesktop.DBus.Error.UnknownMethod", 5: Variant("u", msg.serial),
                                   6: msg.sender}, "s", [f"no method {msg.member}"])
            return
        try:
            sig, body = handler(msg) or ("", [])
            if not msg.flags & NO_REPLY:
                self._send(RETURN, {5: Variant("u", msg.serial), 6: msg.sender}, sig, body)
        except Exception as exc:
            self._send(ERROR, {4: "org.freedesktop.DBus.Error.Failed", 5: Variant("u", msg.serial),
                               6: msg.sender}, "s", [str(exc)])


_session: Bus | None = None
_session_lock = threading.Lock()


def session() -> Bus:
    """The shared session-bus connection (reconnects if it dropped). Raises OSError without a bus."""
    global _session
    with _session_lock:
        if _session is None or _session.closed:
            _session = Bus()
        return _session


def watch_lock(locked: Callable[[], None]) -> None:
    """locked() (from a D-Bus thread) when the screen locks, someone asks to lock it, or the computer sleeps."""
    def screensaver(msg: Message) -> None:  # org.freedesktop, org.gnome, org.cinnamon, org.xfce, org.mate...
        if msg.interface.endswith("ScreenSaver") and msg.body == [True]:
            locked()

    def sleep(msg: Message) -> None:
        if msg.body == [True]:
            locked()

    try:
        session().subscribe(screensaver, member="ActiveChanged")
    except (OSError, DBusError, TimeoutError) as exc:
        log("cannot follow the screen lock:", exc)
    try:
        system = Bus(address=os.environ.get("DBUS_SYSTEM_BUS_ADDRESS") or "unix:path=/run/dbus/system_bus_socket")
        system.subscribe(sleep, interface="org.freedesktop.login1.Manager", member="PrepareForSleep")
        system.subscribe(lambda _msg: locked(), interface="org.freedesktop.login1.Session", member="Lock")
    except (OSError, DBusError, TimeoutError) as exc:
        log("cannot follow logind:", exc)


def notify(app: str, icon: str, summary: str, body: str, timeout_ms: int = 4000) -> bool:
    """A desktop notification through org.freedesktop.Notifications. False if nobody shows them."""
    try:
        session().call("org.freedesktop.Notifications", "/org/freedesktop/Notifications",
                       "org.freedesktop.Notifications", "Notify", "susssasa{sv}i",
                       app, 0, icon, summary, body, [], {}, timeout_ms, timeout=3)
        return True
    except (OSError, DBusError, TimeoutError) as exc:
        log("notification failed:", exc)
        return False
