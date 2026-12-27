"""Resident daemon: owns the picker window, the D-Bus service and the insertion flow."""

from __future__ import annotations

import ctypes
import gc
import json
import linecache
import os
import shutil
import sys
import threading
import time
from dataclasses import asdict

from PySide6.QtCore import QByteArray, QFileSystemWatcher, QObject, QProcess, QProcessEnvironment, QTimer, Signal, Slot
from PySide6.QtGui import QAction, QGuiApplication, QIcon
from PySide6.QtWidgets import QApplication, QMenu, QSystemTrayIcon

from . import APP_ID, DBUS_INTERFACE, DBUS_PATH, DBUS_SERVICE, __version__, builder, config, emojidata, i18n, paths, state
from .cli import UP_TO_DATE, UPDATED_NO_NEW, update_data
from .debug import install_error_log, log
from . import desktop, syscolors
from .desktop import WINDOWS
from .i18n import _
from .search import SearchIndex
from .ui import fontcheck, theme
from .ui.effects import kwindoweffects
from .ui.picker import EMOJI, Picker

TIDY_AFTER_MS = 5000  # after starting, or closing a window: give the memory it needed back to the system
UPDATE_INTERVAL_DAYS = 1  # check the Emojibase/CLDR versions once a day

desk = desktop.current()  # this desktop's integration (kde.py, x11.py, wayland.py or win.py)


def exec_path() -> str:
    if WINDOWS and getattr(sys, "frozen", False):  # PyInstaller build
        return f'"{sys.executable}"'
    if WINDOWS:
        pythonw = os.path.join(os.path.dirname(sys.executable), "pythonw.exe")
        return f'"{pythonw if os.path.exists(pythonw) else sys.executable}" -m emojify'
    if os.environ.get("APPIMAGE"):
        return desktop.quoted(os.environ["APPIMAGE"])  # the file the user runs (and that updates replace)
    launcher = shutil.which("emojify") or os.path.expanduser("~/.local/bin/emojify")
    if os.access(launcher, os.X_OK):
        return launcher  # picks the system's Python or the self-contained build at each start
    return sys.executable if getattr(sys, "frozen", False) else f"{sys.executable} -m emojify"


def release_memory() -> None:
    linecache.clearcache()  # PySide reads the source of every module it sees imported, and Python keeps it
    gc.unfreeze()
    gc.collect()
    gc.freeze()  # what is left stays: without this, every full collection stops the picker 20 ms to look at it
    if sys.platform.startswith("linux"):
        try:
            ctypes.CDLL(None).malloc_trim(ctypes.c_size_t(0))
        except (OSError, AttributeError):  # musl
            pass


def app_icon() -> QIcon:
    bundled = paths.BUNDLED_EMOJI_FILE.parent / "emojify.png"
    return QIcon(str(bundled)) if bundled.exists() else QIcon.fromTheme(APP_ID)


class Bus(QObject):
    """Methods exported on org.emojify.Emojify (called by the KWin script and the CLI)."""

    def __init__(self, app: "EmojifyApp") -> None:
        super().__init__()
        self.app = app

    @Slot(str, str, str)
    def Toggle(self, window_class: str, window_id: str, caption: str) -> None:
        QTimer.singleShot(0, lambda: self.app.toggle(window_class))

    @Slot(str)
    def ToggleToken(self, token: str) -> None:
        """`emojify` run by the desktop's own keybinding (GNOME, Sway...), with its activation token."""
        if token:
            os.environ["XDG_ACTIVATION_TOKEN"] = token  # Qt uses it for the next window activation
        QTimer.singleShot(0, lambda: self.app.toggle(""))

    @Slot()
    def Show(self) -> None:
        QTimer.singleShot(0, lambda: self.app.show_picker(""))

    @Slot()
    def Hide(self) -> None:
        QTimer.singleShot(0, self.app.picker.dismiss)

    @Slot(str, str, str)
    def Activated(self, window_class: str, window_id: str, caption: str) -> None:
        self.app.on_activated(window_class)

    @Slot()
    def PickerFocused(self) -> None:
        self.app.on_picker_focused()

    @Slot()
    def Refocus(self) -> None:
        QTimer.singleShot(0, self.app.refocus_picker)

    @Slot(str, str, str)
    def Moved(self, screen: str, x: str, y: str) -> None:
        self.app.on_moved(screen, x, y)

    @Slot()
    def Welcome(self) -> None:
        QTimer.singleShot(0, self.app.show_welcome)

    @Slot()
    def Settings(self) -> None:
        QTimer.singleShot(0, self.app.show_settings)

    @Slot()
    def Reload(self) -> None:
        QTimer.singleShot(0, self.app.reload_data)

    @Slot()
    def Quit(self) -> None:
        QTimer.singleShot(0, QApplication.quit)


class EmojifyApp(QObject):
    _update_done = Signal(int, str, object)  # exit code, message, callback (from the update thread)
    _app_update_done = Signal(str, bool, object)  # latest version ("" if unknown), notify, callback
    desktop_ready = Signal()  # setup_desktop finished: the shortcut is registered (or not)
    colors_changed = Signal()  # the desktop's colors or light/dark changed (any thread)
    screen_locked = Signal()  # or about to sleep (from a D-Bus thread)
    keyboard_changed = Signal()  # the RemoteDesktop portal session started or ended (from a thread)

    def __init__(self, qapp: QApplication) -> None:
        super().__init__()
        self.qapp = qapp
        self._told: dict[str, float] = {}  # problems already notified, and when
        paths.on_write_error = self._write_failed
        self.first_run = not paths.CONFIG_FILE.exists()  # shows the welcome window
        self.cfg = config.load() if not self.first_run else config.first_run()
        i18n.set_language(self.cfg.general.ui_language)
        self.st = state.load()
        self.db = emojidata.load()
        self.index = SearchIndex(self.db.emojis, self.cfg.general.languages, self.st.custom_words)
        self.supported = fontcheck.supported(self.db)
        self.family = fontcheck.emoji_family()
        fontcheck.use_for_all_text(self.family)
        self.target_class = ""
        self.icon = app_icon()
        self._applied = asdict(self.cfg)
        self._settings = None
        self._settings_last: tuple[int, QByteArray] | None = None  # page and geometry when it was closed
        self._tidy_timer = QTimer(self, singleShot=True, interval=TIDY_AFTER_MS, timeout=release_memory)
        self._updating = False
        self._update_done.connect(self._update_finished)
        self._app_update_done.connect(self._app_update_finished)
        self.latest_version = ""  # newest Emojify release seen online

        kwindoweffects.blur_available()  # binds the Wayland blur manager early
        self.picker_focused = False  # as reported by KWin (Qt learns about focus changes later)
        self.desk = desk
        self.capture = desk.make_capture(lambda: self.picker.search) or desktop.null_capture()
        if WINDOWS:
            from .winhook import WinInserter

            self.dc = None
            self.inserter = WinInserter(self.cfg)
        else:
            from .insert import Inserter

            self.dc = None
            if desk.session == "wayland":
                from .wlclip import DataControl

                self.dc = DataControl()  # clipboard without the focus
            self.inserter = Inserter(self.cfg, picker_active=lambda: self.picker_focused, clip=self.dc,
                                     keyboard=desk.keyboard(),
                                     restore_ok=desk.clipboard_without_focus(self.dc) or desk.session == "x11")
        if hasattr(self.inserter.keyboard, "ensure"):
            self.inserter.keyboard._on_change = self.keyboard_changed.emit
            self.keyboard_changed.connect(self._keyboard_changed)
        self.inserter.finished.connect(self._insert_finished)
        self.inserter.batch_done.connect(self._batch_done)
        self.inserter.need_target_focus.connect(lambda: self.picker.focus_target())
        self.picker = self._make_picker()
        if hasattr(self.capture, "hotkey"):  # Windows and X11: the app itself owns the shortcut
            self.capture.hotkey.connect(self._hotkey)
        self.capture.set_shortcut(self.cfg.general.shortcut)
        self.capture.shortcut.connect(lambda: self.picker.dismiss())
        self.capture.system_key.connect(lambda: self.picker.dismiss())
        self.capture.outside_click.connect(self._outside_click)
        self.capture.grabbed_changed.connect(lambda grabbed: self.picker.search.set_captured(grabbed))

        self.tray: QSystemTrayIcon | None = None
        self._sync_tray()
        # Follow the desktop's colors live: kdeglobals and gtk.css by file watch, the portal by its signal.
        self._kde_watch = QFileSystemWatcher(self)
        self._color_files = [str(theme.kdeglobals_path()), *map(str, syscolors.gtk_css_files())]
        self._watch_color_files()
        self._kde_watch.fileChanged.connect(self._color_file_changed)
        self._kde_watch.directoryChanged.connect(self._color_file_changed)
        self.colors_changed.connect(self._colors_changed)
        self.desktop_ready.connect(self._desktop_ready)
        syscolors.watch_portal(self.colors_changed.emit)
        if not WINDOWS:
            from . import dbusmini

            self.screen_locked.connect(self._screen_locked)
            threading.Thread(target=dbusmini.watch_lock, args=(self.screen_locked.emit,), daemon=True).start()
        for screen in qapp.screens():
            screen.geometryChanged.connect(self._screens_changed)
        qapp.screenAdded.connect(lambda screen: screen.geometryChanged.connect(self._screens_changed))
        qapp.screenRemoved.connect(self._screens_changed)
        qapp.paletteChanged.connect(lambda _p: self.colors_changed.emit())
        qapp.styleHints().colorSchemeChanged.connect(lambda _s: self.colors_changed.emit())

        if not paths.CONFIG_FILE.exists():
            config.save(self.cfg)
        self.watcher = QFileSystemWatcher(self)
        self._watch_config()
        self.watcher.fileChanged.connect(self._config_file_changed)
        self.watcher.directoryChanged.connect(self._config_file_changed)
        self._reload_timer = QTimer(self, singleShot=True, interval=150, timeout=self.reload_config)

        self._update_timer = QTimer(self, interval=3600 * 1000, timeout=self._maybe_check_updates)
        self._update_timer.start()
        QTimer.singleShot(60_000, self._maybe_check_updates)
        QTimer.singleShot(0, self.setup_desktop)
        self._tidy_timer.start()

    def _watch_color_files(self) -> None:
        """Watch each color file, or its folder until the file exists (Plasma and editors replace files)."""
        for i, f in enumerate(self._color_files):
            folder = os.path.dirname(f)
            if os.path.exists(f):
                if f not in self._kde_watch.files():
                    self._kde_watch.addPath(f)
            elif i and os.path.isdir(folder) and folder not in self._kde_watch.directories():  # gtk-4.0/, gtk-3.0/
                self._kde_watch.addPath(folder)

    def _color_file_changed(self, path: str) -> None:
        self._watch_color_files()
        if STANDALONE_LINUX and path == self._color_files[0]:
            use_kde_palette(self.qapp)  # no Plasma integration in the standalone build
        self.colors_changed.emit()

    def _colors_changed(self) -> None:
        syscolors.invalidate()
        QTimer.singleShot(50, self.picker.apply_config)

    def _make_picker(self) -> Picker:
        picker = Picker(self.cfg, self.st, self.db, self.index, self.supported, self.family)
        picker.setWindowIcon(self.icon)
        picker.insert.connect(self._insert)
        picker.copy.connect(self.copy_text)
        picker.shown.connect(lambda: None if picker.capture_mode else self.inserter.snapshot())
        picker.hidden.connect(self._picker_hidden)
        picker.want_keyboard.connect(self.refocus_picker)
        picker.moved.connect(self.on_moved)
        picker.open_settings.connect(self.show_settings)
        picker.config_changed.connect(self.save_config)
        picker.state_changed.connect(lambda: state.save(self.st))
        return picker

    # -- desktop integration ----------------------------------------------------

    def setup_desktop(self) -> None:
        """Idempotent, at every start: shortcut, window rules, KWin script... Slow parts (KWin can take
        seconds to load its script) run in a thread inside the backend, never on the UI thread."""
        first_run = not self.st.shortcut_conflict_resolved
        if first_run:
            self.st.shortcut_conflict_resolved = True
            state.save(self.st)

        def done(notes: list[tuple[str, str]]) -> None:
            for summary, body in notes:
                desk.notify(summary, body)
            self.desktop_ready.emit()  # the welcome shows the shortcut's real state now (any thread)

        if desktop.integrate_appimage():
            log("AppImage: menu entry and D-Bus activation updated")
        desk.setup(first_run, self.cfg, exec_path(), done)
        if WINDOWS:
            if not self.capture.available:
                desk.notify(_("Emojify: no se pudo instalar el atajo de teclado"), "")
            return
        if self.cfg.insertion.method == "paste" and not self.inserter.keyboard.available():
            desk.start_helpers()  # older installs: ydotoold can still paste for us
            if first_run or desk.id == "kde":
                QTimer.singleShot(1500, self._check_keyboard)

    def diagnostics(self) -> list[tuple[str, bool, str]]:
        """(what, works, how to fix it) for the settings window."""
        rows = desk.diagnostics(self)
        if not WINDOWS:
            rows.insert(0, (_("Escritorio"), True, desk.name))
        return rows

    def _check_keyboard(self) -> None:
        kb = self.inserter.keyboard
        if hasattr(kb, "ensure"):  # RemoteDesktop portal: the welcome window explains it; asked on first paste
            return
        if not kb.available():
            desk.notify(_("Emojify no puede simular el teclado"),
                       _("Los emojis se copiarán al portapapeles: pégalos con Ctrl+V.") + " "
                       + desktop.input_access_hint())

    # -- picker flow ------------------------------------------------------------

    def toggle(self, window_class: str) -> None:
        if self.picker.isVisible():
            self.picker.dismiss()
        else:
            self.show_picker(window_class or desk.window_class())

    @property
    def capture_mode(self) -> bool:
        """The picker never takes the focus: Emojify reads the keyboard and the chat keeps it."""
        if WINDOWS:
            return True  # the only mode there
        return (self.cfg.insertion.capture_keyboard and desk.focus_free and self.capture.available
                and desk.clipboard_without_focus(self.dc))

    def _hotkey(self) -> None:
        """Windows and X11: the shortcut while the keyboard is not captured."""
        if self.picker.isVisible():
            self.refocus_picker()
        else:
            self.show_picker(desk.window_class())

    def show_picker(self, window_class: str) -> None:
        welcome = getattr(self, "_welcome", None)
        self._for_welcome = welcome is not None and welcome.isVisible() and welcome.isActiveWindow()
        if self._for_welcome:
            welcome.shortcut_seen()  # the user is trying the shortcut in the welcome window
        self._tidy_timer.stop()
        self.target_class = window_class
        capture = self.capture_mode
        self.picker.capture_mode = capture
        if capture:
            self.inserter.snapshot()  # no focus needed, so before anything else
        self.picker.present()
        if capture:
            self.capture.start()
            self.capture.watch_pointer(True)

    def _picker_hidden(self) -> None:
        self.capture.stop()
        self.capture.watch_pointer(False)
        self._tidy_timer.start()

    def _screen_locked(self) -> None:
        """The keyboard is needed for the password: on X11 the locker can't even start while we hold it."""
        self.picker.dismiss()

    def _screens_changed(self, *_args) -> None:
        """A monitor went away or got smaller: don't leave the picker open where it can't be seen (where the
        compositor places it, it also brings it back)."""
        if desk.places_window and self.picker.isVisible() and not any(
                s.geometry().contains(self.picker.frameGeometry()) for s in self.qapp.screens()):
            self.picker.dismiss()

    def _outside_click(self) -> None:
        """Click on another window while the picker is open (capture mode)."""
        if not self.picker.isVisible():
            return
        if self.picker.sticky:
            self.capture.stop()  # the user wants to type in the chat; clicks on emojis still insert
            self.picker.set_passive(True)
        else:
            self.picker.dismiss()

    def _insert(self, text: str, close: bool) -> None:
        welcome = getattr(self, "_welcome", None)
        if getattr(self, "_for_welcome", False) and welcome is not None and welcome.wants_insert():
            welcome.receive(text)  # straight into the welcome's test field, no paste needed
            self.picker.committed()
            if close:
                self.picker.hide()
            return
        if WINDOWS and not self.capture.check_focus():
            self.picker.committed()  # another window has just taken the focus: we stepped aside, nothing is written
            return
        self.st.record(text, self.cfg.general.recents_max, extra=self.picker.mode != EMOJI)  # kaomoji / symbol
        QTimer.singleShot(0, lambda: state.save(self.st))
        if self.picker.capture_mode:
            self.inserter.insert(text, self.target_class, focused=True)  # the chat never lost the focus
            if close:
                self.picker.hide()
            return
        if not desk.can_refocus and not self.picker.passive:
            close = True  # only KWin can give the keyboard to the chat and back with the picker open
        if close:
            self.inserter.insert(text, self.target_class)  # sets the clipboard while we still have the focus
            self.picker.hide()
        elif self.picker.passive:
            # Like an on-screen keyboard: the chat kept the keyboard, paste right into it.
            self.inserter.insert(text, self.target_class, focused=True)
        elif self.inserter.busy:
            self.inserter.insert(text, self.target_class)  # queued behind the paste in progress
        else:
            self._paste_and_return(text)

    def copy_text(self, text: str) -> None:
        """Ctrl+C in the picker. On Plasma the picker may not have the focus (capture mode), so the
        clipboard is set through data-control, like the inserter does."""
        copy = getattr(self.inserter, "copy", None)
        if copy is not None:
            copy(text)
        else:
            QGuiApplication.clipboard().setText(text)
        log("copied", text)

    def _paste_and_return(self, text: str) -> None:
        self.inserter.insert(text, self.target_class)
        self.picker.focus_target()  # KWin hands the focus to the chat; we stay on top

    def refocus_picker(self) -> None:
        """Meta+. (or a click on the search box) while the picker is open but the chat has the keyboard."""
        if not self.picker.isVisible():
            return
        if self.picker.capture_mode:
            self.picker.set_passive(False)
            self.capture.start()
        else:
            self.picker.focus_self()

    def on_picker_focused(self) -> None:
        self.picker_focused = True

    def on_activated(self, window_class: str) -> None:
        """KWin: a window other than the picker got the focus."""
        log("window activated:", window_class or "?")
        self.picker_focused = False
        if window_class:
            self.target_class = window_class
        if self.inserter.busy and not self.picker.capture_mode:
            self.inserter.target_activated(window_class)
        elif self.picker.isVisible() and self.picker.capture_mode:
            self._outside_click()  # another window took the focus
        elif self.picker.isVisible() and self.picker.sticky:
            # The user clicked into the chat (or another window): stay out of its way.
            self.picker.set_passive(True)

    def on_moved(self, screen: str, x: str, y: str) -> None:
        """KWin: where the picker was on `screen` when it closed or was dragged (relative coords)."""
        log("moved", screen, x, y, "pinned" if self.cfg.window.pinned else "not pinned")
        if self.cfg.window.pinned and screen:
            try:
                self.st.pinned_pos[screen] = [int(x), int(y)]
            except ValueError:
                return
            state.save(self.st)

    def _batch_done(self) -> None:
        """Pasted: in "stay open" mode the keyboard goes back to the search field, unless the
        picker is passive (the user is writing in the chat)."""
        if self.picker.isVisible() and not self.picker.passive and not self.picker.capture_mode:
            self.picker.focus_self()

    def _insert_finished(self, ok: bool, message: str) -> None:
        self.picker.committed()
        if not ok and message:
            self._tell("Emojify", message)

    def _tell(self, summary: str, message: str) -> None:
        """The same problem (e.g. "copied, paste it yourself" on GNOME) is told once every 10 minutes."""
        now = time.monotonic()
        if self._told.get(message, -1e9) + 600 < now:
            self._told[message] = now
            desk.notify(summary, message)

    def _write_failed(self, exc: OSError) -> None:
        self._tell(_("Emojify no puede guardar tus ajustes y favoritos"), exc.strerror or str(exc))

    # -- settings / config --------------------------------------------------------

    def show_welcome(self) -> None:
        from .ui.welcome import WelcomeWindow

        self.picker.dismiss()
        self._tidy_timer.stop()
        if getattr(self, "_welcome", None) is None:
            self._welcome = WelcomeWindow(self)
        self._welcome.show()
        self._welcome.raise_()
        self._welcome.activateWindow()

    def _desktop_ready(self) -> None:
        welcome = getattr(self, "_welcome", None)
        if welcome is not None:
            welcome._refresh_shortcut()

    def _keyboard_changed(self) -> None:
        welcome = getattr(self, "_welcome", None)
        if welcome is not None:
            welcome._refresh_permission()

    def welcome_closed(self) -> None:
        log("welcome closed")
        QTimer.singleShot(0, lambda: setattr(self, "_welcome", None))
        self._tidy_timer.start()

    def show_settings(self) -> None:
        from .ui.settings import SettingsWindow

        self.picker.dismiss()
        self._tidy_timer.stop()
        if self._settings is None:
            self._settings = SettingsWindow(self)
            if self._settings_last is not None:
                self._settings.nav.setCurrentRow(self._settings_last[0])
                self._settings.restoreGeometry(self._settings_last[1])
        if not self._settings.isVisible():
            self._settings.load()
        self._settings.show()
        self._settings.raise_()
        self._settings.activateWindow()

    def settings_closed(self) -> None:
        """Hundreds of widgets that are rebuilt when it opens again: don't keep them in memory."""
        window, self._settings = self._settings, None
        if window is not None:
            self._settings_last = (window.nav.currentRow(), window.saveGeometry())
            window.deleteLater()
        self._tidy_timer.start()

    def _watch_config(self) -> None:
        for p in (str(paths.CONFIG_FILE), str(paths.CONFIG_DIR)):
            if p not in self.watcher.files() + self.watcher.directories():
                self.watcher.addPath(p)

    def _config_file_changed(self, _path: str) -> None:
        self._watch_config()  # editors replace the file, which drops the watch
        self._reload_timer.start()

    def save_config(self) -> None:
        config.save(self.cfg)
        self.apply_config()

    def reload_config(self) -> None:
        if not config.readable():
            log("config.toml can't be read (being edited?): keeping the current settings")
            return
        new = config.load()
        if asdict(new) == self._applied:
            return
        # Mutate in place: picker and inserter hold references to self.cfg.
        self.cfg.general, self.cfg.insertion, self.cfg.window, self.cfg.system = (
            new.general, new.insertion, new.window, new.system)
        self.apply_config()

    def apply_config(self) -> None:
        old, now = self._applied, asdict(self.cfg)
        if old == now:
            return
        self._applied = now
        g_old, g_new = old["general"], now["general"]
        if g_old["languages"] != g_new["languages"]:
            missing = [l for l in self.cfg.general.languages if l not in self.db.locales]
            self.index.set_locales(self.cfg.general.languages)
            if missing:
                self.run_update(force=False, quiet=False)
        if g_old["ui_language"] != g_new["ui_language"]:
            i18n.set_language(self.cfg.general.ui_language)
            QTimer.singleShot(0, self._rebuild_ui)
        if g_old["shortcut"] != g_new["shortcut"]:
            self.capture.set_shortcut(self.cfg.general.shortcut)
            changes = desk.set_shortcut(self.cfg.general.shortcut)
            if changes:
                desk.notify(_("Atajo de Emojify: {key}").format(key=self.cfg.general.shortcut), "\n".join(changes))
            elif desk.conflict:
                desk.notify(_("Emojify: {key} está ocupado").format(key=self.cfg.general.shortcut.replace("Meta", "Super")),
                            desk.shortcut_help(self.cfg.general.shortcut))
        if old["system"]["autostart"] != now["system"]["autostart"]:
            desk.set_autostart(self.cfg.system.autostart, exec_path())
        self._sync_tray()
        self.picker.apply_config()
        if not self.picker.isVisible():
            self.picker.refresh()

    def _sync_tray(self) -> None:
        wanted = self.cfg.system.tray_icon and QSystemTrayIcon.isSystemTrayAvailable()
        if self.tray is None and (wanted or WINDOWS):  # on Windows notifications need the tray object
            self.tray = QSystemTrayIcon(app_icon(), self)
            menu = QMenu()
            menu.addAction(QAction(_("Abrir selector"), menu, triggered=lambda: self.show_picker("")))
            menu.addAction(QAction(_("Ajustes…"), menu, triggered=self.show_settings))
            menu.addAction(QAction(_("Bienvenida…"), menu, triggered=self.show_welcome))
            menu.addAction(QAction(_("Actualizar datos de emojis"), menu,
                                   triggered=lambda: self.run_update(force=False, quiet=False)))
            menu.addSeparator()
            menu.addAction(QAction(_("Salir"), menu, triggered=QApplication.quit))
            self.tray.setContextMenu(menu)
            self._tray_menu = menu
            self.tray.activated.connect(
                lambda reason: self.show_picker("") if reason == QSystemTrayIcon.ActivationReason.Trigger else None)
            if WINDOWS:
                desk.set_tray(self.tray)
        if self.tray is not None:
            self.tray.setToolTip(f"Emojify — {self.cfg.general.shortcut}")
            self.tray.setProperty("wanted", wanted)
            self.tray.setVisible(wanted)

    # -- data updates -------------------------------------------------------------

    def _maybe_check_updates(self) -> None:
        # Data from an older Emojify (e.g. without shortcodes) is refreshed right away.
        outdated = self.db.schema < builder.SCHEMA and self.db.path != paths.BUNDLED_EMOJI_FILE
        if not self.st.update_check_due(UPDATE_INTERVAL_DAYS) and not outdated:
            return
        if self.cfg.system.check_updates:
            self.run_update(force=False, quiet=True)
        if self.cfg.system.check_app_updates:
            self.check_app_update(notify=True)
        if not self.cfg.system.check_updates:
            self.st.last_update_check = time.time()
            state.save(self.st)

    def check_app_update(self, notify: bool, done=None) -> None:
        """Looks for a newer Emojify release (in a thread); tells the user once per version."""
        if not WINDOWS:
            def got(result: dict | None, error: str) -> None:
                if result and result.get("error"):
                    log("app update check failed:", result["error"])
                self._app_update_done.emit(str((result or {}).get("latest", "")), notify, done)

            self._network_job("app-version", got)
            return
        from . import appupdate

        def work() -> None:
            try:
                latest = appupdate.latest_version()
            except Exception as exc:
                log("app update check failed:", exc)
                latest = ""
            self._app_update_done.emit(latest, notify, done)

        threading.Thread(target=work, name="emojify-app-update", daemon=True).start()

    def _network_job(self, job: str, on_result) -> None:
        """Runs `emojify --worker job` and passes its JSON result (None if it failed) and its last error
        line to on_result. The daemon itself never loads the HTTP/TLS modules or keeps the downloaded data."""
        proc = QProcess(self)
        if getattr(sys, "frozen", False):
            args = ["--worker", job]
        else:
            args = ["-m", "emojify", "--worker", job]
            env = QProcessEnvironment.systemEnvironment()
            root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
            old = env.value("PYTHONPATH")
            env.insert("PYTHONPATH", root + (os.pathsep + old if old else ""))
            proc.setProcessEnvironment(env)

        def finish(*_args) -> None:
            if proc.property("emojify_done"):
                return
            proc.setProperty("emojify_done", True)
            lines = bytes(proc.readAllStandardOutput().data()).decode(errors="replace").strip().splitlines()
            err = bytes(proc.readAllStandardError().data()).decode(errors="replace").strip().splitlines()
            try:
                result = json.loads(lines[-1]) if lines else None
            except ValueError:
                result = None
            if not isinstance(result, dict):
                result = None
                log("network job failed:", job, *(err[-3:] or [proc.errorString()]))
            proc.deleteLater()
            on_result(result, err[-1] if err else proc.errorString())

        proc.finished.connect(finish)
        proc.errorOccurred.connect(lambda e: finish() if e == QProcess.ProcessError.FailedToStart else None)
        # A stuck download must not block the next ones. A new version is 50 MB and asks for the password.
        QTimer.singleShot(3600_000 if job == "app-update" else 300_000, proc, proc.kill)
        proc.start(sys.executable, args)

    def update_app(self, done) -> None:
        """Downloads and installs the newest release (in a worker process), then restarts.
        done(ok, message) on the UI thread."""
        def got(result: dict | None, error: str) -> None:
            result = result or {"error": error or "?"}
            if result.get("error"):
                log("app update failed:", result["error"])
                done(False, _("No se pudo actualizar: {error}").format(error=result["error"]))
            elif result.get("result") == "opened":
                done(True, _("Termina la instalación en la ventana que se abrió."))
            elif result.get("result") == "current":
                done(True, _("Tienes la versión más reciente."))
            else:
                done(True, _("Actualizado a {version}. Reiniciando…").format(version=result.get("version", "")))
                QTimer.singleShot(800, self.restart)

        self._network_job("app-update", got)

    def restart(self) -> None:
        """Starts a fresh copy (the new version) once this one has released the D-Bus name, then quits."""
        if os.environ.get("INVOCATION_ID") and shutil.which("systemctl"):
            # Run by emojify.service: a helper left in its cgroup would die with us, so systemd restarts it.
            QProcess.startDetached("systemctl", ["--user", "restart", "emojify.service"])
            return
        import shlex

        path = exec_path()  # a file, or "python3 -m emojify" from a checkout
        cmd = shlex.quote(path) if os.path.exists(path) else path
        QProcess.startDetached("/bin/sh", ["-c", f"sleep 1; exec {cmd} --daemon"])
        QApplication.quit()

    @Slot(str, bool, object)
    def _app_update_finished(self, latest: str, notify: bool, done) -> None:
        from . import appupdate

        if latest:
            self.latest_version = latest
        newer = bool(latest) and appupdate.is_newer(latest)
        if newer and notify and self.st.notified_version != latest:
            self.st.notified_version = latest
            state.save(self.st)
            desk.notify(_("Emojify {version} disponible").format(version=latest),
                        _("Descárgala en {url}").format(url=appupdate.RELEASES_PAGE))
        if done:
            done(latest, newer)

    def run_update(self, force: bool, quiet: bool, done=None) -> None:
        """Downloads the emoji data in a thread so the UI never blocks."""
        if self._updating:
            if done:
                done(False, _("Ya hay una actualización en curso."))
            return
        self._updating = True

        if not WINDOWS:
            def got(result: dict | None, error: str) -> None:
                if result:
                    self._update_done.emit(int(result["code"]), str(result["message"]), (quiet, done))
                else:
                    self._update_done.emit(1, _("No se pudo actualizar (se mantiene la versión anterior): {error}")
                                           .format(error=error), (quiet, done))

            self._network_job("update-force" if force else "update", got)
            return

        def work() -> None:
            code, message = update_data(force)
            self._update_done.emit(code, message, (quiet, done))

        threading.Thread(target=work, name="emojify-update", daemon=True).start()

    @Slot(int, str, object)
    def _update_finished(self, code: int, message: str, extra) -> None:
        quiet, done = extra
        self._updating = False
        self.st.last_update_check = time.time()
        state.save(self.st)
        ok = code in (0, UP_TO_DATE, UPDATED_NO_NEW)
        if code in (0, UPDATED_NO_NEW):
            self.reload_data()
        if code == 0 or (ok and not quiet):  # new emojis: always tell the user; otherwise only if asked
            desk.notify("Emojify", message or _("Datos actualizados."))
        elif not ok and not quiet:
            desk.notify(_("Emojify: no se pudo actualizar"), message)
        if done:
            done(ok, message)

    def _rebuild_ui(self) -> None:
        """Interface language changed: recreate the windows and the tray menu."""
        self.picker.dismiss()
        self.picker.deleteLater()
        self.picker = self._make_picker()
        if self.tray is not None:
            self.tray.hide()
            self.tray.deleteLater()
            self.tray = None
            if WINDOWS:
                desk.set_tray(None)
            self._sync_tray()
        if self._settings is not None:
            visible = self._settings.isVisible()
            row = self._settings.nav.currentRow()
            self._settings.hide()
            self._settings.deleteLater()
            self._settings = None
            if visible:
                self.show_settings()
                self._settings.nav.setCurrentRow(row)

    def reload_data(self) -> None:
        try:
            db = emojidata.load()
        except Exception as exc:
            desk.notify(_("Emojify: datos inválidos"), str(exc))
            return
        self.db = db
        self.index = SearchIndex(db.emojis, self.cfg.general.languages, self.st.custom_words)
        self.supported = fontcheck.supported(db)
        was_visible = self.picker.isVisible()
        self.picker.dismiss()
        self.picker.deleteLater()
        self.picker = self._make_picker()
        if was_visible:
            self.show_picker(self.target_class)


STANDALONE_LINUX = not WINDOWS and bool(getattr(sys, "frozen", False))


def use_kde_palette(qapp: QApplication) -> None:
    pal = theme.kde_palette()
    if pal is not None and pal != qapp.palette():
        qapp.setPalette(pal)


def run_daemon(show: str = "") -> int:
    """`show` is "", "picker", "settings" or "welcome"."""
    install_error_log()
    linecache.clearcache()  # see release_memory(); now, so the emoji data takes that memory
    gc.disable()  # nothing to collect while everything is being created
    if WINDOWS:
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("Emojify")  # own taskbar icon
        # Qt's DirectWrite engine paints the bundled Twemoji (a COLR font loaded by the app) blank; FreeType
        # draws it in color, flags included.
        os.environ.setdefault("QT_QPA_PLATFORM", "windows:fontengine=freetype")
    qapp = QApplication(sys.argv[:1])
    if getattr(sys, "frozen", False):
        # PyInstaller's path to our Qt plugins: Qt has read it; the apps we open must not inherit it.
        os.environ.pop("QT_PLUGIN_PATH", None)
    if STANDALONE_LINUX:
        use_kde_palette(qapp)
    qapp.setApplicationName(APP_ID)  # no display name: Qt would append it to the picker's title
    qapp.setApplicationVersion(__version__)
    qapp.setDesktopFileName(APP_ID)
    qapp.setQuitOnLastWindowClosed(False)
    qapp.setWindowIcon(app_icon())

    if WINDOWS:
        from . import ipc

        app: EmojifyApp | None = None
        actions = {
            "Toggle": lambda: app.toggle(""), "Show": lambda: app.show_picker(""), "Hide": lambda: app.picker.dismiss(),
            "Settings": lambda: app.show_settings(), "Reload": lambda: app.reload_data(), "Quit": QApplication.quit,
        }
        server = ipc.serve(lambda method: QTimer.singleShot(0, actions[method]) if method in actions else None)
        if server is None:
            print("emojify: ya hay una instancia en ejecución", file=sys.stderr)
            return 0
        app = EmojifyApp(qapp)
    else:
        from PySide6.QtDBus import QDBusConnection

        bus = QDBusConnection.sessionBus()
        if not bus.isConnected():
            print("emojify: no hay conexión con D-Bus de sesión", file=sys.stderr)
            return 1
        if not bus.registerService(DBUS_SERVICE):
            print("emojify: ya hay una instancia en ejecución", file=sys.stderr)
            return 0
        app = EmojifyApp(qapp)
        if app.dc is not None:
            qapp.aboutToQuit.connect(app.dc.close)  # no clipboard thread may outlive the app
        dbus_obj = Bus(app)
        bus.registerObject(DBUS_PATH, DBUS_INTERFACE, dbus_obj, QDBusConnection.RegisterOption.ExportAllSlots)
    qapp.aboutToQuit.connect(app.capture.close)
    qapp.aboutToQuit.connect(desk.close)
    if app.first_run and show != "settings":
        QTimer.singleShot(600, app.show_welcome)  # first start: set the basics
    elif show == "welcome":
        QTimer.singleShot(500, lambda: desk.notify(_("Emojify está activo"), _("Pulsa {key} en cualquier app para elegir un emoji.")
                                                    .format(key=app.cfg.general.shortcut.replace("Meta", "Win"))))
    elif show == "welcome-window":
        QTimer.singleShot(0, app.show_welcome)
    elif show == "picker":
        QTimer.singleShot(0, lambda: app.show_picker(""))
    elif show == "settings":
        QTimer.singleShot(0, app.show_settings)
    gc.freeze()
    gc.enable()
    QTimer.singleShot(0, lambda: log("ready", __version__))
    return qapp.exec()
