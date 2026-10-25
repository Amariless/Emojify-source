"""Colors derived from the KDE palette (or a forced light/dark variant)."""

from __future__ import annotations

from dataclasses import dataclass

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
