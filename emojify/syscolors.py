"""The desktop's own colors, for the "System colors" theme.

- Plasma: the color scheme in kdeglobals (window, view, text, selection).
- GNOME, Cinnamon, Budgie and other portal desktops: light/dark and the accent color from the
  org.freedesktop.appearance portal settings, plus window and text colors from gtk.css (GTK 4, then GTK 3)
  when the user or the theme defined them there.
- Windows: Qt's palette, which carries the system accent and light/dark.

Whatever the desktop doesn't say stays None; theme.colors() fills it from the app palette.
"""

from __future__ import annotations

import os
import re
import sys
import threading
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Callable

from PySide6.QtGui import QColor

PORTAL = "org.freedesktop.portal.Desktop"
OBJ = "/org/freedesktop/portal/desktop"
SETTINGS = "org.freedesktop.portal.Settings"
APPEARANCE = "org.freedesktop.appearance"

# gtk.css color names, libadwaita's first, then the GTK 3 theme names.
GTK_NAMES = {
    "window": ("window_bg_color", "theme_bg_color"),
    "text": ("window_fg_color", "theme_fg_color"),
    "base": ("view_bg_color", "theme_base_color"),
    "accent": ("accent_bg_color", "theme_selected_bg_color"),
    "accent_text": ("accent_fg_color", "theme_selected_fg_color"),
}


@dataclass(frozen=True)
class Desktop:
    dark: bool | None = None  # None: the desktop has no preference
    window: QColor | None = None
    text: QColor | None = None
    base: QColor | None = None
    accent: QColor | None = None
    accent_text: QColor | None = None


def config_home() -> Path:
    return Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")


def gtk_css_files() -> list[Path]:
    return [config_home() / "gtk-4.0" / "gtk.css", config_home() / "gtk-3.0" / "gtk.css"]


_DEFINE = re.compile(r"@define-color\s+([\w-]+)\s+([^;]+);")
_RGB = re.compile(r"rgba?\(\s*([\d.]+%?)\s*,\s*([\d.]+%?)\s*,\s*([\d.]+%?)(?:\s*,\s*[\d.]+%?)?\s*\)")


def css_color(value: str, defined: dict[str, str] | None = None, depth: int = 0) -> QColor | None:
    """#rgb/#rrggbb, rgb()/rgba(), a color name, or @other_color."""
    value = value.strip()
    if value.startswith("@") and defined is not None and depth < 8:
        ref = defined.get(value[1:])
        return css_color(ref, defined, depth + 1) if ref else None
    m = _RGB.fullmatch(value)
    if m:
        def channel(s: str) -> int:
            return round(float(s[:-1]) * 2.55) if s.endswith("%") else round(float(s))
        return QColor(*(min(255, max(0, channel(g))) for g in m.groups()))
    if re.fullmatch(r"#[0-9a-fA-F]{3}|#[0-9a-fA-F]{6}|[a-zA-Z]+", value):
        c = QColor(value)
        return c if c.isValid() else None
    return None  # mix(), shade(), alpha()...: not ours to evaluate


def gtk_css_colors(files: list[Path] | None = None) -> dict[str, QColor]:
    """The colors gtk.css defines, by our role names. The first file that defines a role wins."""
    out: dict[str, QColor] = {}
    for path in files if files is not None else gtk_css_files():
        try:
            text = path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        text = re.sub(r"/\*.*?\*/", "", text, flags=re.S)
        defined = {name: value for name, value in _DEFINE.findall(text)}
        for role, names in GTK_NAMES.items():
            if role in out:
                continue
            for name in names:
                if name in defined and (c := css_color(defined[name], defined)) is not None:
                    out[role] = c
                    break
    return out


def accent_from_portal(value) -> QColor | None:
    """The portal's accent-color: (r, g, b) in 0..1; out of range means "no accent"."""
    try:
        r, g, b = (float(v) for v in value)
    except (TypeError, ValueError):
        return None
    if not all(0 <= v <= 1 for v in (r, g, b)):
        return None
    return QColor.fromRgbF(r, g, b)


def _portal_read(bus, key: str):
    try:
        return bus.call(PORTAL, OBJ, SETTINGS, "ReadOne", "ss", APPEARANCE, key, timeout=1)[0]
    except Exception:
        try:  # portals before version 2: Read, with the value wrapped in one more variant
            return bus.call(PORTAL, OBJ, SETTINGS, "Read", "ss", APPEARANCE, key, timeout=1)[0]
        except Exception:
            return None


def portal_appearance() -> tuple[bool | None, QColor | None]:
    if sys.platform == "win32":
        return None, None
    try:
        from . import dbusmini

        bus = dbusmini.session()
    except Exception:
        return None, None
    scheme = _portal_read(bus, "color-scheme")  # 0 no preference, 1 dark, 2 light
    dark = {1: True, 2: False}.get(scheme) if isinstance(scheme, int) else None
    return dark, accent_from_portal(_portal_read(bus, "accent-color"))


def kde_colors() -> Desktop | None:
    from PySide6.QtGui import QPalette

    from .ui import theme

    pal = theme.kde_palette()
    if pal is None:
        return None
    R = QPalette.ColorRole
    window = pal.color(R.Window)
    return Desktop(dark=window.lightness() < 128, window=window, text=pal.color(R.WindowText),
                   base=pal.color(R.Base), accent=pal.color(R.Highlight), accent_text=pal.color(R.HighlightedText))


def qt_colors() -> Desktop:
    """What Qt's own platform integration reports (Windows, and Linux desktops with a Qt platform theme)."""
    from PySide6.QtGui import QGuiApplication, QPalette

    from .ui import theme

    pal = QGuiApplication.palette()
    R = QPalette.ColorRole
    accent = pal.color(R.Accent) if hasattr(R, "Accent") else pal.color(R.Highlight)
    return Desktop(dark=theme.system_is_dark(), window=pal.color(R.Window), text=pal.color(R.WindowText),
                   base=pal.color(R.Base), accent=accent, accent_text=pal.color(R.HighlightedText))


def read() -> Desktop:
    if sys.platform == "win32":
        return qt_colors()
    desk = os.environ.get("XDG_CURRENT_DESKTOP", "").upper()
    if "KDE" in desk and (kde := kde_colors()) is not None:
        return kde
    dark, accent = portal_appearance()
    css = gtk_css_colors()
    found = Desktop(dark=dark, window=css.get("window"), text=css.get("text"), base=css.get("base"),
                    accent=accent or css.get("accent"), accent_text=None if accent else css.get("accent_text"))
    if found.window is not None and found.dark is None:
        found = replace(found, dark=found.window.lightness() < 128)
    return found


_cache: Desktop | None = None
_lock = threading.Lock()


def current() -> Desktop:
    global _cache
    with _lock:
        if _cache is None:
            _cache = read()
        return _cache


def invalidate() -> None:
    global _cache
    with _lock:
        _cache = None


def watch_portal(changed: Callable[[], None]) -> bool:
    """changed() (from a D-Bus thread) when the portal's appearance settings change. False without a portal."""
    if sys.platform == "win32":
        return False
    try:
        from . import dbusmini

        def on_signal(msg) -> None:
            if msg.body and msg.body[0] == APPEARANCE:
                invalidate()
                changed()

        dbusmini.session().subscribe(on_signal, interface=SETTINGS, member="SettingChanged", path=OBJ)
        return True
    except Exception:
        return False
