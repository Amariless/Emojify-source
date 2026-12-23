"""Monochrome 24×24 line icons, tinted with the theme colors (Breeze has no emoji category icons,
and its preference icons are multicolor, so the whole set is drawn here for consistency)."""

from __future__ import annotations

from functools import lru_cache

from PySide6.QtCore import QByteArray, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QIcon, QImage, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer

_S = 'fill="none" stroke="#000" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"'
SVG: dict[str, str] = {
    "recent": f'<circle cx="12" cy="12" r="9" {_S}/><path d="M12 7v5l3.2 2" {_S}/>',
    "favorites": f'<path d="M12 3.2l2.7 5.6 6.1.8-4.5 4.2 1.1 6.1L12 17l-5.4 2.9 1.1-6.1-4.5-4.2 6.1-.8z" {_S}/>',
    "favorite_mark": '<path d="M12 2.2l3 6.1 6.7.9-4.9 4.6 1.2 6.6L12 17.2l-6 3.2 1.2-6.6-4.9-4.6 6.7-.9z"/>',
    "smileys": f'<circle cx="12" cy="12" r="9" {_S}/><path d="M8.3 14.2c.9 1.5 2.2 2.3 3.7 2.3s2.8-.8 3.7-2.3" {_S}/>'
               '<circle cx="9" cy="9.8" r="1.2"/><circle cx="15" cy="9.8" r="1.2"/>',
    "people": f'<circle cx="12" cy="7.8" r="3.8" {_S}/><path d="M4.5 20.5c.6-4 3.6-6.6 7.5-6.6s6.9 2.6 7.5 6.6" {_S}/>',
    "nature": f'<path d="M5 19.5C5 10.5 10.5 5 19.5 4.5 19 13.5 13.5 19 5 19.5z" {_S}/><path d="M5 19.5l7.5-7.5" {_S}/>',
    "food": f'<path d="M6.5 3v6a2 2 0 0 0 4 0V3M8.5 3v18M17 21V3c-2.2.8-3.5 3.4-3.5 6.5S14.6 13 17 13" {_S}/>',
    "travel": f'<path d="M5 16.5V12l1.8-4.6A2 2 0 0 1 8.7 6h6.6a2 2 0 0 1 1.9 1.4L19 12v4.5z" {_S}/>'
              f'<path d="M5 12h14M7 16.5V19M17 16.5V19" {_S}/><circle cx="8" cy="14.3" r=".9"/><circle cx="16" cy="14.3" r=".9"/>',
    "activities": f'<circle cx="12" cy="12" r="9" {_S}/><path d="M3.3 9.5c5.5 1 11 5.5 12.2 11M20.7 14.5c-5.5-1-11-5.5-12.2-11M5.6 18.4 18.4 5.6" {_S}/>',
    "objects": f'<path d="M9.2 17.5h5.6M10 21h4M12 3a6 6 0 0 0-3.8 10.6c.7.7 1 1.5 1 2.4h5.6c0-.9.3-1.7 1-2.4A6 6 0 0 0 12 3z" {_S}/>',
    "symbols": f'<path d="M5 9h14M5 15h14M10.5 4 8.5 20M15.5 4l-2 16" {_S}/>',
    "flags": f'<path d="M5.5 21V4M5.5 4.5h11.5l-2.4 4.2 2.4 4.3H5.5" {_S}/>',
    # free pin: tilted, outlined
    "pin": f'<g transform="rotate(40 12 12)"><path d="M12 16.5V21.5M8.5 3.5h7l-1 6.2 3 2.8v2H6.5v-2l3-2.8z" {_S}/></g>',
    # pinned: upright, filled head, needle stuck into a surface
    "pinned": '<path d="M8.5 3h7l-1 6.2 3 2.8v2.3H6.5V12l3-2.8z"/>'
              f'<path d="M12 14.3v5.2M7 20.5h10" {_S}/>',
    "settings": '<circle cx="12" cy="12" r="8.4" fill="none" stroke="#000" stroke-width="3.2" stroke-dasharray="3.3 3.3"/>'
                f'<circle cx="12" cy="12" r="6.2" {_S}/><circle cx="12" cy="12" r="2.4" {_S}/>',
    "close": f'<path d="M6 6l12 12M18 6 6 18" {_S}/>',
    "minimize": f'<path d="M6 12h12" {_S}/>',
    "search": f'<circle cx="10.5" cy="10.5" r="6.5" {_S}/><path d="M15.5 15.5 21 21" {_S}/>',
    "general": f'<path d="M4 7h9M17 7h3M4 17h3M11 17h9" {_S}/><circle cx="15" cy="7" r="2.2" {_S}/><circle cx="9" cy="17" r="2.2" {_S}/>',
    "insertion": f'<rect x="2.5" y="6" width="19" height="12" rx="2.2" {_S}/><path d="M6.5 10h.5M10 10h.5M13.5 10h.5M17 10h.5M7.5 14h9" {_S}/>',
    "window": f'<path d="M12 3a9 9 0 1 0 0 18c.9 0 1.6-.7 1.6-1.6 0-.4-.2-.8-.4-1.1-.3-.3-.4-.6-.4-1 0-.9.7-1.6 1.6-1.6H16'
              f'a5 5 0 0 0 5-5C21 6.6 17 3 12 3z" {_S}/><circle cx="7.5" cy="11.5" r="1.1"/><circle cx="10" cy="7.5" r="1.1"/>'
              '<circle cx="14.6" cy="7.5" r="1.1"/>',
    "system": f'<rect x="3" y="4" width="18" height="12" rx="2" {_S}/><path d="M8.5 20h7M12 16v4" {_S}/>',
    "language": f'<circle cx="12" cy="12" r="9" {_S}/><path d="M3 12h18M12 3c2.4 2.6 3.6 5.6 3.6 9s-1.2 6.4-3.6 9'
                f'c-2.4-2.6-3.6-5.6-3.6-9S9.6 5.6 12 3z" {_S}/>',
    "about": f'<circle cx="12" cy="12" r="9" {_S}/><path d="M12 11v5.5" {_S}/><circle cx="12" cy="7.8" r="1.2"/>',
    "reset": f'<path d="M4 4.5v5h5" {_S}/><path d="M5.2 15a7.5 7.5 0 1 0 1.3-7.8L4 9.5" {_S}/>',
    "refresh": f'<path d="M20 4.5v5h-5" {_S}/><path d="M18.8 15a7.5 7.5 0 1 1-1.3-7.8L20 9.5" {_S}/>',
    "clear": f'<path d="M4 7h16M9.5 7V4.5h5V7M6.5 7l1 13h9l1-13M10 11v5.5M14 11v5.5" {_S}/>',
    "texts": f'<path d="M4 20h4.2L19.4 8.8a2.1 2.1 0 0 0-3-3L5.2 17v3z" {_S}/><path d="M14.5 7.7l3 3M12.5 20H20" {_S}/>',
    "check": '<path d="M5.5 12.5l4.2 4.2L18.5 7.8" fill="none" stroke="#000" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round"/>',
    "plus": f'<path d="M12 5v14M5 12h14" {_S}/>',
    "warning": f'<path d="M10.3 4.3a2 2 0 0 1 3.4 0l7.6 13.2a2 2 0 0 1-1.7 3H4.4a2 2 0 0 1-1.7-3z" {_S}/>'
               f'<path d="M12 9.5v4.2" {_S}/><circle cx="12" cy="17" r="1.1"/>',
    "chevron_down": f'<path d="M6.5 9.5 12 15l5.5-5.5" {_S}/>',
    "chevron_up": f'<path d="M6.5 14.5 12 9l5.5 5.5" {_S}/>',
    "open": f'<path d="M3 7.5A2.5 2.5 0 0 1 5.5 5H9l2 2h7.5A2.5 2.5 0 0 1 21 9.5v7a2.5 2.5 0 0 1-2.5 2.5h-13A2.5 2.5 0 0 1 3 16.5z" {_S}/>',
}

# Groups in Emojibase order (component group 2 is not shown).
GROUP_ICONS = {0: "smileys", 1: "people", 3: "nature", 4: "food", 5: "travel", 6: "activities", 7: "objects",
               8: "symbols", 9: "flags"}

def _tint(img: QImage, color: QColor) -> QPixmap:
    p = QPainter(img)
    p.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceIn)
    p.fillRect(img.rect(), color)
    p.end()
    return QPixmap.fromImage(img)


@lru_cache(maxsize=256)
def _pixmap(name: str, rgba: int, size: int, dpr: float) -> QPixmap:
    px = round(size * dpr)
    img = QImage(px, px, QImage.Format.Format_ARGB32_Premultiplied)
    img.fill(Qt.GlobalColor.transparent)
    svg = f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24">{SVG[name]}</svg>'
    renderer = QSvgRenderer(QByteArray(svg.encode()))
    p = QPainter(img)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    renderer.render(p, QRectF(0, 0, px, px))
    p.end()
    pm = _tint(img, QColor.fromRgba(rgba))
    pm.setDevicePixelRatio(dpr)
    return pm


def icon(name: str, color: QColor, active: QColor | None = None, size: int = 20, dpr: float = 2.0) -> QIcon:
    """Icon in `color`; `active` is used for the checked/hovered states of tool buttons."""
    ic = QIcon()
    ic.addPixmap(_pixmap(name, color.rgba(), size, dpr), QIcon.Mode.Normal, QIcon.State.Off)
    if active is not None:
        hi = _pixmap(name, active.rgba(), size, dpr)
        ic.addPixmap(hi, QIcon.Mode.Normal, QIcon.State.On)
        ic.addPixmap(hi, QIcon.Mode.Active, QIcon.State.On)
    return ic


def file(name: str, color: QColor, size: int = 16) -> str:
    """The icon as a PNG file (for stylesheets, which take images by path), drawn at 3x so it stays
    sharp on any scale. Cached by name, color and size."""
    from .. import paths

    folder = paths.CACHE_DIR / "icons"
    path = folder / f"{name}-{color.rgba():08x}-{size}.png"
    if not path.exists():
        folder.mkdir(parents=True, exist_ok=True)
        _pixmap(name, color.rgba(), size, 3.0).save(str(path))
    return path.as_posix()


def icon_size(size: int = 20) -> QSize:
    return QSize(size, size)
