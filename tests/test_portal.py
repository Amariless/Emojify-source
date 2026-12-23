"""The RemoteDesktop portal keyboard against a fake portal on a private session bus."""

import os
import threading
import time

import pytest

from emojify import dbusmini, portal

needs_bus = pytest.mark.skipif(not os.environ.get("DBUS_SESSION_BUS_ADDRESS"), reason="no session bus")


class FakePortal:
    def __init__(self, grant=True):
        self.bus = dbusmini.Bus()
        self.grant = grant
        self.keys = []
        self.options = {}
        self.starts = 0
        b = self.bus
        b.request_name(portal.PORTAL)
        b.export("org.freedesktop.DBus.Properties", "Get", lambda m: ("v", [dbusmini.Variant("u", 2)]))
        b.export(portal.RD, "CreateSession", self._create)
        b.export(portal.RD, "SelectDevices", self._select)
        b.export(portal.RD, "Start", self._start)
        b.export(portal.RD, "NotifyKeyboardKeysym", lambda m: self.keys.append(("sym", m.body[2], m.body[3])))
        b.export(portal.RD, "NotifyKeyboardKeycode", lambda m: self.keys.append(("code", m.body[2], m.body[3])))

    def _request(self, msg, token, code=0, results=None):
        sender = msg.sender.lstrip(":").replace(".", "_")
        path = f"{portal.OBJ}/request/{sender}/{token}"
        threading.Timer(0.05, lambda: self.bus.emit(path, portal.REQUEST, "Response", "ua{sv}", code,
                                                    results or {})).start()
        return "o", [path]

    def _create(self, msg):
        opts = msg.body[0]
        return self._request(msg, opts["handle_token"], 0,
                             {"session_handle": f"{portal.OBJ}/session/x/{opts['session_handle_token']}"})

    def _select(self, msg):
        self.options = msg.body[1]
        return self._request(msg, msg.body[1]["handle_token"])

    def _start(self, msg):
        self.starts += 1
        if not self.grant:
            return self._request(msg, msg.body[2]["handle_token"], 1)
        return self._request(msg, msg.body[2]["handle_token"], 0,
                             {"devices": dbusmini.Variant("u", 1), "restore_token": f"tok{self.starts}"})

    def close(self):
        self.bus.close()


def wait_for(cond, timeout=5):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if cond():
            return True
        time.sleep(0.02)
    return False


@needs_bus
def test_grant_remember_and_paste(tmp_path, monkeypatch):
    monkeypatch.setattr(portal, "TOKEN_FILE", tmp_path / "portal-token")
    fake = FakePortal()
    try:
        assert portal.portal_has_remote_desktop()
        kb = portal.PortalKeyboard()
        assert not kb.available() and not kb.remembered
        kb.ensure(interactive=False)  # nothing remembered: must not show a dialog
        assert fake.starts == 0
        kb.ensure()
        assert wait_for(kb.available)
        assert fake.options["types"] == 1 and fake.options["persist_mode"] == 2
        assert (tmp_path / "portal-token").read_text() == "tok1"
        kb.combo(29, 47)  # Ctrl+V, sent as keysyms so any layout works
        assert fake.keys == [("sym", 0xffe3, 1), ("sym", 0x76, 1), ("sym", 0x76, 0), ("sym", 0xffe3, 0)]

        again = portal.PortalKeyboard()  # next login: restored with the saved token
        again.ensure(interactive=False)
        assert wait_for(again.available)
        assert fake.options["restore_token"] == "tok1"
        assert (tmp_path / "portal-token").read_text() == "tok2"  # tokens are single use
    finally:
        fake.close()


@needs_bus
def test_denied(tmp_path, monkeypatch):
    monkeypatch.setattr(portal, "TOKEN_FILE", tmp_path / "portal-token")
    fake = FakePortal(grant=False)
    try:
        kb = portal.PortalKeyboard()
        kb.ensure()
        assert wait_for(lambda: kb.denied)
        assert not kb.available()
        assert "bienvenida" in kb.hint
        with pytest.raises(OSError):
            kb.combo(29, 47)
    finally:
        fake.close()
