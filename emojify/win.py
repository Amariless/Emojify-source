"""Windows desktop integration: notifications, autostart, shortcut.

The shortcut needs no registration: the keyboard hook (winhook.py) reads it from the config,
and it sees Win+. before the system emoji panel does.
"""

from __future__ import annotations

import winreg

from PySide6.QtWidgets import QSystemTrayIcon

from .desktop import Desktop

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


class WinDesktop(Desktop):
    """The keyboard hook (winhook.py) owns the shortcut and the capture; the app places the picker,
    which never activates (WS_EX_NOACTIVATE); SendInput types the text."""

    id = "windows"
    shortcut_kind = "hook"
    places_window = True
    focus_free = True

    def setup(self, first_run, cfg, exec_path, done) -> None:
        if first_run:
            set_autostart(cfg.system.autostart, exec_path)
        done([])

    set_tray = staticmethod(set_tray)

    def make_capture(self, target):
        from .winhook import WinCapture

        return WinCapture(target)

    def shortcut_conflict(self, sequence: str) -> str:
        return ""  # the hook sees the keys before anyone else

    def notify(self, summary: str, body: str = "", icon: str = "", timeout_ms: int = 4000) -> None:
        notify(summary, body, timeout_ms)

    def set_autostart(self, enabled: bool, exec_path: str) -> None:
        set_autostart(enabled, exec_path)

    def diagnostics(self, app) -> list[tuple[str, bool, str]]:
        from .i18n import _

        return [(_("Atajo y captura del teclado"), app.capture.available,
                 _("Reinicia Emojify; si sigue fallando, otro programa bloquea los hooks de teclado."))]

    def unsetup(self) -> str:
        return ""
