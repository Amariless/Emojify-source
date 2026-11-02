"""Windows desktop integration (counterpart of kde.py): notifications, autostart, shortcut.

The shortcut needs no registration: the keyboard hook (winhook.py) reads it from the config,
and it sees Win+. before the system emoji panel does.
"""

from __future__ import annotations

import winreg

from PySide6.QtWidgets import QSystemTrayIcon

RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
RUN_VALUE = "Emojify"

_tray: QSystemTrayIcon | None = None


def set_tray(tray: QSystemTrayIcon | None) -> None:
    global _tray
    _tray = tray


def notify(summary: str, body: str = "", timeout_ms: int = 4000, **_kw) -> None:
    if _tray is None:
        return
    shown = _tray.isVisible()
    if not shown:
        _tray.show()  # balloons need an icon in the notification area
    _tray.showMessage(summary, body, QSystemTrayIcon.MessageIcon.Information, timeout_ms)
    if not shown:
        from PySide6.QtCore import QTimer

        QTimer.singleShot(timeout_ms + 1000, lambda: _tray is not None and not _tray.property("wanted") and _tray.hide())


def set_autostart(enabled: bool, exec_path: str) -> None:
    with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as key:
        if enabled:
            winreg.SetValueEx(key, RUN_VALUE, 0, winreg.REG_SZ, f"{exec_path} --daemon")
        else:
            try:
                winreg.DeleteValue(key, RUN_VALUE)
            except FileNotFoundError:
                pass


def get_shortcut() -> list[int]:
    return []


def key_text(code: int) -> str:
    return ""


def set_shortcut(sequence: str) -> list[str]:
    return []


def free_shortcut(sequence: str) -> list[str]:
    return []


def install_kwin_script() -> bool:
    return True


def start_ydotool_service() -> None:
    pass
