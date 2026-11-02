"""Desktop integration for this OS: KDE Plasma (kde.py) or Windows (win.py)."""

from __future__ import annotations

import sys

WINDOWS = sys.platform == "win32"

if WINDOWS:
    from . import win as backend
else:
    from . import kde as backend

__all__ = ["WINDOWS", "backend"]
