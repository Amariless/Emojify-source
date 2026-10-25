"""Resident daemon: owns the picker window, the D-Bus service and the insertion flow."""

from __future__ import annotations

import shutil
import sys
import time
from dataclasses import asdict

from PySide6.QtCore import QFileSystemWatcher, QObject, QProcess, QTimer, Slot
from PySide6.QtDBus import QDBusConnection
from PySide6.QtGui import QAction, QIcon
from PySide6.QtWidgets import QApplication, QMenu, QSystemTrayIcon

from . import APP_ID, DBUS_INTERFACE, DBUS_PATH, DBUS_SERVICE, __version__, config, emojidata, i18n, kde, paths, state
from .__main__ import UP_TO_DATE
from .debug import log
from .i18n import _
from .insert import Inserter
from .keygrab import KeyGrab
from .search import SearchIndex
from .ui import fontcheck
from .ui.effects import kwindoweffects
from .ui.picker import Picker

UPDATE_INTERVAL_DAYS = 1  # check the Emojibase/CLDR versions once a day


def exec_path() -> str:
    return shutil.which("emojify") or f"{sys.executable} -m emojify"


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
    def Settings(self) -> None:
        QTimer.singleShot(0, self.app.show_settings)

    @Slot()
    def Reload(self) -> None:
        QTimer.singleShot(0, self.app.reload_data)

    @Slot()
    def Quit(self) -> None:
        QTimer.singleShot(0, QApplication.quit)


class EmojifyApp(QObject):
    def __init__(self, qapp: QApplication) -> None:
        super().__init__()
        self.qapp = qapp
        self.cfg = config.load() if paths.CONFIG_FILE.exists() else config.first_run()
        i18n.set_language(self.cfg.general.ui_language)
        self.st = state.load()
        self.db = emojidata.load()
        self.index = SearchIndex(self.db.emojis, self.cfg.general.languages)
        self.supported = fontcheck.supported(self.db)
        self.family = fontcheck.emoji_family()
        self.target_class = ""
        self.icon = app_icon()
        self._applied = asdict(self.cfg)
        self._settings = None
        self._update_proc: QProcess | None = None

        kwindoweffects.blur_available()  # binds the Wayland blur manager early
        self.picker_focused = False  # as reported by KWin (Qt learns about focus changes later)
        self.inserter = Inserter(self.cfg, picker_active=lambda: self.picker_focused)
        self.inserter.finished.connect(self._insert_finished)
        self.inserter.batch_done.connect(self._batch_done)
        self.inserter.need_target_focus.connect(lambda: self.picker.focus_target())
        self.picker = self._make_picker()
        self.keygrab = KeyGrab(lambda: self.picker.search)

        self.tray: QSystemTrayIcon | None = None
        self._sync_tray()
        # Follow Plasma theme / accent changes live.
        qapp.paletteChanged.connect(lambda _p: QTimer.singleShot(50, self.picker.apply_config))
        qapp.styleHints().colorSchemeChanged.connect(lambda _s: QTimer.singleShot(50, self.picker.apply_config))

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

    def _make_picker(self) -> Picker:
        picker = Picker(self.cfg, self.st, self.db, self.index, self.supported, self.family)
        picker.setWindowIcon(self.icon)
        picker.insert.connect(self._insert)
        picker.shown.connect(self.inserter.snapshot)
        picker.open_settings.connect(self.show_settings)
        picker.config_changed.connect(self.save_config)
        picker.state_changed.connect(lambda: state.save(self.st))
        return picker

    # -- desktop integration ----------------------------------------------------

    def setup_desktop(self) -> None:
        """Idempotent: KWin helper, shortcut, position mode, ydotoold."""
        first_run = not self.st.shortcut_conflict_resolved
        if first_run:
            changes = kde.free_shortcut(self.cfg.general.shortcut)
            self.st.shortcut_conflict_resolved = True
            state.save(self.st)
            if changes:
                kde.notify(_("Emojify usa ahora {key}").format(key=self.cfg.general.shortcut), "\n".join(changes))
        running = kde.install_kwin_script()
        if first_run or kde.get_shortcut() == []:
            kde.set_shortcut(self.cfg.general.shortcut)
        if not running:
            kde.notify(_("Emojify: no se pudo cargar el script de KWin"),
                       _("El atajo global no funcionará. Revisa Ajustes del sistema → Scripts de KWin."))
        if self.cfg.insertion.method == "paste" and not self.inserter.ydotool.available():
            kde.start_ydotool_service()
            QTimer.singleShot(1500, self._check_ydotool)

    def _check_ydotool(self) -> None:
        if not self.inserter.ydotool.available():
            kde.notify(_("Emojify: ydotoold no está corriendo"),
                       _("Los emojis se copiarán al portapapeles. Ejecuta:") + " systemctl --user enable --now ydotool")

    # -- picker flow ------------------------------------------------------------

    def toggle(self, window_class: str) -> None:
        if self.picker.isVisible():
            self.picker.dismiss()
        else:
            self.show_picker(window_class)

    def show_picker(self, window_class: str) -> None:
        self.target_class = window_class
        self.picker.present()

    def _insert(self, text: str, close: bool) -> None:
        self.st.record(text, self.cfg.general.recents_max)
        QTimer.singleShot(0, lambda: state.save(self.st))
        if close:
            self.inserter.insert(text, self.target_class)  # sets the clipboard while we still have the focus
            self.picker.hide()
        elif self.picker.passive:
            # Like an on-screen keyboard: the chat kept the keyboard, paste right into it.
            self.inserter.insert(text, self.target_class, focused=True)
        elif self.inserter.busy:
            self.inserter.insert(text, self.target_class)  # queued behind the paste in progress
        else:
            # The chat gets the keyboard for a moment: hold the physical keyboard meanwhile so a fast
            # second Enter can't reach it (and send the message); those keys are replayed afterwards.
            self.keygrab.acquire(lambda: self._paste_and_return(text))

    def _paste_and_return(self, text: str) -> None:
        self.inserter.insert(text, self.target_class)
        self.picker.focus_target()  # KWin hands the focus to the chat; we stay on top

    def refocus_picker(self) -> None:
        """Meta+. while the picker is open but the chat has the keyboard."""
        if self.picker.isVisible():
            self.picker.focus_self()

    def on_picker_focused(self) -> None:
        self.picker_focused = True
        self.keygrab.release()  # keys typed meanwhile go to the search field

    def on_activated(self, window_class: str) -> None:
        """KWin: a window other than the picker got the focus."""
        self.picker_focused = False
        if window_class:
            self.target_class = window_class
        if self.inserter.busy:
            self.inserter.target_activated(window_class)
        elif self.picker.isVisible() and self.picker.sticky and not self.keygrab.grabbed:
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
        if self.picker.isVisible() and not self.picker.passive:
            self.picker.focus_self()
        elif self.keygrab.grabbed:
            self.keygrab.release()

    def _insert_finished(self, ok: bool, message: str) -> None:
        self.picker.committed()
        if not ok and message:
            kde.notify("Emojify", message)

    # -- settings / config --------------------------------------------------------

    def show_settings(self) -> None:
        from .ui.settings import SettingsWindow

        self.picker.dismiss()
        if self._settings is None:
            self._settings = SettingsWindow(self)
        if not self._settings.isVisible():
            self._settings.load()
        self._settings.show()
        self._settings.raise_()
        self._settings.activateWindow()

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
            changes = kde.set_shortcut(self.cfg.general.shortcut)
            if changes:
                kde.notify(_("Atajo de Emojify: {key}").format(key=self.cfg.general.shortcut), "\n".join(changes))
        if old["system"]["autostart"] != now["system"]["autostart"]:
            kde.set_autostart(self.cfg.system.autostart, exec_path())
        self._sync_tray()
        self.picker.apply_config()
        if not self.picker.isVisible():
            self.picker.refresh()

    def _sync_tray(self) -> None:
        if self.cfg.system.tray_icon and QSystemTrayIcon.isSystemTrayAvailable():
            if self.tray is None:
                self.tray = QSystemTrayIcon(app_icon(), self)
                self.tray.setToolTip(f"Emojify — {self.cfg.general.shortcut}")
                menu = QMenu()
                menu.addAction(QAction(_("Abrir selector"), menu, triggered=lambda: self.show_picker("")))
                menu.addAction(QAction(_("Ajustes…"), menu, triggered=self.show_settings))
                menu.addAction(QAction(_("Actualizar datos de emojis"), menu,
                                       triggered=lambda: self.run_update(force=False, quiet=False)))
                menu.addSeparator()
                menu.addAction(QAction(_("Salir"), menu, triggered=QApplication.quit))
                self.tray.setContextMenu(menu)
                self._tray_menu = menu
                self.tray.activated.connect(
                    lambda reason: self.show_picker("") if reason == QSystemTrayIcon.ActivationReason.Trigger else None)
            self.tray.setToolTip(f"Emojify — {self.cfg.general.shortcut}")
            self.tray.show()
        elif self.tray is not None:
            self.tray.hide()

    # -- data updates -------------------------------------------------------------

    def _maybe_check_updates(self) -> None:
        if self.cfg.system.check_updates and self.st.update_check_due(UPDATE_INTERVAL_DAYS):
            self.run_update(force=False, quiet=True)

    def run_update(self, force: bool, quiet: bool, done=None) -> None:
        """Runs `emojify --update` in a separate process so the UI never blocks."""
        if self._update_proc is not None:
            if done:
                done(False, _("Ya hay una actualización en curso."))
            return
        proc = QProcess(self)
        args = ["-m", "emojify", "--update"] + (["--force"] if force else [])
        proc.setProgram(sys.executable)
        proc.setArguments(args)

        def finished(code: int, _status) -> None:
            out = bytes(proc.readAllStandardOutput()).decode(errors="replace").strip()
            err = bytes(proc.readAllStandardError()).decode(errors="replace").strip()
            self._update_proc = None
            self.st.last_update_check = time.time()
            state.save(self.st)
            ok = code in (0, UP_TO_DATE)
            if code == 0:  # new data was installed: always tell the user
                self.reload_data()
                kde.notify("Emojify", out or _("Datos actualizados."))
            elif ok and not quiet:
                kde.notify("Emojify", out)
            elif not ok and not quiet:
                kde.notify(_("Emojify: no se pudo actualizar"), (err or out).splitlines()[-1] if (err or out) else "")
            if done:
                done(ok, out if ok else (err or out))

        proc.finished.connect(finished)
        self._update_proc = proc
        proc.start()

    def _rebuild_ui(self) -> None:
        """Interface language changed: recreate the windows and the tray menu."""
        self.picker.dismiss()
        self.picker.deleteLater()
        self.picker = self._make_picker()
        if self.tray is not None:
            self.tray.hide()
            self.tray.deleteLater()
            self.tray = None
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
            kde.notify(_("Emojify: datos inválidos"), str(exc))
            return
        self.db = db
        self.index = SearchIndex(db.emojis, self.cfg.general.languages)
        self.supported = fontcheck.supported(db)
        was_visible = self.picker.isVisible()
        self.picker.dismiss()
        self.picker.deleteLater()
        self.picker = self._make_picker()
        if was_visible:
            self.show_picker(self.target_class)


def run_daemon(show: str = "") -> int:
    """`show` is "", "picker" or "settings"."""
    qapp = QApplication(sys.argv[:1])
    qapp.setApplicationName(APP_ID)  # no display name: Qt would append it to the picker's title
    qapp.setApplicationVersion(__version__)
    qapp.setDesktopFileName(APP_ID)
    qapp.setQuitOnLastWindowClosed(False)
    qapp.setWindowIcon(app_icon())

    bus = QDBusConnection.sessionBus()
    if not bus.isConnected():
        print("emojify: no hay conexión con D-Bus de sesión", file=sys.stderr)
        return 1
    if not bus.registerService(DBUS_SERVICE):
        print("emojify: ya hay una instancia en ejecución", file=sys.stderr)
        return 0

    app = EmojifyApp(qapp)
    dbus_obj = Bus(app)
    bus.registerObject(DBUS_PATH, DBUS_INTERFACE, dbus_obj, QDBusConnection.RegisterOption.ExportAllSlots)
    if show == "picker":
        QTimer.singleShot(0, lambda: app.show_picker(""))
    elif show == "settings":
        QTimer.singleShot(0, app.show_settings)
    return qapp.exec()
