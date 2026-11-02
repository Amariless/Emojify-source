"""Where the picker opens, when the app places it itself (Windows; on Plasma the KWin script
does the same in kwin/contents/code/main.js)."""

from __future__ import annotations

from PySide6.QtCore import QPoint, QRect
from PySide6.QtGui import QCursor, QGuiApplication

GAP = 8  # between the card and the taskbar / screen edge


def position(size: tuple[int, int], shadow: int, mode: str, pinned: bool,
             pins: dict[str, list[int]]) -> tuple[QPoint, str]:
    """Top-left corner for a window of `size` (shadow margin included), and the screen name."""
    cursor = QCursor.pos()
    screen = QGuiApplication.screenAt(cursor) or QGuiApplication.primaryScreen()
    area, full = screen.availableGeometry(), screen.geometry()
    w, h = size
    min_x, max_x = area.x() - shadow, area.x() + area.width() - w + shadow
    min_y, max_y = area.y() - shadow, area.y() + area.height() - h + shadow
    pin = pins.get(screen.name()) if pinned else None
    if pin:
        x, y = full.x() + pin[0], full.y() + pin[1]
    elif mode == "cursor":
        x, y = cursor.x() - w // 2, cursor.y() - h + shadow - 12  # card bottom just above the pointer
    elif mode == "center":
        x, y = area.x() + (area.width() - w) // 2, area.y() + (area.height() - h) // 2
    else:  # next to the notification area, on whichever side the taskbar is
        top = area.y() - full.y() > full.bottom() - area.bottom()
        left = area.x() - full.x() > full.right() - area.right()
        x = min_x + GAP if left else max_x - GAP
        y = min_y + GAP if top else max_y - GAP
    x = max(min_x, min(x, max(min_x, max_x)))
    y = max(min_y, min(y, max(min_y, max_y)))
    return QPoint(x, y), screen.name()


def relative(rect: QRect) -> tuple[str, list[int]] | None:
    """Screen name and position relative to it, for remembering a pinned window."""
    screen = QGuiApplication.screenAt(rect.center())
    if screen is None:
        return None
    full = screen.geometry()
    return screen.name(), [rect.x() - full.x(), rect.y() - full.y()]
