"""Wayland desktops other than Plasma.

Wayland gives an app no global shortcut of its own, no way to place its window and no way to stay
open without the keyboard, so on these desktops:

- the shortcut is a keybinding of the desktop itself that runs `emojify` (GNOME: a custom shortcut in
  its settings; Sway and Hyprland: a binding added at runtime through their IPC, never written to the
  user's config). If the key is already used there, Emojify says so and leaves it alone;
- the picker takes the focus while it is open (you type in its search field as in any window); on
  Sway and Hyprland a window rule makes it float next to the pointer, GNOME places it itself;
- after choosing, the picker closes, the desktop gives the focus back to the chat and Emojify pastes:
  Ctrl+V through the Wayland virtual keyboard (Sway, Hyprland and other wlroots compositors) or
  Emojify's uinput keyboard (any desktop, needs the udev rule from install.sh). Where neither exists
  (GNOME without the rule) the emoji stays on the clipboard and Emojify says so: it is never lost in
  silence. Data-control (wlroots) lets Emojify put your clipboard back afterwards; GNOME has no such
  protocol, so there the emoji stays on the clipboard.
"""

from __future__ import annotations

import ctypes
import ctypes.util
import json
import os
import re
import shutil
import socket
import struct
import time

from .debug import log
from .desktop import Desktop, in_thread, run
from .i18n import _

GNOME_MEDIA_KEYS = "org.gnome.settings-daemon.plugins.media-keys"
GNOME_CUSTOM_PATH = "/org/gnome/settings-daemon/plugins/media-keys/custom-keybindings/emojify/"
GNOME_KEY_SCHEMAS = ("org.gnome.desktop.wm.keybindings", "org.gnome.shell.keybindings", "org.gnome.mutter.keybindings",
                     "org.gnome.mutter.wayland.keybindings", GNOME_MEDIA_KEYS)
PICKER_TITLE = "Emojify Picker"


# -- key names -------------------------------------------------------------------------

def _xkb_name(keysym: int) -> str:
    try:
        lib = ctypes.CDLL(ctypes.util.find_library("xkbcommon") or "libxkbcommon.so.0")
    except OSError:
        return {0x2e: "period", 0x2c: "comma", 0x20: "space", 0x3b: "semicolon"}.get(keysym, chr(keysym) if keysym < 0x7f else "")
    lib.xkb_keysym_get_name.argtypes = [ctypes.c_uint32, ctypes.c_char_p, ctypes.c_size_t]
    buf = ctypes.create_string_buffer(64)
    n = lib.xkb_keysym_get_name(keysym, buf, 64)
    return buf.value.decode() if n > 0 else ""


def parse_sequence(sequence: str) -> tuple[set[str], str]:
    """Qt "Meta+Ctrl+." → ({"super", "ctrl"}, "period") (xkb key name)."""
    from PySide6.QtGui import QKeySequence

    from .x11 import keysym_for

    seq = QKeySequence(sequence)
    if not seq.count():
        return set(), ""
    combo = seq[0]
    mods = set()
    from PySide6.QtCore import Qt

    m = combo.keyboardModifiers()
    for flag, name in ((Qt.KeyboardModifier.MetaModifier, "super"), (Qt.KeyboardModifier.ControlModifier, "ctrl"),
                       (Qt.KeyboardModifier.AltModifier, "alt"), (Qt.KeyboardModifier.ShiftModifier, "shift")):
        if m & flag:
            mods.add(name)
    sym = keysym_for(combo.key())
    return mods, (_xkb_name(sym) if sym else "")


def gtk_accel(sequence: str) -> str:
    mods, key = parse_sequence(sequence)
    names = {"super": "<Super>", "ctrl": "<Control>", "alt": "<Alt>", "shift": "<Shift>"}
    return "".join(names[m] for m in ("super", "ctrl", "alt", "shift") if m in mods) + key if key else ""


EVDEV_KEYS = {"period": "KEY_DOT", "comma": "KEY_COMMA", "semicolon": "KEY_SEMICOLON", "space": "KEY_SPACE",
              "slash": "KEY_SLASH", "minus": "KEY_MINUS", "equal": "KEY_EQUAL", "apostrophe": "KEY_APOSTROPHE"}


def config_lines(sequence: str, compositor: str) -> dict[str, str]:
    """The exact config text for compositors whose shortcuts live in a file (never edited by Emojify)."""
    mods, key = parse_sequence(sequence)
    order = [m for m in ("super", "ctrl", "alt", "shift") if m in mods]
    if compositor == "niri":
        names = {"super": "Super", "ctrl": "Ctrl", "alt": "Alt", "shift": "Shift"}
        combo = "+".join([names[m] for m in order] + [key.capitalize()])
        return {"line": f'{combo} {{ spawn "emojify"; }}',
                "rule": 'window-rule { match app-id="^emojify$"; open-floating true; }'}
    if compositor == "labwc":
        names = {"super": "W", "ctrl": "C", "alt": "A", "shift": "S"}
        combo = "-".join([names[m] for m in order] + [key])
        return {"line": f'<keybind key="{combo}"><action name="Execute" command="emojify"/></keybind>'}
    if compositor == "wayfire":
        names = {"super": "<super>", "ctrl": "<ctrl>", "alt": "<alt>", "shift": "<shift>"}
        evdev = EVDEV_KEYS.get(key, f"KEY_{key.upper()}")
        return {"line": f"binding_emojify = {' '.join(names[m] for m in order)} {evdev}",
                "line2": "command_emojify = emojify"}
    return {}


def gvariant_str(value: str) -> str:
    return "'" + value.replace("\\", "\\\\").replace("'", "\\'") + "'"


def _norm_accel(accel: str) -> tuple[frozenset[str], str]:
    """'<Super>period' / '<Primary><Alt>t' → ({'super'}, 'period')."""
    mods = set()
    alias = {"primary": "ctrl", "control": "ctrl", "ctl": "ctrl", "ctrl": "ctrl", "super": "super", "mod4": "super",
             "alt": "alt", "mod1": "alt", "shift": "shift", "meta": "super"}
    for m in re.findall(r"<([^>]+)>", accel):
        mods.add(alias.get(m.lower(), m.lower()))
    return frozenset(mods), re.sub(r"<[^>]+>", "", accel).lower()


# -- minimal Wayland client (virtual keyboard) ---------------------------------------------

class _Wl:
    def __init__(self) -> None:
        name = os.environ.get("WAYLAND_DISPLAY")
        if not name:
            raise OSError("no Wayland session")
        path = name if os.path.isabs(name) else os.path.join(os.environ["XDG_RUNTIME_DIR"], name)
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM | socket.SOCK_CLOEXEC)
        self.sock.connect(path)
        self.next_id = 2
        self.globals: dict[str, tuple[int, int]] = {}
        self.registry = self.new_id()
        self.send(1, 1, struct.pack("<I", self.registry))  # wl_display.get_registry
        self.roundtrip()

    def new_id(self) -> int:
        oid = self.next_id
        self.next_id += 1
        return oid

    def send(self, obj: int, op: int, payload: bytes = b"", fd: int | None = None) -> None:
        msg = struct.pack("<IHH", obj, op, 8 + len(payload)) + payload
        if fd is None:
            self.sock.sendall(msg)
        else:
            socket.send_fds(self.sock, [msg], [fd])

    @staticmethod
    def string(s: str) -> bytes:
        raw = s.encode() + b"\0"
        return struct.pack("<I", len(raw)) + raw + b"\0" * (-len(raw) % 4)

    def bind(self, interface: str, version: int) -> int:
        name, _ver = self.globals[interface]
        oid = self.new_id()
        self.send(self.registry, 0, struct.pack("<I", name) + self.string(interface) + struct.pack("<II", version, oid))
        return oid

    def roundtrip(self, timeout: float = 0.5) -> None:
        cb = self.new_id()
        self.send(1, 0, struct.pack("<I", cb))  # wl_display.sync
        buf = b""
        end = time.monotonic() + timeout
        self.sock.settimeout(timeout)
        while time.monotonic() < end:
            try:
                chunk = self.sock.recv(65536)
            except socket.timeout:
                break
            if not chunk:
                raise OSError("Wayland connection closed")
            buf += chunk
            while len(buf) >= 8:
                obj, op, size = struct.unpack_from("<IHH", buf)
                if len(buf) < size:
                    break
                body, buf = buf[8:size], buf[size:]
                if obj == self.registry and op == 0:  # global(name, interface, version)
                    (gname,) = struct.unpack_from("<I", body)
                    (n,) = struct.unpack_from("<I", body, 4)
                    iface = body[8:8 + n - 1].decode()
                    (ver,) = struct.unpack_from("<I", body, 8 + ((n + 3) & ~3))
                    self.globals[iface] = (gname, ver)
                elif obj == 1 and op == 0:  # wl_display.error
                    raise OSError("Wayland protocol error")
                elif obj == cb:
                    return

    def close(self) -> None:
        try:
            self.sock.close()
        except OSError:
            pass


class VirtualKeyboard:
    """Ctrl+V through zwp_virtual_keyboard_v1 (Sway, Hyprland, labwc, Wayfire, niri...): no permissions needed."""

    MANAGER = "zwp_virtual_keyboard_manager_v1"

    def __init__(self) -> None:
        self._wl: _Wl | None = None
        self._kb = 0
        self._mods: dict[int, int] = {}
        try:
            wl = _Wl()
            if self.MANAGER not in wl.globals or "wl_seat" not in wl.globals:
                wl.close()
                raise OSError("no virtual keyboard protocol")
            seat = wl.bind("wl_seat", 1)
            manager = wl.bind(self.MANAGER, 1)
            kb = wl.new_id()
            wl.send(manager, 0, struct.pack("<II", seat, kb))  # create_virtual_keyboard
            keymap, masks = self._keymap()
            fd = os.memfd_create("emojify-keymap", os.MFD_CLOEXEC)
            os.write(fd, keymap)
            wl.send(kb, 0, struct.pack("<II", 1, len(keymap)), fd=fd)  # keymap(xkb_v1, fd, size)
            os.close(fd)
            wl.roundtrip()
            self._wl, self._kb, self._mods = wl, kb, masks
            log("Wayland virtual keyboard ready")
        except (OSError, KeyError, AttributeError) as exc:
            log("Wayland virtual keyboard unavailable:", exc)

    @staticmethod
    def _keymap() -> tuple[bytes, dict[int, int]]:
        """US keymap (Ctrl+V must be the V key whatever the user's layout) and the modifier masks."""
        from .keygrab import _RuleNames

        lib = ctypes.CDLL(ctypes.util.find_library("xkbcommon") or "libxkbcommon.so.0")
        lib.xkb_context_new.restype = ctypes.c_void_p
        lib.xkb_keymap_new_from_names.restype = ctypes.c_void_p
        lib.xkb_keymap_new_from_names.argtypes = [ctypes.c_void_p, ctypes.POINTER(_RuleNames), ctypes.c_int]
        lib.xkb_keymap_get_as_string.restype = ctypes.c_void_p
        lib.xkb_keymap_get_as_string.argtypes = [ctypes.c_void_p, ctypes.c_int]
        lib.xkb_keymap_mod_get_index.restype = ctypes.c_uint32
        lib.xkb_keymap_mod_get_index.argtypes = [ctypes.c_void_p, ctypes.c_char_p]
        ctx = lib.xkb_context_new(0)
        names = _RuleNames(b"evdev", b"pc105", b"us", None, None)
        keymap = lib.xkb_keymap_new_from_names(ctx, ctypes.byref(names), 0)
        if not keymap:
            raise OSError("xkb keymap")
        ptr = lib.xkb_keymap_get_as_string(keymap, 1)
        text = ctypes.string_at(ptr) + b"\0"
        ctypes.CDLL(None).free(ctypes.c_void_p(ptr))
        masks = {}
        for code, name in ((29, b"Control"), (97, b"Control"), (42, b"Shift"), (54, b"Shift"), (56, b"Mod1")):
            idx = lib.xkb_keymap_mod_get_index(keymap, name)
            if idx < 32:
                masks[code] = 1 << idx
        return text, masks

    @property
    def own(self) -> bool:
        return self._wl is not None

    def available(self) -> bool:
        return self._wl is not None

    def combo(self, *codes: int) -> None:
        if self._wl is None:
            raise OSError("virtual keyboard unavailable")
        wl, kb = self._wl, self._kb
        depressed = 0
        stamp = int(time.monotonic() * 1000) & 0xffffffff
        try:
            for code, state in [(c, 1) for c in codes] + [(c, 0) for c in reversed(codes)]:
                wl.send(kb, 1, struct.pack("<III", stamp, code, state))  # key
                if code in self._mods:
                    depressed = depressed | self._mods[code] if state else depressed & ~self._mods[code]
                    wl.send(kb, 2, struct.pack("<IIII", depressed, 0, 0, 0))  # modifiers
            wl.roundtrip()
        except OSError:
            self._wl = None
            raise


# -- desktops ----------------------------------------------------------------------------

class WaylandDesktop(Desktop):
    """A Wayland compositor Emojify has no special support for."""

    id = "wayland"
    shortcut_kind = "manual"

    def __init__(self) -> None:
        super().__init__()
        self.shortcut_ok = False
        self.portal = None  # PortalKeyboard, when pasting goes through the RemoteDesktop portal

    def start_helpers(self) -> None:
        if self.portal is not None:
            self.portal.ensure(interactive=False)  # a remembered permission: no dialog

    def close(self) -> None:
        if self.portal is not None:
            self.portal.close()

    def keyboard(self):
        kb = VirtualKeyboard()
        if kb.available():
            return kb
        return self._portal_keyboard()

    def _portal_keyboard(self):
        """The RemoteDesktop portal when there is no virtual keyboard nor a usable uinput device."""
        from .insert import Keyboard
        from .portal import PortalKeyboard, portal_has_remote_desktop

        uinput = Keyboard()
        if uinput.available():
            return uinput  # install.sh's udev rule: no dialog needed
        if portal_has_remote_desktop():
            self.portal = PortalKeyboard()
            return self.portal
        return None

    def _register(self, sequence: str, exec_path: str) -> str | None:
        return None

    def shortcut_help(self, sequence: str) -> str:
        from .desktop import compositor

        which = compositor()
        lines = config_lines(sequence, which)
        if which == "niri":
            return _("En niri, añade dentro de binds en ~/.config/niri/config.kdl: {line} (la configuración de fábrica "
                     "usa Mod+Period para otra acción: cámbiala o elige otra tecla). Para que la ventana flote: {rule}"
                     ).format(**lines)
        if which == "labwc":
            return _("En labwc, añade dentro de <keyboard> en ~/.config/labwc/rc.xml: {line} y ejecuta "
                     "labwc --reconfigure.").format(**lines)
        if which == "wayfire":
            return _("En Wayfire, añade en la sección [command] de ~/.config/wayfire.ini: {line} y {line2}"
                     ).format(**lines)
        if which == "cosmic":
            return _("En COSMIC: Configuración → Teclado → Atajos de teclado → Atajos personalizados → Añadir, "
                     "con el comando {cmd}.").format(cmd="emojify")
        return super().shortcut_help(sequence)

    def _registered(self, result: str | None, sequence: str) -> list[tuple[str, str]]:
        """Records the outcome of _register and returns what to tell the user."""
        self.conflict = result or ""
        self.shortcut_ok = result == ""
        key = sequence.replace("Meta", "Super")
        if self.conflict:
            return [(_("Emojify: {key} está ocupado").format(key=key), self.shortcut_help(sequence))]
        if result is None:
            return [(_("Emojify: falta el atajo de teclado"), WaylandDesktop.shortcut_help(self, sequence))]
        return []

    def setup(self, first_run, cfg, exec_path, done) -> None:
        if first_run:
            done([(_("Emojify: falta el atajo de teclado"), self.shortcut_help(cfg.general.shortcut))])
        else:
            done([])

    def uses_systemd_session(self) -> bool:
        return bool(run("systemctl", "--user", "is-active", "graphical-session.target") or "").strip() == "active"

    def diagnostics(self, app) -> list[tuple[str, bool, str]]:
        keyboard_ok = app.inserter.keyboard.available()
        return [
            (_("Atajo global"), self.shortcut_ok, self.shortcut_help(app.cfg.general.shortcut)),
            (_("Pegado (teclado virtual)"), keyboard_ok,
             _("Este escritorio no ofrece teclado virtual: los emojis se copian y se pegan con Ctrl+V. "
               "Para que se peguen solos, vuelve a ejecutar install.sh.")),
            (_("Restaurar el portapapeles (data-control)"), bool(app.dc and app.dc.available),
             _("Este escritorio no lo permite: el emoji queda en el portapapeles.")),
        ]


class GnomeDesktop(WaylandDesktop):
    """GNOME on Wayland: a custom shortcut in GNOME's keyboard settings runs `emojify`."""

    id = "gnome"
    shortcut_kind = "compositor"

    def keyboard(self):
        # Mutter has no virtual keyboard protocol for apps: uinput (udev rule) or the RemoteDesktop portal.
        return self._portal_keyboard()

    def _gs(self, *args: str) -> str | None:
        return run("gsettings", *args)

    def _custom_list(self) -> list[str] | None:
        """The user's custom shortcuts, None if GNOME didn't answer: writing the list back would drop them."""
        raw = self._gs("get", GNOME_MEDIA_KEYS, "custom-keybindings")
        return None if raw is None else re.findall(r"'([^']+)'", raw)

    def shortcut_conflict(self, sequence: str) -> str:
        want = _norm_accel(gtk_accel(sequence))
        if not want[1]:
            return ""
        for schema in GNOME_KEY_SCHEMAS:
            for line in (self._gs("list-recursively", schema) or "").splitlines():
                parts = line.split(" ", 2)
                if len(parts) == 3 and any(_norm_accel(a) == want for a in re.findall(r"'([^']*)'", parts[2])):
                    return f"{parts[1]} ({schema.rsplit('.', 1)[-1]})"
        for path in self._custom_list() or []:
            if path == GNOME_CUSTOM_PATH:
                continue
            schema = f"{GNOME_MEDIA_KEYS}.custom-keybinding:{path}"
            binding = (self._gs("get", schema, "binding") or "").strip().strip("'")
            if binding and _norm_accel(binding) == want:
                return (self._gs("get", schema, "name") or path).strip().strip("'")
        return ""

    def get_shortcut(self) -> str:
        return ""

    def _register(self, sequence: str, exec_path: str) -> str | None:
        """Returns the conflict ("" = registered, None = can't register here)."""
        if shutil.which("gsettings") is None:
            return None
        conflict = self.shortcut_conflict(sequence)
        schema = f"{GNOME_MEDIA_KEYS}.custom-keybinding:{GNOME_CUSTOM_PATH}"
        if conflict:
            self._gs("set", schema, "binding", "''")
            return conflict
        paths = self._custom_list()
        if paths is None:
            return None
        if GNOME_CUSTOM_PATH not in paths:
            self._gs("set", GNOME_MEDIA_KEYS, "custom-keybindings", str(paths + [GNOME_CUSTOM_PATH]))
        self._gs("set", schema, "name", "'Emojify'")
        self._gs("set", schema, "command", gvariant_str(exec_path))
        self._gs("set", schema, "binding", gvariant_str(gtk_accel(sequence)))
        return ""

    def setup(self, first_run, cfg, exec_path, done) -> None:
        self._exec = exec_path
        sequence = cfg.general.shortcut

        in_thread(lambda: self._register(sequence, exec_path), lambda result: done(self._registered(result, sequence)))

    def set_shortcut(self, sequence: str) -> list[str]:
        self._registered(self._register(sequence, getattr(self, "_exec", "emojify")), sequence)
        return []

    def shortcut_help(self, sequence: str) -> str:
        key = sequence.replace("Meta", "Super")
        if self.conflict:
            return _("{key} ya lo usa «{who}» en GNOME. Elige otro atajo en Emojify o cámbialo en "
                     "Configuración → Teclado → Atajos.").format(key=key, who=self.conflict)
        return _("Emojify crea un atajo personalizado en Configuración → Teclado → Atajos que ejecuta: {cmd}").format(cmd="emojify")

    def unsetup(self) -> str:
        current = self._custom_list()
        if current is not None:
            paths = [p for p in current if p != GNOME_CUSTOM_PATH]
            self._gs("set", GNOME_MEDIA_KEYS, "custom-keybindings", str(paths) if paths else "@as []")
        for key in ("name", "command", "binding"):
            self._gs("reset", f"{GNOME_MEDIA_KEYS}.custom-keybinding:{GNOME_CUSTOM_PATH}", key)
        return "Atajo de GNOME eliminado."

    def uses_systemd_session(self) -> bool:
        return True


class SwayDesktop(WaylandDesktop):
    """Sway: binding and window rule added at runtime with swaymsg (the config file is never touched)."""

    id = "sway"
    shortcut_kind = "compositor"

    def _msg(self, *args: str) -> str | None:
        return run("swaymsg", *args)

    @staticmethod
    def sway_combo(sequence: str) -> str:
        mods, key = parse_sequence(sequence)
        names = {"super": "Mod4", "ctrl": "Ctrl", "alt": "Mod1", "shift": "Shift"}
        return "+".join([names[m] for m in ("super", "ctrl", "alt", "shift") if m in mods] + [key]) if key else ""

    def shortcut_conflict(self, sequence: str) -> str:
        raw = self._msg("-t", "get_config", "--raw")
        if not raw:
            return ""
        try:
            text = json.loads(raw).get("config", "")
        except ValueError:
            return ""
        variables = dict(re.findall(r"^\s*set\s+(\$\S+)\s+(\S+)", text, re.M))
        want = self._norm(self.sway_combo(sequence))
        for flags_key, command in re.findall(r"^\s*bindsym\s+((?:--\S+\s+)*\S+)\s+(.+)$", text, re.M):
            key = flags_key.split()[-1]
            for var, value in variables.items():
                key = key.replace(var, value)
            if self._norm(key) == want and "emojify" not in command.lower():
                return command.strip()
        return ""

    @staticmethod
    def _norm(combo: str) -> tuple[frozenset[str], str]:
        alias = {"mod4": "super", "super": "super", "ctrl": "ctrl", "control": "ctrl", "mod1": "alt", "alt": "alt",
                 "shift": "shift"}
        parts = combo.lower().split("+")
        return frozenset(alias.get(p, p) for p in parts[:-1]), parts[-1]

    def _register(self, sequence: str, exec_path: str) -> str:
        if shutil.which("swaymsg") is None:
            return None
        conflict = self.shortcut_conflict(sequence)
        if conflict:
            return conflict
        combo = self.sway_combo(sequence)
        prev = getattr(self, "_bound", "")
        if prev and prev != combo:
            self._msg("--", "unbindsym", prev)
        if exec_path.startswith('"'):
            exec_path = "env " + exec_path  # sway drops the quotes of a command that is a single word
        result = self._msg("--", "bindsym", "--no-repeat", combo, "exec", exec_path)
        log("sway bindsym", combo, exec_path, "->", (result or "failed").strip())
        self._bound = combo
        self._msg("--", f'for_window [app_id="emojify" title="^{PICKER_TITLE}"] floating enable, sticky enable, '
                  "border none, move position cursor")
        return ""

    def setup(self, first_run, cfg, exec_path, done) -> None:
        self._exec = exec_path
        sequence = cfg.general.shortcut

        in_thread(lambda: self._register(sequence, exec_path), lambda result: done(self._registered(result, sequence)))

    def set_shortcut(self, sequence: str) -> list[str]:
        self._registered(self._register(sequence, getattr(self, "_exec", "emojify")), sequence)
        return []

    def shortcut_help(self, sequence: str) -> str:
        if self.conflict:
            return _("{key} ya está en tu configuración de Sway ({who}). Elige otro atajo en Emojify o añade "
                     "a tu config: bindsym {combo} exec emojify").format(
                key=sequence.replace("Meta", "Super"), who=self.conflict, combo=self.sway_combo(sequence))
        return _("Emojify añade el atajo al iniciar. Para tenerlo siempre, pon en tu config: bindsym {combo} exec emojify").format(
            combo=self.sway_combo(sequence))

    def window_class(self) -> str:
        raw = self._msg("-t", "get_tree", "--raw")
        if not raw:
            return ""
        try:
            tree = json.loads(raw)
        except ValueError:
            return ""
        stack = [tree]
        while stack:
            node = stack.pop()
            if node.get("focused"):
                props = node.get("window_properties") or {}
                return node.get("app_id") or props.get("instance") or props.get("class") or ""
            stack.extend(node.get("nodes", []) + node.get("floating_nodes", []))
        return ""


class HyprlandDesktop(WaylandDesktop):
    """Hyprland: binding and window rules added at runtime with hyprctl (the config file is never touched)."""

    id = "hyprland"
    shortcut_kind = "compositor"
    MOD_BITS = {"shift": 1, "ctrl": 4, "alt": 8, "super": 64}

    def _ctl(self, *args: str) -> str | None:
        return run("hyprctl", *args)

    def _parts(self, sequence: str) -> tuple[int, str, str]:
        mods, key = parse_sequence(sequence)
        mask = sum(self.MOD_BITS[m] for m in mods)
        names = " ".join(m.upper().replace("CTRL", "CTRL") for m in ("super", "ctrl", "alt", "shift") if m in mods)
        return mask, key, names

    def shortcut_conflict(self, sequence: str) -> str:
        mask, key, _names = self._parts(sequence)
        try:
            binds = json.loads(self._ctl("binds", "-j") or "[]")
        except ValueError:
            return ""
        for b in binds:
            if b.get("modmask") == mask and str(b.get("key", "")).lower() == key.lower() and "emojify" not in str(b.get("arg", "")).lower():
                return f"{b.get('dispatcher', '')} {b.get('arg', '')}".strip()
        return ""

    def _register(self, sequence: str, exec_path: str) -> str:
        if shutil.which("hyprctl") is None:
            return None
        conflict = self.shortcut_conflict(sequence)
        if conflict:
            return conflict
        mask, key, names = self._parts(sequence)
        prev = getattr(self, "_bound", None)
        if prev and prev != (names, key):
            self._ctl("keyword", "unbind", f"{prev[0]},{prev[1]}")
        result = self._ctl("keyword", "bind", f"{names},{key},exec,{exec_path}")
        log("hyprland bind", names, key, exec_path, "->", (result or "failed").strip())
        self._bound = (names, key)
        match = f"class:^(emojify)$, title:^({PICKER_TITLE})"
        for rule in ("float", "pin", "move cursor -50% -50%", "noborder"):
            # Hyprland renamed windowrulev2 to windowrule in 0.48; try both.
            if (self._ctl("keyword", "windowrule", f"{rule}, {match}") or "").strip() != "ok":
                self._ctl("keyword", "windowrulev2", f"{rule}, {match}")
        return ""

    setup = SwayDesktop.setup
    set_shortcut = SwayDesktop.set_shortcut

    def shortcut_help(self, sequence: str) -> str:
        _mask, key, names = self._parts(sequence)
        if self.conflict:
            return _("{key} ya está en tu configuración de Hyprland ({who}). Elige otro atajo en Emojify o añade "
                     "a tu config: bind = {names}, {k}, exec, emojify").format(
                key=sequence.replace("Meta", "Super"), who=self.conflict, names=names, k=key)
        return _("Emojify añade el atajo al iniciar. Para tenerlo siempre, pon en tu config: bind = {names}, {k}, exec, emojify").format(
            names=names, k=key)

    def window_class(self) -> str:
        try:
            return str(json.loads(self._ctl("activewindow", "-j") or "{}").get("class", ""))
        except ValueError:
            return ""


class RiverDesktop(WaylandDesktop):
    """river: mapping and float rule added at runtime with riverctl (init file never touched)."""

    id = "river"
    shortcut_kind = "compositor"

    @staticmethod
    def river_parts(sequence: str) -> tuple[str, str]:
        mods, key = parse_sequence(sequence)
        names = {"super": "Super", "ctrl": "Control", "alt": "Alt", "shift": "Shift"}
        return "+".join(names[m] for m in ("super", "ctrl", "alt", "shift") if m in mods) or "None", key

    def _register(self, sequence: str, exec_path: str) -> str | None:
        if shutil.which("riverctl") is None:
            return None
        mods, key = self.river_parts(sequence)
        prev = getattr(self, "_bound", None)
        if prev and prev != (mods, key):
            run("riverctl", "unmap", "normal", *prev)
        if run("riverctl", "map", "normal", mods, key, "spawn", exec_path) is None:
            return None
        log("river map", mods, key, exec_path)
        self._bound = (mods, key)
        # river 0.3 has rules; older releases had float filters.
        if run("riverctl", "rule-add", "-app-id", "emojify", "float") is None:
            run("riverctl", "float-filter-add", "app-id", "emojify")
        return ""

    setup = SwayDesktop.setup
    set_shortcut = SwayDesktop.set_shortcut

    def shortcut_help(self, sequence: str) -> str:
        mods, key = self.river_parts(sequence)
        return _("Emojify añade el atajo al iniciar. Para tenerlo siempre, pon en tu init de river: "
                 "riverctl map normal {mods} {key} spawn emojify").format(mods=mods, key=key)
