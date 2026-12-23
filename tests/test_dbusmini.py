"""The pure-Python D-Bus client: marshalling, and calls/signals on a private bus when there is one."""

import os
import threading

import pytest

from emojify import dbusmini
from emojify.dbusmini import Variant, _Reader, _Writer, split_types


def roundtrip(sig, value):
    w = _Writer()
    w.write(sig, value)
    return _Reader(bytes(w.buf)).read(sig)


def test_split_types():
    assert split_types("susssasa{sv}i") == ["s", "u", "s", "s", "s", "as", "a{sv}", "i"]
    assert split_types("a(yv)(ddd)v") == ["a(yv)", "(ddd)", "v"]


@pytest.mark.parametrize("sig, value", [
    ("y", 7), ("b", True), ("i", -5), ("u", 2**32 - 1), ("x", -2**40), ("d", 0.25), ("s", "ñandú 🙂"),
    ("o", "/org/x"), ("g", "a{sv}"), ("as", ["a", "", "ccc"]), ("ay", b"\x00\x01"), ("(ddd)", (0.1, 0.2, 0.3)),
    ("a{ss}", {"k": "v", "x": "y"}), ("a(su)", [("a", 1), ("b", 2)]),
])
def test_marshal_roundtrip(sig, value):
    assert roundtrip(sig, value) == value


def test_variants_keep_their_type():
    # The portals need these exact types: a uint and a struct inside a{sv}.
    got = roundtrip("a{sv}", {"types": Variant("u", 1), "accent": Variant("(ddd)", (1.0, 0.5, 0.0)), "t": "tok"})
    assert got == {"types": 1, "accent": (1.0, 0.5, 0.0), "t": "tok"}


needs_bus = pytest.mark.skipif(not os.environ.get("DBUS_SESSION_BUS_ADDRESS"), reason="no session bus")


@needs_bus
def test_calls_replies_and_signals():
    server, client = dbusmini.Bus(), dbusmini.Bus()
    try:
        server.request_name("org.emojify.TestPeer")
        server.export("org.emojify.Test", "Echo", lambda m: ("sa{sv}", [m.body[0].upper(), m.body[1]]))
        got = client.call("org.emojify.TestPeer", "/t", "org.emojify.Test", "Echo", "sa{sv}",
                          "hola", {"n": Variant("u", 3)})
        assert got == ["HOLA", {"n": 3}]
        with pytest.raises(dbusmini.DBusError):
            client.call("org.emojify.TestPeer", "/t", "org.emojify.Test", "Missing")
        seen = threading.Event()
        box = []
        client.subscribe(lambda m: (box.append(m.body), seen.set()), interface="org.emojify.Test", member="Ping")
        server.emit("/t", "org.emojify.Test", "Ping", "ua{sv}", 0, {"x": Variant("(ddd)", (1.0, 0.0, 0.5))})
        assert seen.wait(3)
        assert box[0] == [0, {"x": (1.0, 0.0, 0.5)}]
        names = client.call("org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus", "ListNames")[0]
        assert "org.emojify.TestPeer" in names
    finally:
        server.close()
        client.close()
