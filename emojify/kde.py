"""KDE Plasma integration (Wayland and X11): KWin helper script, global shortcut through kglobalaccel,
window placement and focus rules. On X11 the keyboard capture and the virtual keyboard come from x11.py."""

from __future__ import annotations

import filecmp
import re
import shutil
import subprocess
import time
from pathlib import Path

from . import paths
from .desktop import Desktop, in_thread, session_type
from .i18n import _

KWIN_SCRIPT_ID = "emojify"
KWIN_SCRIPT_DIR = paths._xdg("XDG_DATA_HOME", ".local/share") / "kwin" / "scripts" / KWIN_SCRIPT_ID
SHORTCUT_ID = ["kwin", "emojify-toggle", "KWin", "Emojify: abrir el selector de emojis"]


def _run(*cmd: str, timeout: float = 5) -> str | None:
    try:
        out = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return out.stdout if out.returncode == 0 else None


def _dbus(dest: str, path: str, method: str, *args: str) -> str | None:
    return _run("dbus-send", "--session", "--print-reply", f"--dest={dest}", path, method, *args)


def _strings(values: list[str]) -> str:
    # dbus-send splits on commas; none of our identifiers contain one.
    return "array:string:" + ",".join(values)


def _ints(values: list[int]) -> str:
    return "array:int32:" + ",".join(str(v) for v in values) if values else "array:int32:"


def _parse_ints(reply: str | None) -> list[int]:
    return [int(v) for v in re.findall(r"int32 (-?\d+)", reply or "")]


def _parse_strings(reply: str | None) -> list[str]:
    return re.findall(r'string "((?:[^"\\]|\\.)*)"', reply or "")


# --- KWin script ---------------------------------------------------------------

def kwin_reconfigure() -> None:
    _dbus("org.kde.KWin", "/KWin", "org.kde.KWin.reconfigure")


def kwin_script_loaded() -> bool:
    reply = _dbus("org.kde.KWin", "/Scripting", "org.kde.kwin.Scripting.isScriptLoaded", f"string:{KWIN_SCRIPT_ID}")
    return bool(reply and "boolean true" in reply)


def _script_up_to_date() -> bool:
    src = paths.KWIN_SCRIPT_SRC
    for rel in ("metadata.json", "contents/code/main.js"):
        dst = KWIN_SCRIPT_DIR / rel
        if not dst.exists() or not filecmp.cmp(src / rel, dst, shallow=False):
            return False
    return True


def install_kwin_script() -> bool:
    """Install/refresh and enable the KWin helper. Returns True if it is running."""
    changed = install_focus_rule()
    changed = not _script_up_to_date() or changed
    if changed:
        if KWIN_SCRIPT_DIR.exists():
            shutil.rmtree(KWIN_SCRIPT_DIR)
        shutil.copytree(paths.KWIN_SCRIPT_SRC, KWIN_SCRIPT_DIR, ignore=shutil.ignore_patterns("__pycache__"))
    enabled = _run("kreadconfig6", "--file", "kwinrc", "--group", "Plugins", "--key", f"{KWIN_SCRIPT_ID}Enabled")
    if (enabled or "").strip() != "true":
        _run("kwriteconfig6", "--file", "kwinrc", "--group", "Plugins", "--key", f"{KWIN_SCRIPT_ID}Enabled",
             "--type", "bool", "true")
        changed = True
    if changed and kwin_script_loaded():
        _dbus("org.kde.KWin", "/Scripting", "org.kde.kwin.Scripting.unloadScript", f"string:{KWIN_SCRIPT_ID}")
    if changed or not kwin_script_loaded():
        kwin_reconfigure()
    for _ in range(30):  # KWin loads it asynchronously after the reconfigure
        if kwin_script_loaded():
            return True
        time.sleep(0.1)
    return False


RULE_GROUP = "emojify-picker-nofocus"
RULE_KEYS = {
    "Description": "Emojify: no robar el foco al hacer clic (modo pasivo)",
    "wmclass": "emojify", "wmclassmatch": "1",
    "title": "|nofocus|", "titlematch": "2",
    "acceptfocus": "false", "acceptfocusrule": "2",
}


def _rules_list() -> list[str] | None:
    """The order of the user's window rules, None if it can't be read: writing it back would drop them."""
    # KWin 6 keeps the rule order in [General] Order (Plasma 5 used rules/count).
    raw = _run("kreadconfig6", "--file", "kwinrulesrc", "--group", "General", "--key", "Order")
    if raw is None:
        return None
    return [r for r in raw.strip().split(",") if r]


def _set_rules_list(rules: list[str]) -> None:
    _run("kwriteconfig6", "--file", "kwinrulesrc", "--group", "General", "--key", "Order", ",".join(rules))


def install_focus_rule() -> bool:
    """Window rule that makes the picker refuse the focus while its title contains "|nofocus|".
    KWin re-evaluates rules when the title changes, so Emojify toggles it live."""
    changed = False
    for key, value in RULE_KEYS.items():
        current = _run("kreadconfig6", "--file", "kwinrulesrc", "--group", RULE_GROUP, "--key", key)
        if (current or "").strip() != value:
            _run("kwriteconfig6", "--file", "kwinrulesrc", "--group", RULE_GROUP, "--key", key, value)
            changed = True
    rules = _rules_list()
    if rules is not None and RULE_GROUP not in rules:
        _set_rules_list(rules + [RULE_GROUP])
        changed = True
    return changed


def uninstall_focus_rule() -> None:
    rules = _rules_list()
    if rules is not None:
        _set_rules_list([r for r in rules if r != RULE_GROUP])
    for key in RULE_KEYS:
        _run("kwriteconfig6", "--file", "kwinrulesrc", "--group", RULE_GROUP, "--key", key, "--delete")


def uninstall_kwin_script() -> None:
    _run("kwriteconfig6", "--file", "kwinrc", "--group", "Plugins", "--key", f"{KWIN_SCRIPT_ID}Enabled", "--delete")
    _dbus("org.kde.KWin", "/Scripting", "org.kde.kwin.Scripting.unloadScript", f"string:{KWIN_SCRIPT_ID}")
    shutil.rmtree(KWIN_SCRIPT_DIR, ignore_errors=True)
    _run("kwriteconfig6", "--file", "kglobalshortcutsrc", "--group", "kwin", "--key", SHORTCUT_ID[1], "--delete")
    uninstall_focus_rule()
    kwin_reconfigure()


# --- global shortcut -----------------------------------------------------------

def key_codes(sequence: str) -> list[int]:
    from PySide6.QtGui import QKeySequence

    seq = QKeySequence(sequence)
    return [seq[i].toCombined() for i in range(seq.count())][:1]


def key_text(code: int) -> str:
    from PySide6.QtGui import QKeySequence

    return QKeySequence(code).toString(QKeySequence.SequenceFormat.PortableText)


def get_shortcut() -> list[int]:
    return _parse_ints(_dbus("org.kde.kglobalaccel", "/kglobalaccel", "org.kde.KGlobalAccel.shortcut",
                             _strings(SHORTCUT_ID)))


def shortcut_owner(code: int) -> list[str]:
    """[component, action, component name, action name] currently using `code`."""
    return _parse_strings(_dbus("org.kde.kglobalaccel", "/kglobalaccel", "org.kde.KGlobalAccel.action",
                                f"int32:{code}"))


def _set_foreign(action_id: list[str], codes: list[int]) -> None:
    _dbus("org.kde.kglobalaccel", "/kglobalaccel", "org.kde.KGlobalAccel.setForeignShortcut",
          _strings(action_id), _ints(codes))


def free_shortcut(sequence: str) -> list[str]:
    """Remove `sequence` from any other global action. Returns what was changed."""
    changes = []
    for code in key_codes(sequence):
        owner = shortcut_owner(code)
        if len(owner) < 4 or owner[:2] == SHORTCUT_ID[:2]:
            continue
        reply = _dbus("org.kde.kglobalaccel", "/kglobalaccel", "org.kde.KGlobalAccel.shortcut", _strings(owner))
        if reply is None:
            continue  # its other keys are unknown: leave the action alone rather than drop them
        current = _parse_ints(reply)
        remaining = [c for c in current if c != code and c != 0]
        _set_foreign(owner, remaining)
        rest = ", ".join(key_text(c) for c in remaining) or _("sin atajo")
        changes.append(_("«{action}» ({component}) ya no usa {key}; le queda: {rest}").format(
            action=owner[3], component=owner[2], key=key_text(code), rest=rest))
    return changes


def set_shortcut(sequence: str) -> list[str]:
    """Assign `sequence` to the picker, freeing it from other actions first."""
    changes = free_shortcut(sequence) if sequence else []
    _set_foreign(SHORTCUT_ID, key_codes(sequence) if sequence else [])
    return changes


# --- ydotool (older installs) ---------------------------------------------------

def ydotool_service_active() -> bool:
    out = _run("systemctl", "--user", "is-active", "ydotool.service")
    return (out or "").strip() == "active"


def start_ydotool_service() -> None:
    # Arch ships a user unit; other distros get emojify-ydotoold.service from install.sh.
    for unit in ("ydotool.service", "emojify-ydotoold.service"):
        if _run("systemctl", "--user", "cat", unit) is not None:
            _run("systemctl", "--user", "enable", "--now", unit, timeout=10)
            return


class KdeDesktop(Desktop):
    """The KWin script owns the shortcut, places the picker, keeps it from taking the focus (window rule)
    and reports every focus change."""

    id = "kde"
    shortcut_kind = "kwin"
    places_window = False
    focus_free = True
    can_refocus = True
    reports_activation = True

    def setup(self, first_run, cfg, exec_path, done) -> None:
        shortcut = cfg.general.shortcut

        def work() -> list[tuple[str, str]]:
            notes = []
            if first_run:
                changes = free_shortcut(shortcut)
                if changes:
                    notes.append((_("Emojify usa ahora {key}").format(key=shortcut), "\n".join(changes)))
            running = install_kwin_script()
            if first_run or get_shortcut() == []:
                set_shortcut(shortcut)
            if not running:
                notes.append((_("Emojify: no se pudo cargar el script de KWin"),
                              _("El atajo global no funcionará. Revisa Ajustes del sistema → Scripts de KWin.")))
            return notes

        in_thread(work, lambda notes: done(notes or []))

    def get_shortcut(self) -> str:
        codes = get_shortcut()
        return key_text(codes[0]) if codes else ""

    def set_shortcut(self, sequence: str) -> list[str]:
        return set_shortcut(sequence)

    def shortcut_conflict(self, sequence: str) -> str:
        for code in key_codes(sequence) if sequence else []:
            owner = shortcut_owner(code)
            if len(owner) >= 4 and owner[:2] != SHORTCUT_ID[:2]:
                return f"{owner[3]} ({owner[2]})"
        return ""

    def make_capture(self, target):
        if session_type() == "x11":
            from .x11 import X11Capture

            return X11Capture(target, hotkey=False)  # kglobalaccel keeps the shortcut
        from .keygrab import KeyCapture

        return KeyCapture(target)

    def keyboard(self):
        if session_type() == "x11":
            from .x11 import XTestKeyboard

            return XTestKeyboard()
        from .insert import Keyboard

        if Keyboard().available():
            return None  # uinput (udev rule) or ydotoold: the Inserter makes its own, as before
        from .portal import PortalKeyboard, portal_has_remote_desktop

        if portal_has_remote_desktop():  # Plasma's RemoteDesktop portal: asks once (packages, AppImage)
            self.portal = PortalKeyboard()
            return self.portal
        return None

    def clipboard_without_focus(self, dc) -> bool:
        return session_type() == "x11" or super().clipboard_without_focus(dc)

    def uses_systemd_session(self) -> bool:
        return True

    def start_helpers(self) -> None:
        portal = getattr(self, "portal", None)
        if portal is not None:
            portal.ensure(interactive=False)  # a remembered permission: no dialog
            return
        start_ydotool_service()

    def diagnostics(self, app) -> list[tuple[str, bool, str]]:
        from .desktop import input_access_hint

        reinstall = input_access_hint()
        rows = [(_("Pegado (teclado virtual)"), app.inserter.keyboard.available(), reinstall),
                (_("Captura del teclado"), app.capture.available, reinstall)]
        if session_type() == "wayland":
            rows.append((_("Portapapeles sin foco (data-control)"), bool(app.dc and app.dc.available),
                         _("Necesita Plasma 6 en Wayland.")))
        rows.append((_("Script de KWin (atajo y posición)"), kwin_script_loaded(), _("Ejecuta:") + " emojify --setup"))
        return rows

    def unsetup(self) -> str:
        uninstall_kwin_script()
        # Give Meta+. back to Plasma's emoji selector.
        emojier = ["org.kde.plasma.emojier.desktop", "_launch", "Selector de emojis", "Selector de emojis"]
        _set_foreign(emojier, key_codes("Meta+.") + key_codes("Meta+Ctrl+Alt+Shift+Space"))
        return "Integración con KDE eliminada; Meta+. vuelve al selector de emojis de Plasma."

