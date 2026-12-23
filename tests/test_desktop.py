"""Desktop detection and the parts of the desktop backends that don't need a real desktop."""

import json

import pytest
from PySide6.QtWidgets import QApplication

from emojify import desktop, wayland, x11
from emojify.config import Config

APP = QApplication.instance() or QApplication([])

DESKTOP_VARS = ("XDG_CURRENT_DESKTOP", "XDG_SESSION_DESKTOP", "DESKTOP_SESSION", "KDE_FULL_SESSION",
                "WAYLAND_DISPLAY", "XDG_SESSION_TYPE", "SWAYSOCK", "HYPRLAND_INSTANCE_SIGNATURE")


@pytest.mark.parametrize("env, expected", [
    ({"XDG_CURRENT_DESKTOP": "KDE", "WAYLAND_DISPLAY": "wayland-0"}, "kde"),
    ({"XDG_CURRENT_DESKTOP": "KDE", "XDG_SESSION_TYPE": "x11"}, "kde"),
    ({"XDG_CURRENT_DESKTOP": "X-Cinnamon", "XDG_SESSION_TYPE": "x11"}, "x11"),
    ({"XDG_CURRENT_DESKTOP": "XFCE"}, "x11"),
    ({"XDG_CURRENT_DESKTOP": "ubuntu:GNOME", "XDG_SESSION_TYPE": "x11"}, "x11"),
    ({"XDG_CURRENT_DESKTOP": "ubuntu:GNOME", "WAYLAND_DISPLAY": "wayland-0"}, "gnome"),
    ({"XDG_CURRENT_DESKTOP": "sway", "WAYLAND_DISPLAY": "wayland-1", "SWAYSOCK": "/run/s"}, "sway"),
    ({"XDG_CURRENT_DESKTOP": "Hyprland", "WAYLAND_DISPLAY": "wayland-1"}, "hyprland"),
    ({"XDG_CURRENT_DESKTOP": "niri", "WAYLAND_DISPLAY": "wayland-1"}, "wayland"),
    ({"XDG_CURRENT_DESKTOP": "river", "WAYLAND_DISPLAY": "wayland-1"}, "river"),
])
def test_detect(monkeypatch, env, expected):
    for var in DESKTOP_VARS:
        monkeypatch.delenv(var, raising=False)
    for k, v in env.items():
        monkeypatch.setenv(k, v)
    assert desktop.detect() == expected


def test_pretty_name(monkeypatch):
    for var in DESKTOP_VARS:
        monkeypatch.delenv(var, raising=False)
    monkeypatch.setenv("XDG_CURRENT_DESKTOP", "X-Cinnamon")
    monkeypatch.setenv("XDG_SESSION_TYPE", "x11")
    assert desktop.pretty_name() == "Cinnamon (X11)"


@pytest.mark.parametrize("seq, accel, sway", [
    ("Meta+.", "<Super>period", "Mod4+period"),
    ("Ctrl+Alt+E", "<Control><Alt>e", "Ctrl+Mod1+e"),
    ("Meta+Shift+Space", "<Super><Shift>space", "Mod4+Shift+space"),
])
def test_shortcut_names(seq, accel, sway):
    assert wayland.gtk_accel(seq) == accel
    assert wayland.SwayDesktop.sway_combo(seq) == sway


def test_x11_keysyms():
    from PySide6.QtCore import Qt

    assert x11.keysym_for(Qt.Key.Key_Period) == 0x2e
    assert x11.keysym_for(Qt.Key.Key_E) == ord("e")
    assert x11.keysym_for(Qt.Key.Key_F1) == 0xffbe
    assert x11.keysym_for(Qt.Key.Key_Space) == 0x20
    assert x11.x_modifiers(Qt.KeyboardModifier.MetaModifier | Qt.KeyboardModifier.ControlModifier) == x11.MOD4 | x11.CONTROL


def test_gnome_conflict(monkeypatch):
    g = wayland.GnomeDesktop()
    listing = {
        "org.gnome.desktop.wm.keybindings": "org.gnome.desktop.wm.keybindings switch-input-source ['<Super>period', '<Super>space']\n"
                                            "org.gnome.desktop.wm.keybindings close ['<Alt>F4']",
    }

    def gs(*args):
        if args[0] == "list-recursively":
            return listing.get(args[1], "")
        if args[:2] == ("get", wayland.GNOME_MEDIA_KEYS):
            return "@as []"
        return ""

    monkeypatch.setattr(g, "_gs", gs)
    assert "switch-input-source" in g.shortcut_conflict("Meta+.")
    assert g.shortcut_conflict("Meta+,") == ""


def test_sway_conflict(monkeypatch):
    s = wayland.SwayDesktop()
    config = "set $mod Mod4\nbindsym $mod+period exec rofi -show emoji\nbindsym --release $mod+comma exec true\n"
    monkeypatch.setattr(s, "_msg", lambda *a: json.dumps({"config": config}) if "get_config" in a else "")
    assert "rofi" in s.shortcut_conflict("Meta+.")
    assert s.shortcut_conflict("Meta+,") == "exec true"
    assert s.shortcut_conflict("Ctrl+Alt+E") == ""


def test_hyprland_conflict(monkeypatch):
    h = wayland.HyprlandDesktop()
    binds = [{"modmask": 64, "key": "period", "dispatcher": "exec", "arg": "wofi-emoji"},
             {"modmask": 64, "key": "comma", "dispatcher": "exec", "arg": "emojify"}]
    monkeypatch.setattr(h, "_ctl", lambda *a: json.dumps(binds))
    assert "wofi-emoji" in h.shortcut_conflict("Meta+.")
    assert h.shortcut_conflict("Meta+,") == ""  # our own binding


def test_compositor_config_lines():
    assert wayland.config_lines("Meta+.", "niri")["line"] == 'Super+Period { spawn "emojify"; }'
    assert wayland.config_lines("Meta+Ctrl+E", "labwc")["line"] == (
        '<keybind key="W-C-e"><action name="Execute" command="emojify"/></keybind>')
    assert wayland.config_lines("Meta+.", "wayfire")["line"] == "binding_emojify = <super> KEY_DOT"
    assert wayland.RiverDesktop.river_parts("Meta+.") == ("Super", "period")


def test_compositor_help_names_the_file(monkeypatch):
    for var in DESKTOP_VARS + ("NIRI_SOCKET", "LABWC_PID", "WAYFIRE_SOCKET"):
        monkeypatch.delenv(var, raising=False)
    monkeypatch.setenv("WAYLAND_DISPLAY", "wayland-1")
    for name, needle in (("niri", "config.kdl"), ("labwc", "rc.xml"), ("Wayfire", "wayfire.ini"), ("COSMIC", "COSMIC")):
        monkeypatch.setenv("XDG_CURRENT_DESKTOP", name)
        assert needle in wayland.WaylandDesktop().shortcut_help("Meta+.")


def test_missing_tool_is_not_a_conflict():
    w = wayland.SwayDesktop()
    notes = w._registered(None, "Meta+.")
    assert w.conflict == "" and not w.shortcut_ok
    assert len(notes) == 1  # tells the user to bind it by hand


def test_x11_without_capture_says_so():
    d = x11.X11Desktop()
    d.capture = None  # no X connection or no libxkbcommon-x11: the shortcut can't work
    got = []
    d.setup(False, Config(), "/usr/bin/emojify", got.extend)
    assert len(got) == 1 and "libxkbcommon-x11" in got[0][1]


class _NoKeyboard:
    own = False

    def available(self):
        return False


class _FakeKeyboard:
    own = True

    def __init__(self):
        self.sent = []

    def available(self):
        return True

    def combo(self, *codes):
        self.sent.append(codes)


def test_inserter_copies_and_says_so_without_a_keyboard():
    from PySide6.QtGui import QGuiApplication

    from emojify.insert import Inserter

    ins = Inserter(Config(), keyboard=_NoKeyboard(), restore_ok=False)
    ins.keyboard = _NoKeyboard()  # no uinput either
    results = []
    ins.finished.connect(lambda ok, msg: results.append((ok, msg)))
    ins.insert("🎉", "", focused=True)
    assert results and results[0][0] is False and "Ctrl+V" in results[0][1]
    assert QGuiApplication.clipboard().text() == "🎉"
    QGuiApplication.clipboard().clear()  # offscreen Qt crashes at exit with clipboard data owned


def test_inserter_uses_the_desktop_keyboard_and_keeps_emoji_when_it_cant_restore():
    from emojify.insert import Inserter

    kb = _FakeKeyboard()
    ins = Inserter(Config(), keyboard=kb, restore_ok=False)
    assert ins.keyboard is kb
    assert ins._keep  # no clipboard without the focus: nothing to put back
    ins.snapshot()
    assert ins._saved is None and not ins._snapshotting


def test_terminal_class_with_instance_and_class():
    from emojify.insert import Inserter

    ins = Inserter.__new__(Inserter)
    ins.cfg = Config()
    assert ins._is_terminal("gnome-terminal-server|Gnome-terminal")
    assert ins._is_terminal("xfce4-terminal|Xfce4-terminal")
    assert not ins._is_terminal("firefox|firefox")


@pytest.mark.parametrize("layouts, variants, group, code", [
    ("us", "", 0, 47),        # QWERTY: V is KEY_V
    ("us", "dvorak", 0, 52),  # Dvorak: V is on the QWERTY "." key
    ("fr", "bepo", 0, 22),    # Bépo: V is on the QWERTY "U" key
    ("ru,us", ",", 0, 47),    # Cyrillic active: the Latin layout's V, which apps use for shortcuts
])
def test_paste_finds_v_in_the_users_layout(monkeypatch, layouts, variants, group, code):
    from emojify import keygrab

    conf = {"LayoutList": layouts, "VariantList": variants, "Model": "pc105", "Options": ""}
    monkeypatch.setattr(keygrab, "_kconfig", lambda _file, _group, key: conf.get(key, ""))
    assert keygrab.Xkb().keycode_for(0x76, group) == code
