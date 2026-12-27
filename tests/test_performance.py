"""What keeps Emojify light in the background and quick to open."""

import os
import stat
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
from PySide6.QtCore import QObject
from PySide6.QtWidgets import QApplication

from emojify import config, emojidata, search, state

LAUNCHER = Path(__file__).parent.parent / "packaging" / "emojify-launcher.sh"


def test_normalize_gives_the_same_with_and_without_the_ascii_shortcut():
    def slow(text):
        return search.normalize(text + " é").removesuffix("e").rstrip()  # not ASCII: the general path

    for text in ("Smile", "  Face With   Tears", "+1", "e-mail_box", "O'Clock", "A1 (b)", "", "...", "tab\there"):
        assert search.normalize(text) == slow(text), text


def test_every_event_goes_through_python_only_while_the_pointer_is_watched():
    if sys.platform == "win32":
        pytest.skip("Linux capture")
    from PySide6.QtCore import QEvent

    from emojify.keygrab import KeyCapture

    app = QApplication.instance() or QApplication([])
    seen = []

    class Capture(KeyCapture):
        def __init__(self):
            QObject.__init__(self)  # no input devices
            self._pointers, self._notifiers = [], {}

        def eventFilter(self, obj, event):
            seen.append(event.type())
            return False

    cap, target = Capture(), QObject()

    def events() -> int:
        seen.clear()
        QApplication.sendEvent(target, QEvent(QEvent.Type.User))
        return len(seen)

    assert events() == 0
    cap.watch_pointer(True)
    cap.watch_pointer(True)
    assert events() == 1
    cap.watch_pointer(False)
    assert events() == 0
    assert app is not None


def test_key_repeat_is_read_again_only_when_plasma_saves_it(monkeypatch, tmp_path):
    if sys.platform == "win32":
        pytest.skip("Linux capture")
    from emojify import keygrab

    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    asked = []
    monkeypatch.setattr(keygrab, "_kconfig", lambda _f, _g, key: asked.append(key) or "300")
    cap = SimpleNamespace(_repeat_stamp=-1)
    keygrab.KeyCapture._read_repeat(cap)
    keygrab.KeyCapture._read_repeat(cap)
    assert len(asked) == 3 and cap._repeat_delay == 300
    (tmp_path / "kcminputrc").write_text("[Keyboard]\nRepeatDelay=300\n")
    keygrab.KeyCapture._read_repeat(cap)
    assert len(asked) == 6


def test_what_fonts_cannot_draw_is_remembered_until_the_fonts_change(monkeypatch, tmp_path):
    from emojify import paths
    from emojify.ui import fontcheck

    QApplication.instance() or QApplication([])
    monkeypatch.setattr(paths, "CACHE_DIR", tmp_path)
    drawn = []
    monkeypatch.setattr(fontcheck, "text_problems", lambda texts, _f: drawn.append(1) or {"→": fontcheck.COLOR})
    stamp = ["a"]
    monkeypatch.setattr(fontcheck, "_font_stamp", lambda: stamp[0])
    for _ in range(3):
        assert fontcheck.cached_text_problems(["→", "✓"], "Sans") == {"→": fontcheck.COLOR}
    assert len(drawn) == 1
    stamp[0] = "b"  # a font was installed
    fontcheck.cached_text_problems(["→", "✓"], "Sans")
    assert len(drawn) == 2
    fontcheck.cached_text_problems(["→"], "Sans")  # a new version of Emojify has other texts
    assert len(drawn) == 3 and len(list(tmp_path.glob("texts-*.json"))) == 1
    next(tmp_path.glob("texts-*.json")).write_text("broken")
    assert fontcheck.cached_text_problems(["→"], "Sans") == {"→": fontcheck.COLOR}


def make_app():
    """The parts of the daemon the settings window uses."""
    from PySide6.QtCore import QTimer
    from PySide6.QtGui import QIcon

    from emojify import app as appmod

    QApplication.instance() or QApplication([])

    class App(QObject):
        show_settings, settings_closed = appmod.EmojifyApp.show_settings, appmod.EmojifyApp.settings_closed

        def __init__(self):
            super().__init__()
            self.cfg, self.st, self.db = config.Config(), state.State(), emojidata.load()
            self._applied = {"general": {}}
            self.cfg.window.animations = False
            self.icon, self.latest_version = QIcon(), ""
            self._settings = self._settings_last = None
            self._tidy_timer = QTimer(self, singleShot=True)
            self.picker = SimpleNamespace(dismiss=lambda: None)
            self.waiting = []

        def save_config(self): pass
        def diagnostics(self): return []
        def show_welcome(self): pass
        def run_update(self, force, quiet, done): self.waiting.append(lambda: done(True, "ok"))
        def check_app_update(self, notify, done): self.waiting.append(lambda: done("9.9.9", True))

    return App()


def test_settings_build_each_page_when_shown_and_are_freed_when_closed():
    from PySide6.QtCore import QEvent
    from PySide6.QtWidgets import QPushButton
    from shiboken6 import isValid

    from emojify.ui import settings

    app = make_app()
    app.show_settings()
    window = app._settings
    assert window._built == {0}
    for row in range(len(settings.PAGES)):
        window.nav.setCurrentRow(row)
        assert window.stack.currentIndex() == row and window.stack.count() == len(settings.PAGES)
        assert len(window.stack.currentWidget().findChildren(QPushButton)) > 0, settings.PAGES[row]
    assert window._built == set(range(len(settings.PAGES)))

    # Restoring a section rebuilds its page and stays on it.
    window.nav.setCurrentRow(2)
    window.draft.window.columns = 15
    window._reset("window")
    assert window.draft.window.columns == config.Config().window.columns and window.stack.currentIndex() == 2

    # An update still running when the window closes must not touch what is gone.
    for row in (3, 4):
        window.nav.setCurrentRow(row)
        for b in window.stack.currentWidget().findChildren(QPushButton):
            if b.text().strip() in (settings._("Actualizar ahora"), settings._("Buscar actualizaciones")) and b.isEnabled():
                if b.objectName() != "primary":
                    b.click()
    assert len(app.waiting) == 2
    window.nav.setCurrentRow(3)
    window.resize(700, 600)
    window._discarding = True
    window.close()
    assert app._settings is None and app._tidy_timer.isActive()
    QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    assert not isValid(window)
    for finish in app.waiting:
        finish()

    app.show_settings()  # opens as it was left
    assert app._settings.nav.currentRow() == 3 and app._settings._built == {3}
    assert app._settings.width() == 700
    app._settings._discarding = True
    app._settings.close()


@pytest.mark.skipif(sys.platform == "win32", reason="shell script")
@pytest.mark.parametrize("token", ["", "abc-1"])
def test_launcher_tells_the_running_emojify_without_starting_python(tmp_path, token):
    def tool(name, body):
        f = tmp_path / name
        f.write_text("#!/bin/sh\n" + body)
        f.chmod(f.stat().st_mode | stat.S_IXUSR)

    root = tmp_path / "root"
    (root / "bundle").mkdir(parents=True)
    log = tmp_path / "log"
    tool("python3", f"echo python >> '{log}'; exit 1\n")
    tool("root/bundle/emojify", f'echo "bundle $#" >> \'{log}\'\n')
    script = tmp_path / "emojify"
    script.write_text(LAUNCHER.read_text().replace("@ROOT@", str(root)))

    def run(running, *args, works=True):
        log.write_text("")
        tool("dbus-send", f'case "$*" in *NameHasOwner*) echo "   boolean {running}";; '
                          f'*) echo "$*" >> \'{log}\'; exit {0 if works else 1};; esac\n')
        env = {**os.environ, "PATH": f"{tmp_path}:/usr/bin:/bin", "XDG_ACTIVATION_TOKEN": token}
        env.pop("EMOJIFY_BUNDLED", None)
        assert subprocess.run(["sh", str(script), *args], env=env).returncode == 0
        return log.read_text().splitlines()

    call = f"org.emojify.Emojify.ToggleToken string:{token}" if token else \
        "org.emojify.Emojify.Toggle string: string: string:"
    fast = run("true")
    assert len(fast) == 1 and fast[0].endswith(call)
    assert run("false")[-1] == "bundle 0"  # not running: start it, as always
    assert run("true", "--settings") == ["python", "bundle 1"]
    assert run("true", works=False)[-1] == "bundle 0"
