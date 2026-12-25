"""Desktop integration: one backend per desktop, chosen once at start (`current()`).

Every backend answers the same short list of questions, so the rest of the app never asks which
desktop it runs on:

- global shortcut: who listens for it (KWin script, the app itself, the desktop's own keybinding that
  runs `emojify`) and whether the key is already taken (`shortcut_conflict`);
- position and focus: whether the app places the picker itself (`places_window`), whether the picker
  can stay open without taking the keyboard (`focus_free`), and whether the desktop can hand the
  keyboard to the chat and back while the picker stays open (`can_refocus`, KWin only);
- inserting text: the keyboard capture (`make_capture`) and the extra virtual keyboard (`keyboard`)
  this desktop offers; the clipboard works without the focus on X11 and through data-control on
  Wayland (`clipboard_without_focus`);
- notifications and autostart.

Backends: kde.py (Plasma, Wayland and X11), x11.py (any other X11 desktop), wayland.py (GNOME,
Sway, Hyprland and other compositors), win.py (Windows).
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import threading
from typing import Callable

from . import ICON_NAME, paths

WINDOWS = sys.platform == "win32"

AUTOSTART_FILE = paths._xdg("XDG_CONFIG_HOME", ".config") / "autostart" / "emojify.desktop"
SERVICE_UNIT = "emojify.service"


def session_type() -> str:
    """"windows", "wayland" or "x11"."""
    if WINDOWS:
        return "windows"
    if os.environ.get("WAYLAND_DISPLAY") or os.environ.get("XDG_SESSION_TYPE") == "wayland":
        return "wayland"
    return "x11"


def desktop_names() -> list[str]:
    raw = os.environ.get("XDG_CURRENT_DESKTOP") or os.environ.get("XDG_SESSION_DESKTOP") or os.environ.get("DESKTOP_SESSION") or ""
    return [n.strip().lower() for n in raw.replace(";", ":").split(":") if n.strip()]


def detect() -> str:
    """Backend id: windows | kde | x11 | gnome | sway | hyprland | river | wayland."""
    if WINDOWS:
        return "windows"
    names = desktop_names()
    if "kde" in names or os.environ.get("KDE_FULL_SESSION") == "true":
        return "kde"
    if session_type() == "x11":
        return "x11"
    if os.environ.get("HYPRLAND_INSTANCE_SIGNATURE") or "hyprland" in names:
        return "hyprland"
    if os.environ.get("SWAYSOCK") or "sway" in names:
        return "sway"
    if "gnome" in names or "ubuntu" in names or "unity" in names:
        return "gnome"
    if "river" in names:
        return "river"
    return "wayland"


def compositor() -> str:
    """Wayland compositors without their own backend, for the shortcut instructions:
    niri | labwc | wayfire | cosmic | "" (unknown)."""
    names = desktop_names()
    for name, env in (("niri", "NIRI_SOCKET"), ("labwc", "LABWC_PID"), ("wayfire", "WAYFIRE_SOCKET"), ("cosmic", "")):
        if name in names or (env and os.environ.get(env)):
            return name
    return ""


def pretty_name() -> str:
    """"Cinnamon (X11)", "GNOME (Wayland)"... for the welcome window and the diagnostics."""
    known = {"x-cinnamon": "Cinnamon", "cinnamon": "Cinnamon", "xfce": "XFCE", "mate": "MATE", "lxqt": "LXQt",
             "lxde": "LXDE", "gnome": "GNOME", "ubuntu": "Ubuntu", "kde": "Plasma", "sway": "Sway",
             "hyprland": "Hyprland", "budgie": "Budgie", "pantheon": "Pantheon", "cosmic": "COSMIC",
             "deepin": "Deepin", "unity": "Unity", "niri": "niri", "wayfire": "Wayfire", "labwc": "labwc",
             "river": "river"}
    if WINDOWS:
        return "Windows"
    names = desktop_names()
    name = next((known[n] for n in names if n in known), names[0].capitalize() if names else "Linux")
    return f"{name} ({'Wayland' if session_type() == 'wayland' else 'X11'})"


def quoted(path: str) -> str:
    """`path` ready for a command line: a shell, GNOME's shortcuts and the Exec key of .desktop files all
    take double quotes. An AppImage may be in a folder with spaces."""
    if re.fullmatch(r"[\w@+=:,./%-]+", path):
        return path
    return '"' + re.sub(r'(["\\$`])', r"\\\1", path) + '"'


def run(*cmd: str, timeout: float = 5) -> str | None:
    """stdout of a command, or None if it is missing or failed."""
    try:
        out = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return out.stdout if out.returncode == 0 else None


class _Bridge:
    """Runs a function in a thread and its callback back on the Qt event loop."""

    _obj = None

    @classmethod
    def start(cls, work: Callable[[], object], done: Callable[[object], None]) -> None:
        from PySide6.QtCore import QObject, Signal

        if cls._obj is None:
            class Relay(QObject):
                ready = Signal(object, object)

            cls._obj = Relay()
            cls._obj.ready.connect(lambda cb, result: cb(result))

        def body() -> None:
            try:
                result = work()
            except Exception as exc:  # a desktop tool failing must never take the app down
                from .debug import log

                log("desktop setup failed:", exc)
                result = None
            cls._obj.ready.emit(done, result)

        threading.Thread(target=body, name="emojify-desktop", daemon=True).start()


def in_thread(work: Callable[[], object], done: Callable[[object], None]) -> None:
    _Bridge.start(work, done)


class Desktop:
    """A Linux desktop Emojify knows nothing special about. Backends override what they can do."""

    id = "wayland"
    shortcut_kind = "manual"  # kwin | hook (the app itself) | compositor (the desktop runs `emojify`) | manual
    places_window = False  # the app moves the picker itself (else KWin or the compositor does)
    focus_free = False  # the picker can stay open without taking the keyboard from the chat
    can_refocus = False  # can give the keyboard to the chat and back while the picker stays open
    reports_activation = False  # tells the app when another window takes the focus

    def __init__(self) -> None:
        self.session = session_type()
        self.name = pretty_name()
        self.conflict = ""  # who else uses the configured shortcut ("" = nobody we know of)
        self.capture = None  # set by make_capture()

    # -- shortcut ------------------------------------------------------------------

    def setup(self, first_run: bool, cfg, exec_path: str, done: Callable[[list[tuple[str, str]]], None]) -> None:
        """Idempotent desktop setup at every start (shortcut, window rules...). Never blocks the UI:
        `done` gets the notifications to show, on the UI thread."""
        done([])

    def get_shortcut(self) -> str:
        """The shortcut the desktop really has for us, "" if it can't tell."""
        return ""

    def set_shortcut(self, sequence: str) -> list[str]:
        """Registers `sequence`. Returns what changed elsewhere (other actions that lost the key)."""
        return []

    def shortcut_conflict(self, sequence: str) -> str:
        """Who else uses `sequence` ("" = free or unknown)."""
        return ""

    def shortcut_help(self, sequence: str) -> str:
        """Shown when Emojify can't register the shortcut itself."""
        from .i18n import _

        return _("Crea un atajo en la configuración de teclado de tu escritorio que ejecute: {cmd}").format(cmd="emojify")

    # -- picker --------------------------------------------------------------------

    def window_class(self) -> str:
        """Class of the window that has the keyboard ("" if unknown): terminals paste with Ctrl+Shift+V."""
        return ""

    def make_capture(self, target):
        """Keyboard capture while the picker is open without the focus (None: not on this desktop)."""
        return None

    def keyboard(self):
        """Virtual keyboard for Ctrl+V when uinput/ydotool are not available (None: none)."""
        return None

    def clipboard_without_focus(self, dc) -> bool:
        return bool(dc is not None and dc.available)

    # -- system ----------------------------------------------------------------------

    def notify(self, summary: str, body: str = "", icon: str = ICON_NAME, timeout_ms: int = 4000) -> None:
        from .debug import log

        log("notify:", summary, "|", body)
        from . import dbusmini

        def send() -> None:  # in a thread: a slow or missing notification service must not freeze the UI
            if dbusmini.notify("Emojify", icon, summary, body, timeout_ms):
                return
            if shutil.which("notify-send"):  # no session bus reachable from here: libnotify may still manage
                try:
                    subprocess.run(["notify-send", "-a", "Emojify", "-i", icon, "-t", str(timeout_ms), "--",
                                    summary, body], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=10)
                except (OSError, subprocess.TimeoutExpired):
                    pass

        threading.Thread(target=send, name="emojify-notify", daemon=True).start()

    def uses_systemd_session(self) -> bool:
        """The session starts graphical-session.target (Plasma, GNOME): the systemd unit works.
        Cinnamon, XFCE, MATE and most window managers don't, so they get an XDG autostart entry."""
        return False

    def _systemd_unit_exists(self) -> bool:
        out = run("systemctl", "--user", "list-unit-files", SERVICE_UNIT, "--no-legend")
        return bool(out and SERVICE_UNIT in out)

    def set_autostart(self, enabled: bool, exec_path: str) -> None:
        if self.uses_systemd_session() and self._systemd_unit_exists():
            run("systemctl", "--user", "enable" if enabled else "disable", SERVICE_UNIT)
            AUTOSTART_FILE.unlink(missing_ok=True)
            return
        if self._systemd_unit_exists():
            run("systemctl", "--user", "disable", SERVICE_UNIT)  # would never start here
        if enabled:
            paths.write_atomic(
                AUTOSTART_FILE,
                f"[Desktop Entry]\nType=Application\nName=Emojify\nIcon={ICON_NAME}\n"
                f"Exec={exec_path.replace('%', '%%')} --daemon\nX-KDE-autostart-phase=2\nX-GNOME-Autostart-enabled=true\nNoDisplay=true\n",
            )
        else:
            AUTOSTART_FILE.unlink(missing_ok=True)

    def start_helpers(self) -> None:
        """Older installs pasted through ydotoold."""

    def diagnostics(self, app) -> list[tuple[str, bool, str]]:
        return []

    def unsetup(self) -> str:
        """Removes the desktop integration (`emojify --unsetup`). Returns a line for the user."""
        return ""

    def close(self) -> None:
        pass


def input_access_hint() -> str:
    """How to give the session keyboard access (the udev rule) for this kind of install."""
    from .appupdate import install_kind
    from .i18n import _

    if install_kind() in ("appimage", "deb", "rpm"):
        return _("Ejecuta «emojify --input-access» en una terminal: explica qué acceso da y lo instala.")
    return _("Vuelve a ejecutar install.sh: da a tu sesión acceso al teclado.")


def integrate_appimage() -> bool:
    """Run from an AppImage: menu entry, icon and D-Bus activation pointing at the AppImage file, written
    from the AppImage's own copies. Rewritten when the file moves. True if something changed."""
    image, appdir = os.environ.get("APPIMAGE"), os.environ.get("APPDIR")
    if WINDOWS or not image or not appdir:
        return False
    data = paths._xdg("XDG_DATA_HOME", ".local/share")
    quoted = '"' + image.replace('"', '\\"') + '"' if " " in image else image
    changed = False

    def put(dest, content: bytes) -> None:
        nonlocal changed
        try:
            if dest.exists() and dest.read_bytes() == content:
                return
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(content)
            changed = True
        except OSError:
            pass

    from pathlib import Path

    src = Path(appdir)
    try:
        entry = (src / "emojify.desktop").read_text(encoding="utf-8")
        entry = entry.replace("Exec=emojify", f"Exec={quoted}")
        put(data / "applications" / "emojify.desktop", entry.encode())
        put(data / "icons" / "hicolor" / "256x256" / "apps" / "emojify-app.png", (src / "emojify-app.png").read_bytes())
    except OSError:
        pass
    put(data / "dbus-1" / "services" / "org.emojify.Emojify.service",
        f"[D-BUS Service]\nName=org.emojify.Emojify\nExec={quoted} --daemon\n".encode())
    return changed


def null_capture():
    """Stand-in where the picker can't stay open without the focus (it reads the keys itself)."""
    from PySide6.QtCore import QObject, Signal

    class NullCapture(QObject):
        shortcut = Signal()
        system_key = Signal()
        outside_click = Signal()
        grabbed_changed = Signal(bool)
        available = False
        grabbed = False

        def set_shortcut(self, shortcut: str) -> None:
            pass

        def start(self) -> None:
            pass

        def stop(self) -> None:
            pass

        def watch_pointer(self, on: bool) -> None:
            pass

        def close(self) -> None:
            pass

    return NullCapture()


_current: Desktop | None = None


def current() -> Desktop:
    global _current
    if _current is None:
        kind = detect()
        if kind == "windows":
            from .win import WinDesktop as cls
        elif kind == "kde":
            from .kde import KdeDesktop as cls
        elif kind == "x11":
            from .x11 import X11Desktop as cls
        else:
            from . import wayland

            cls = {"gnome": wayland.GnomeDesktop, "sway": wayland.SwayDesktop, "hyprland": wayland.HyprlandDesktop,
                   "river": wayland.RiverDesktop}.get(kind, wayland.WaylandDesktop)
        _current = cls()
    return _current


__all__ = ["WINDOWS", "Desktop", "current", "detect", "session_type", "pretty_name", "in_thread", "run"]
