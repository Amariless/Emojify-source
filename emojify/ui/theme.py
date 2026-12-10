"""Colors derived from the KDE palette (or a forced light/dark variant)."""

from __future__ import annotations

import configparser
import os
from dataclasses import dataclass
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QGuiApplication, QPalette


@dataclass(frozen=True)
class Colors:
    dark: bool
    window: QColor
    surface: QColor  # slightly raised areas (search field, preview)
    text: QColor
    muted: QColor
    accent: QColor
    accent_text: QColor
    hover: QColor
    selected: QColor
    border: QColor


def _mix(a: QColor, b: QColor, t: float) -> QColor:
    return QColor(
        round(a.red() + (b.red() - a.red()) * t),
        round(a.green() + (b.green() - a.green()) * t),
        round(a.blue() + (b.blue() - a.blue()) * t),
    )


def _with_alpha(c: QColor, alpha: int) -> QColor:
    c = QColor(c)
    c.setAlpha(alpha)
    return c


def system_is_dark() -> bool:
    hints = QGuiApplication.styleHints()
    scheme = hints.colorScheme()
    if scheme != Qt.ColorScheme.Unknown:
        return scheme == Qt.ColorScheme.Dark
    return QGuiApplication.palette().color(QPalette.ColorRole.Window).lightness() < 128


def colors(mode: str = "system", translucent: bool = False) -> Colors:
    pal = QGuiApplication.palette()
    accent = pal.color(QPalette.ColorRole.Highlight)  # Plasma maps the accent color to Highlight
    sys_dark = system_is_dark()
    dark = sys_dark if mode == "system" else mode == "dark"

    if dark == sys_dark:
        window = pal.color(QPalette.ColorRole.Window)
        text = pal.color(QPalette.ColorRole.WindowText)
        base = pal.color(QPalette.ColorRole.Base)
    elif dark:
        window, text, base = QColor("#202326"), QColor("#fcfcfc"), QColor("#141618")
    else:
        window, text, base = QColor("#f7f7f8"), QColor("#232629"), QColor("#ffffff")

    alpha = 226 if translucent else 255
    surface = _mix(window, base if dark else QColor("#ffffff"), 0.55)
    return Colors(
        dark=dark,
        window=_with_alpha(window, alpha),
        surface=_with_alpha(surface, 235 if translucent else 255),
        text=text,
        muted=_mix(text, window, 0.45),
        accent=accent,
        accent_text=pal.color(QPalette.ColorRole.HighlightedText),
        hover=_with_alpha(text, 22),
        selected=_with_alpha(accent, 70 if dark else 55),
        border=_with_alpha(text, 30 if dark else 22),
    )


def kdeglobals_path() -> Path:
    return Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "kdeglobals"


def _kde_color(value: str) -> QColor | None:
    value = value.strip()
    if value.startswith("#"):
        c = QColor(value)
        return c if c.isValid() else None
    parts = value.split(",")
    if len(parts) in (3, 4) and all(p.strip().isdigit() for p in parts):
        return QColor(*(int(p) for p in parts))
    return None


def kde_palette(path: Path | None = None) -> QPalette | None:
    """The palette of the Plasma color scheme in kdeglobals, read by us. The standalone Linux build
    has no Plasma integration, and Qt's own fallback reader only understands "r,g,b" colors, so
    schemes written as "#rrggbb" (Caelestia, matugen...) came out as Qt's default light grey."""
    ini = configparser.ConfigParser(interpolation=None, strict=False)
    ini.optionxform = str  # type: ignore[assignment,method-assign]
    try:
        ini.read(path or kdeglobals_path(), encoding="utf-8")
    except (configparser.Error, UnicodeDecodeError):
        return None

    def get(group: str, key: str) -> QColor | None:
        section = f"Colors:{group}"
        return _kde_color(ini.get(section, key, fallback="")) if ini.has_section(section) else None

    roles = {
        QPalette.ColorRole.Window: ("Window", "BackgroundNormal"),
        QPalette.ColorRole.WindowText: ("Window", "ForegroundNormal"),
        QPalette.ColorRole.Base: ("View", "BackgroundNormal"),
        QPalette.ColorRole.AlternateBase: ("View", "BackgroundAlternate"),
        QPalette.ColorRole.Text: ("View", "ForegroundNormal"),
        QPalette.ColorRole.PlaceholderText: ("View", "ForegroundInactive"),
        QPalette.ColorRole.Button: ("Button", "BackgroundNormal"),
        QPalette.ColorRole.ButtonText: ("Button", "ForegroundNormal"),
        QPalette.ColorRole.Highlight: ("Selection", "BackgroundNormal"),
        QPalette.ColorRole.HighlightedText: ("Selection", "ForegroundNormal"),
        QPalette.ColorRole.ToolTipBase: ("Tooltip", "BackgroundNormal"),
        QPalette.ColorRole.ToolTipText: ("Tooltip", "ForegroundNormal"),
        QPalette.ColorRole.Link: ("View", "ForegroundLink"),
        QPalette.ColorRole.LinkVisited: ("View", "ForegroundVisited"),
    }
    colors = {role: get(*where) for role, where in roles.items()}
    if any(colors[r] is None for r in (QPalette.ColorRole.Window, QPalette.ColorRole.WindowText,
                                       QPalette.ColorRole.Highlight)):
        return None  # no usable color scheme there
    pal = QPalette()
    for role, color in colors.items():
        if color is not None:
            pal.setColor(QPalette.ColorGroup.Active, role, color)
            pal.setColor(QPalette.ColorGroup.Inactive, role, color)
            pal.setColor(QPalette.ColorGroup.Disabled, role, color)
    muted = get("Window", "ForegroundInactive")
    if muted is not None:
        for role in (QPalette.ColorRole.WindowText, QPalette.ColorRole.Text, QPalette.ColorRole.ButtonText):
            pal.setColor(QPalette.ColorGroup.Disabled, role, muted)
    return pal
