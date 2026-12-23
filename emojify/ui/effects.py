"""Window effects: KWin blur via KWindowEffects (ctypes) and a cached soft shadow."""

from __future__ import annotations

import ctypes
from functools import lru_cache

from PySide6.QtCore import QRect, QRectF, Qt
from PySide6.QtGui import QColor, QImage, QPainter, QPainterPath, QPixmap, QRegion, QWindow

_BLUR_BEHIND = 7  # KWindowEffects::BlurBehind


class _KWindowEffects:
    def __init__(self) -> None:
        self._available = None
        self._enable = None
        from PySide6.QtCore import QLibraryInfo

        if not QLibraryInfo.path(QLibraryInfo.LibraryPath.LibrariesPath).startswith("/usr/"):
            return  # our own Qt (self-contained build, pip): KF6 libraries would load the system's as well
        try:
            lib = ctypes.CDLL("libKF6WindowSystem.so.6")
            self._available = lib._ZN14KWindowEffects17isEffectAvailableENS_6EffectE
            self._available.restype = ctypes.c_bool
            self._available.argtypes = [ctypes.c_int]
            self._enable = lib._ZN14KWindowEffects16enableBlurBehindEP7QWindowbRK7QRegion
            self._enable.restype = None
            self._enable.argtypes = [ctypes.c_void_p, ctypes.c_bool, ctypes.c_void_p]
        except (OSError, AttributeError):
            self._available = self._enable = None

    def blur_available(self) -> bool:
        # The first call also binds the Wayland blur manager, so call it early.
        return bool(self._available and self._available(_BLUR_BEHIND))

    def set_blur(self, window: QWindow, enabled: bool, region: QRegion) -> bool:
        if not self._enable:
            return False
        import shiboken6

        self._enable(shiboken6.getCppPointer(window)[0], enabled, shiboken6.getCppPointer(region)[0])
        return True


kwindoweffects = _KWindowEffects()


def see_through(blur_setting: bool) -> bool:
    """Translucent window background only when KWin confirms it blurs what is behind: without blur
    (GNOME, Cinnamon, XFCE, our own Qt build) the text would sit on top of whatever window is behind."""
    return blur_setting and kwindoweffects.blur_available()


def rounded_region(rect: QRect, radius: int) -> QRegion:
    path = QPainterPath()
    path.addRoundedRect(QRectF(rect), radius, radius)
    return QRegion(path.toFillPolygon().toPolygon())


@lru_cache(maxsize=4)
def shadow_pixmap(width: int, height: int, margin: int, radius: int, alpha: int, dpr: float) -> QPixmap:
    """Soft drop shadow for a rounded card of size (width, height) inside `margin`."""
    full_w, full_h = width + 2 * margin, height + 2 * margin
    img = QImage(int(full_w * dpr), int(full_h * dpr), QImage.Format.Format_ARGB32_Premultiplied)
    img.setDevicePixelRatio(dpr)
    img.fill(Qt.GlobalColor.transparent)
    p = QPainter(img)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setPen(Qt.PenStyle.NoPen)
    # Stacked translucent rounded rects approximate a gaussian falloff cheaply.
    steps = margin
    for i in range(steps):
        t = i / steps
        a = int(alpha * (t ** 2) / steps * 2.2)
        p.setBrush(QColor(0, 0, 0, max(0, min(255, a))))
        inset = margin - margin * (1 - t)
        r = QRectF(inset, inset + margin * 0.25 * (1 - t), full_w - 2 * inset, full_h - 2 * inset)
        p.drawRoundedRect(r, radius + (margin - inset), radius + (margin - inset))
    p.end()
    return QPixmap.fromImage(img)


# -- motion ---------------------------------------------------------------------------

_enabled = True  # the "Animaciones" setting


def set_animations(on: bool) -> None:
    global _enabled
    _enabled = on


@lru_cache(maxsize=1)
def _plasma_factor() -> float:
    """Plasma's animation speed slider (System Settings → Animation speed): 0 = instant."""
    import configparser

    from .theme import kdeglobals_path

    ini = configparser.ConfigParser(interpolation=None, strict=False)
    try:
        ini.read(kdeglobals_path(), encoding="utf-8")
        return max(0.0, min(4.0, float(ini.get("KDE", "AnimationDurationFactor", fallback="1"))))
    except (configparser.Error, ValueError, UnicodeDecodeError):
        return 1.0


def ms(base: int) -> int:
    """Duration of an animation: 0 when animations are off (the setting, or Plasma's speed at instant)."""
    if not _enabled:
        return 0
    return round(base * _plasma_factor())


def fade_in(widget, base_ms: int = 150, start: float = 0.0) -> None:
    """Fades `widget` in from `start` opacity; the effect is removed when done (it costs while set)."""
    from PySide6.QtCore import QEasingCurve, QPropertyAnimation
    from PySide6.QtWidgets import QGraphicsOpacityEffect

    duration = ms(base_ms)
    old = getattr(widget, "_fade", None)
    if old is not None:
        old.stop()
    if duration <= 0:
        if isinstance(widget.graphicsEffect(), QGraphicsOpacityEffect):
            widget.setGraphicsEffect(None)
        return
    effect = QGraphicsOpacityEffect(widget)
    effect.setOpacity(start)
    widget.setGraphicsEffect(effect)
    anim = QPropertyAnimation(effect, b"opacity", widget)
    anim.setDuration(duration)
    anim.setStartValue(start)
    anim.setEndValue(1.0)
    anim.setEasingCurve(QEasingCurve.Type.OutCubic)

    def done() -> None:
        if widget.graphicsEffect() is effect:
            widget.setGraphicsEffect(None)
        widget._fade = None

    anim.finished.connect(done)
    widget._fade = anim
    anim.start()
