"""The app's colors: its own light and dark palettes ("auto" follows the system's light/dark), or the
desktop's colors ("system"), with every text color checked for 4.5:1 against what it sits on."""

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
    focus: QColor  # keyboard focus ring: the accent, nudged until it stands out from the window


def mix(a: QColor, b: QColor, t: float) -> QColor:
    return QColor(
        round(a.red() + (b.red() - a.red()) * t),
        round(a.green() + (b.green() - a.green()) * t),
        round(a.blue() + (b.blue() - a.blue()) * t),
    )


def _with_alpha(c: QColor, alpha: int) -> QColor:
    c = QColor(c)
    c.setAlpha(alpha)
    return c


def luminance(c: QColor) -> float:
    def channel(v: int) -> float:
        x = v / 255
        return x / 12.92 if x <= 0.03928 else ((x + 0.055) / 1.055) ** 2.4

    return 0.2126 * channel(c.red()) + 0.7152 * channel(c.green()) + 0.0722 * channel(c.blue())


def contrast(a: QColor, b: QColor) -> float:
    """WCAG contrast ratio of two opaque colors."""
    hi, lo = sorted((luminance(a), luminance(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


def _muted(text: QColor, window: QColor) -> QColor:
    """Secondary text: as far toward the window as it can go while staying readable (4.5:1). Low-contrast
    color schemes get a muted tone close to the text instead of an unreadable one."""
    t = 0.40
    while t > 0.12 and contrast(mix(text, window, t), window) < 4.5:
        t -= 0.02
    return mix(text, window, t)


def _selected(accent: QColor, text: QColor, window: QColor, dark: bool) -> QColor:
    """Accent tint behind selected items, light enough to keep the text on it readable."""
    alpha = 70 if dark else 55
    while alpha > 40 and contrast(text, mix(window, accent, alpha / 255)) < 4.5:
        alpha -= 5
    return _with_alpha(accent, alpha)


def _focus(accent: QColor, window: QColor, dark: bool) -> QColor:
    """The accent, lightened (dark) or darkened (light) until it reaches 3:1 against the window."""
    c = QColor(accent)
    for _ in range(12):
        if contrast(c, window) >= 3:
            break
        c = c.lighter(112) if dark else c.darker(115)
    return c


def system_is_dark() -> bool:
    hints = QGuiApplication.styleHints()
    scheme = hints.colorScheme()
    if scheme != Qt.ColorScheme.Unknown:
        return scheme == Qt.ColorScheme.Dark
    return QGuiApplication.palette().color(QPalette.ColorRole.Window).lightness() < 128


@dataclass(frozen=True)
class Palette:
    window: QColor
    text: QColor
    base: QColor
    accent: QColor


# The app's own palettes. The light accent is a deeper blue so white text on it stays readable.
APP_DARK = Palette(QColor("#202326"), QColor("#fcfcfc"), QColor("#141618"), QColor("#3daee9"))
APP_LIGHT = Palette(QColor("#f7f7f8"), QColor("#232629"), QColor("#ffffff"), QColor("#1f6fb5"))
INK = (QColor("#ffffff"), QColor("#141618"))


def readable_on(bg: QColor, *preferred: QColor | None) -> QColor:
    """The first preferred color with 4.5:1 on bg, else white or near-black, whichever reads better."""
    for c in preferred:
        if c is not None and contrast(c, bg) >= 4.5:
            return c
    return max(INK, key=lambda c: contrast(c, bg))


def _resolve(mode: str) -> tuple[bool, QColor, QColor, QColor, QColor, QColor]:
    """dark, window, text, base, accent, accent text."""
    if mode == "system":
        from .. import syscolors

        d = syscolors.current()
        dark = d.window.lightness() < 128 if d.window is not None else (
            d.dark if d.dark is not None else system_is_dark())
        app = APP_DARK if dark else APP_LIGHT
        window = d.window or app.window
        text = readable_on(window, d.text, app.text)
        base = d.base or app.base
        accent = d.accent or app.accent
        return dark, window, text, base, accent, readable_on(accent, d.accent_text)
    dark = system_is_dark() if mode not in ("light", "dark") else mode == "dark"
    app = APP_DARK if dark else APP_LIGHT
    return dark, app.window, app.text, app.base, app.accent, readable_on(app.accent)


def colors(mode: str = "auto", translucent: bool = False) -> Colors:
    dark, window, text, base, accent, accent_text = _resolve(mode)
    alpha = 226 if translucent else 255
    surface = mix(window, base if dark else QColor("#ffffff"), 0.55)
    return Colors(
        dark=dark,
        window=_with_alpha(window, alpha),
        surface=_with_alpha(surface, 235 if translucent else 255),
        text=text,
        muted=_muted(text, window),
        accent=accent,
        accent_text=accent_text,
        hover=_with_alpha(text, 22),
        selected=_selected(accent, text, window, dark),
        border=_with_alpha(text, 30 if dark else 22),
        focus=_focus(accent, window, dark),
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
