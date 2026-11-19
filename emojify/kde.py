"""KDE Plasma integration: KWin helper script, global shortcut, notifications, autostart."""

from __future__ import annotations

import filecmp
import re
import shutil
import subprocess
import time
from pathlib import Path

from . import ICON_NAME, paths
from .i18n import _

KWIN_SCRIPT_ID = "emojify"
KWIN_SCRIPT_DIR = paths._xdg("XDG_DATA_HOME", ".local/share") / "kwin" / "scripts" / KWIN_SCRIPT_ID
SHORTCUT_ID = ["kwin", "emojify-toggle", "KWin", "Emojify: abrir el selector de emojis"]
SERVICE_UNIT = "emojify.service"
AUTOSTART_FILE = paths._xdg("XDG_CONFIG_HOME", ".config") / "autostart" / "emojify.desktop"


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


def _rules_list() -> list[str]:
    # KWin 6 keeps the rule order in [General] Order (Plasma 5 used rules/count).
    raw = _run("kreadconfig6", "--file", "kwinrulesrc", "--group", "General", "--key", "Order") or ""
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
    if RULE_GROUP not in rules:
        _set_rules_list(rules + [RULE_GROUP])
        changed = True
    return changed


def uninstall_focus_rule() -> None:
    _set_rules_list([r for r in _rules_list() if r != RULE_GROUP])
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
        current = _parse_ints(_dbus("org.kde.kglobalaccel", "/kglobalaccel", "org.kde.KGlobalAccel.shortcut",
                                    _strings(owner)))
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


# --- notifications / autostart ------------------------------------------------

def notify(summary: str, body: str = "", icon: str = ICON_NAME, timeout_ms: int = 4000) -> None:
    # busctl comes with systemd, unlike notify-send (libnotify).
    commands = (
        ["busctl", "--user", "call", "--", "org.freedesktop.Notifications", "/org/freedesktop/Notifications",
         "org.freedesktop.Notifications", "Notify", "susssasa{sv}i", "Emojify", "0", icon, summary, body, "0", "0",
         str(timeout_ms)],
        ["notify-send", "-a", "Emojify", "-i", icon, "-t", str(timeout_ms), "--", summary, body],
    )
    for cmd in commands:
        try:
            subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            return
        except OSError:
            continue


def _systemd_unit_exists() -> bool:
    out = _run("systemctl", "--user", "list-unit-files", SERVICE_UNIT, "--no-legend")
    return bool(out and SERVICE_UNIT in out)


def set_autostart(enabled: bool, exec_path: str) -> None:
    if _systemd_unit_exists():
        _run("systemctl", "--user", "enable" if enabled else "disable", SERVICE_UNIT)
        AUTOSTART_FILE.unlink(missing_ok=True)
        return
    if enabled:
        AUTOSTART_FILE.parent.mkdir(parents=True, exist_ok=True)
        AUTOSTART_FILE.write_text(
            f"[Desktop Entry]\nType=Application\nName=Emojify\nIcon={ICON_NAME}\n"
            f"Exec={exec_path} --daemon\nX-KDE-autostart-phase=2\nNoDisplay=true\n",
            encoding="utf-8",
        )
    else:
        AUTOSTART_FILE.unlink(missing_ok=True)


def ydotool_service_active() -> bool:
    out = _run("systemctl", "--user", "is-active", "ydotool.service")
    return (out or "").strip() == "active"


def start_ydotool_service() -> None:
    # Arch ships a user unit; other distros get emojify-ydotoold.service from install.sh.
    for unit in ("ydotool.service", "emojify-ydotoold.service"):
        if _run("systemctl", "--user", "cat", unit) is not None:
            _run("systemctl", "--user", "enable", "--now", unit, timeout=10)
            return
