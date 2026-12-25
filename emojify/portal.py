"""Ctrl+V through the RemoteDesktop portal (GNOME on Wayland, and any desktop whose portal has it).

GNOME has no virtual-keyboard protocol, and a uinput keyboard needs a udev rule (root). The portal asks the
user once ("Allow remote interaction"); with a restore token the next sessions start without asking, where
the portal supports it (GNOME 46+ remembers the choice).
"""

from __future__ import annotations

import os
import secrets
import threading

from . import dbusmini, paths
from .debug import log
from .dbusmini import Variant

PORTAL = "org.freedesktop.portal.Desktop"
OBJ = "/org/freedesktop/portal/desktop"
RD = "org.freedesktop.portal.RemoteDesktop"
REQUEST = "org.freedesktop.portal.Request"
KEYBOARD = 1
PERSIST_UNTIL_REVOKED = 2
TOKEN_FILE = paths.DATA_DIR / "portal-token"
USER_WAIT_S = 180  # how long the permission dialog may stay open

# evdev codes Emojify sends -> X keysyms: the compositor finds them in the user's layout (Dvorak too).
KEYSYMS = {29: 0xffe3, 97: 0xffe4, 42: 0xffe1, 54: 0xffe2, 47: 0x76}


def portal_has_remote_desktop() -> bool:
    try:
        bus = dbusmini.session()
        bus.call(PORTAL, OBJ, "org.freedesktop.DBus.Properties", "Get", "ss", RD, "version", timeout=2)
        return True
    except (OSError, dbusmini.DBusError, TimeoutError) as exc:
        log("no RemoteDesktop portal:", exc)
        return False


class PortalKeyboard:
    """The Inserter's keyboard API: available(), own, combo(*evdev_codes); plus ensure() to ask for access."""

    own = True

    def __init__(self, on_change=None) -> None:
        self._session = ""
        self._starting = False
        self.denied = False
        self._on_change = on_change  # called (from a thread) when the session starts or ends
        self._waiters: dict[str, list] = {}
        self._subscribed = False

    # -- state --------------------------------------------------------------------------

    def available(self) -> bool:
        return bool(self._session)

    @property
    def remembered(self) -> bool:
        return TOKEN_FILE.exists()

    @property
    def hint(self) -> str:
        from .i18n import _

        if self._starting:
            return _("Copiado al portapapeles. Acepta el permiso de teclado que pide el sistema y Emojify "
                     "pegará solo desde el próximo emoji.")
        if self.denied:
            return _("Copiado al portapapeles: pégalo con Ctrl+V. No diste permiso de teclado a Emojify; "
                     "puedes darlo en la bienvenida (Ajustes → Acerca de → Ver la bienvenida).")
        return ""

    # -- session ------------------------------------------------------------------------

    def ensure(self, interactive: bool = True) -> None:
        """Starts the portal session in a thread. Without a saved token the portal shows its dialog, so
        `interactive=False` only restores a remembered permission."""
        if self._session or self._starting or (not interactive and not self.remembered):
            return
        self._starting = True
        threading.Thread(target=self._start, name="emojify-portal", daemon=True).start()

    def _request_path(self, bus: dbusmini.Bus, token: str) -> str:
        sender = bus.unique_name.lstrip(":").replace(".", "_")
        return f"{OBJ}/request/{sender}/{token}"

    def _on_response(self, msg: dbusmini.Message) -> None:
        waiter = self._waiters.pop(msg.path, None)
        if waiter is not None:
            waiter[1] = msg.body
            waiter[0].set()

    def _ask(self, bus: dbusmini.Bus, method: str, sig: str, *args, options: dict, wait: float = 30) -> dict:
        """Calls a portal method that answers through a Request object, and returns its results."""
        token = "emojify" + secrets.token_hex(6)
        path = self._request_path(bus, token)
        waiter: list = [threading.Event(), None]
        self._waiters[path] = waiter  # before the call: the answer may come right away
        bus.call(PORTAL, OBJ, RD, method, sig + "a{sv}", *args, {"handle_token": token, **options})
        if not waiter[0].wait(wait):
            self._waiters.pop(path, None)
            raise TimeoutError(f"{method}: no answer")
        code, results = waiter[1]
        if code != 0:
            raise PermissionError(f"{method}: {'cancelled' if code == 1 else 'failed'}")
        return results

    def _start(self) -> None:
        try:
            bus = dbusmini.session()
            if not self._subscribed:
                bus.subscribe(self._on_response, interface=REQUEST, member="Response")
                bus.subscribe(self._on_closed, interface="org.freedesktop.portal.Session", member="Closed")
                self._subscribed = True
            res = self._ask(bus, "CreateSession", "", options={"session_handle_token": "emojify" + secrets.token_hex(4)})
            session = res["session_handle"]
            opts = {"types": Variant("u", KEYBOARD), "persist_mode": Variant("u", PERSIST_UNTIL_REVOKED)}
            token = self._load_token()
            if token:
                opts["restore_token"] = token
            self._ask(bus, "SelectDevices", "o", session, options=opts)
            res = self._ask(bus, "Start", "os", session, "", options={}, wait=USER_WAIT_S)
            if not int(res.get("devices", KEYBOARD)) & KEYBOARD:
                raise PermissionError("keyboard not granted")
            if res.get("restore_token"):
                self._save_token(str(res["restore_token"]))
            self._session = session
            self.denied = False
            log("RemoteDesktop portal session started", "(remembered)" if token else "")
        except PermissionError as exc:
            log("RemoteDesktop portal:", exc)
            self.denied = True
            self._forget_token()
        except (OSError, KeyError, dbusmini.DBusError, TimeoutError) as exc:
            log("RemoteDesktop portal failed:", exc)
        finally:
            self._starting = False
            if self._on_change:
                self._on_change()

    def _on_closed(self, msg: dbusmini.Message) -> None:
        if msg.path == self._session:
            log("RemoteDesktop portal session closed")
            self._session = ""
            if self._on_change:
                self._on_change()

    def close(self) -> None:
        if self._session:
            try:
                dbusmini.session().call(PORTAL, self._session, "org.freedesktop.portal.Session", "Close", timeout=1)
            except (OSError, dbusmini.DBusError, TimeoutError):
                pass
            self._session = ""

    # -- keys -----------------------------------------------------------------------------

    def combo(self, *codes: int) -> None:
        if not self._session:
            self.ensure(interactive=False)
            raise OSError("RemoteDesktop portal session not started")
        bus = dbusmini.session()
        down: list[int] = []
        try:
            for code, state in [(c, 1) for c in codes] + [(c, 0) for c in reversed(codes)]:
                if state:
                    down.append(code)
                if code in KEYSYMS:
                    bus.call(PORTAL, OBJ, RD, "NotifyKeyboardKeysym", "oa{sv}iu", self._session, {},
                             KEYSYMS[code], state, timeout=2)
                else:
                    bus.call(PORTAL, OBJ, RD, "NotifyKeyboardKeycode", "oa{sv}iu", self._session, {},
                             code, state, timeout=2)
        except (OSError, dbusmini.DBusError, TimeoutError) as exc:
            session, self._session = self._session, ""
            # Ctrl may be down for the whole desktop: let it go and end the session, without waiting here.
            threading.Thread(target=self._let_go, args=(bus, session, down), daemon=True).start()
            raise OSError(str(exc)) from exc

    @staticmethod
    def _let_go(bus: dbusmini.Bus, session: str, down: list[int]) -> None:
        for code in reversed(down):
            try:
                bus.call(PORTAL, OBJ, RD, "NotifyKeyboardKeysym" if code in KEYSYMS else "NotifyKeyboardKeycode",
                         "oa{sv}iu", session, {}, KEYSYMS.get(code, code), 0, timeout=2)
            except (OSError, dbusmini.DBusError, TimeoutError):
                pass
        try:
            bus.call(PORTAL, session, "org.freedesktop.portal.Session", "Close", timeout=2)
        except (OSError, dbusmini.DBusError, TimeoutError):
            pass

    # -- remembered permission -------------------------------------------------------------

    @staticmethod
    def _load_token() -> str:
        try:
            return TOKEN_FILE.read_text().strip()
        except OSError:
            return ""

    @staticmethod
    def _save_token(token: str) -> None:
        try:
            TOKEN_FILE.parent.mkdir(parents=True, exist_ok=True)
            fd = os.open(TOKEN_FILE, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            with os.fdopen(fd, "w") as f:
                f.write(token)
        except OSError as exc:
            log("cannot save the portal token:", exc)

    @staticmethod
    def _forget_token() -> None:
        try:
            TOKEN_FILE.unlink()
        except OSError:
            pass
