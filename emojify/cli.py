"""Command line entry point."""

from __future__ import annotations

import argparse
import os
import subprocess
import sys

from . import DBUS_INTERFACE, DBUS_PATH, DBUS_SERVICE, __version__


def call_daemon(method: str, *args: str, start: bool = False) -> bool:
    """Call the running daemon. With start=False it fails if no instance is running."""
    if sys.platform == "win32":
        from . import ipc

        return ipc.call(method)
    cmd = ["dbus-send", "--session", "--print-reply", f"--dest={DBUS_SERVICE}", DBUS_PATH,
           f"{DBUS_INTERFACE}.{method}", *args]
    if not start:
        try:
            probe = subprocess.run(
                ["dbus-send", "--session", "--print-reply", "--dest=org.freedesktop.DBus", "/org/freedesktop/DBus",
                 "org.freedesktop.DBus.NameHasOwner", f"string:{DBUS_SERVICE}"],
                capture_output=True, text=True, timeout=10)
        except (OSError, subprocess.TimeoutExpired):  # no dbus-send on some minimal installs
            return False
        if "boolean true" not in probe.stdout:
            return False
    try:
        return subprocess.run(cmd, capture_output=True, timeout=10).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


UP_TO_DATE = 10  # results of update_data(): nothing changed,
UPDATED_NO_NEW = 11  # or new data without new emojis (translations, fixes); 0 = new emojis


def update_data(force: bool) -> tuple[int, str]:
    """Download newer emoji data. Returns (0 | UP_TO_DATE | UPDATED_NO_NEW | error code, message)."""
    from . import builder, config, i18n, paths
    from .i18n import _

    cfg = config.load()
    i18n.set_language(cfg.general.ui_language)
    current = None
    for path in (paths.USER_EMOJI_FILE, paths.BUNDLED_EMOJI_FILE):
        try:
            current = builder.load(path)
            break
        except Exception:
            continue
    try:
        changed, msg = builder.update(paths.USER_EMOJI_FILE, cfg.general.languages, current=current, force=force)
    except builder.DataError as exc:
        return 2, _("Datos descargados inválidos, se mantiene la versión anterior: {error}").format(error=exc)
    except Exception as exc:  # network errors must never break anything
        return 1, _("No se pudo actualizar (se mantiene la versión anterior): {error}").format(error=exc)
    if not changed:
        return UP_TO_DATE, msg
    try:
        added = len({e["e"] for e in builder.load(paths.USER_EMOJI_FILE)["emojis"]}
                    - {e["e"] for e in (current or {}).get("emojis", [])})
    except Exception:
        added = 0
    if added:
        return 0, _("{n} emojis nuevos disponibles.").format(n=added) + " " + msg
    return UPDATED_NO_NEW, msg


def cmd_update(force: bool) -> int:
    code, msg = update_data(force)
    print(msg, file=sys.stdout if code in (0, UP_TO_DATE, UPDATED_NO_NEW) else sys.stderr)
    return code


def cmd_worker(job: str) -> int:
    """Network jobs of the daemon, in a process of their own: prints one JSON line."""
    import json

    if job == "app-version":
        from . import appupdate

        try:
            result = {"latest": appupdate.latest_version()}
        except Exception as exc:
            result = {"latest": "", "error": str(exc)}
    elif job == "app-update":
        from . import appupdate

        try:
            result = appupdate.update_now()
        except Exception as exc:
            result = {"error": str(exc)}
    else:
        code, message = update_data(force=job == "update-force")
        result = {"code": code, "message": message}
    print(json.dumps(result))
    return 0


INPUT_RULE = """# Emojify: the user of the active local session ("uaccess") may create the virtual keyboard that
# pastes the emoji (uinput) and read keyboards, mice and touchpads while the picker is open.
# Same access as the "input" group, without having to log out and back in.
# 70-: after 60-input-id.rules sets ID_INPUT_*, before 73-seat-late.rules applies uaccess.
KERNEL=="uinput", SUBSYSTEM=="misc", TAG+="uaccess", OPTIONS+="static_node=uinput"
SUBSYSTEM=="input", KERNEL=="event*", ENV{ID_INPUT_KEYBOARD}=="1", TAG+="uaccess"
SUBSYSTEM=="input", KERNEL=="event*", ENV{ID_INPUT_MOUSE}=="1", TAG+="uaccess"
SUBSYSTEM=="input", KERNEL=="event*", ENV{ID_INPUT_TOUCHPAD}=="1", TAG+="uaccess"
"""
INPUT_RULE_PATH = "/etc/udev/rules.d/70-emojify-input.rules"


def cmd_input_access() -> int:
    """Installs the udev rule (packages and AppImage; install.sh does it itself)."""
    import shutil
    import subprocess
    import tempfile

    from . import config, i18n
    from .i18n import _

    i18n.set_language(config.load().general.ui_language)
    print(_("Emojify necesita esta regla solo en Plasma sobre Wayland, para pegar el emoji con su propio "
            "teclado virtual y leer el teclado mientras el selector está abierto, así el chat no pierde el foco."))
    print(_("La regla da al usuario de la sesión activa acceso a /dev/uinput y a teclados, ratones y touchpads "
            "(lo mismo que el grupo «input»). Cualquier programa de tu sesión podría usar ese acceso."))
    print(_("Se instalará en {path} (para quitarla, borra ese archivo).").format(path=INPUT_RULE_PATH))
    # Yes in the six UI languages: y(es), s(í/im), j(a), o(ui); no, não, nein and non all start with n.
    if sys.stdin.isatty() and input(_("¿Instalarla? [s/N] ")).strip().lower()[:1] not in tuple("ysjo"):
        return 1
    with tempfile.NamedTemporaryFile("w", suffix=".rules", delete=False) as tmp:
        tmp.write(INPUT_RULE)
    script = (f'install -Dm644 "$0" {INPUT_RULE_PATH} && echo uinput > /etc/modules-load.d/emojify-uinput.conf && '
              "(modprobe uinput || true) && udevadm control --reload && "
              "udevadm trigger --subsystem-match=input --subsystem-match=misc && (udevadm settle || true)")
    runner = ["pkexec"] if shutil.which("pkexec") else ["sudo"] if shutil.which("sudo") else None
    if runner is None:
        print(_("No hay pkexec ni sudo: copia la regla a mano como root."))
        return 1
    ok = subprocess.run([*runner, "sh", "-c", script, tmp.name]).returncode == 0
    os.unlink(tmp.name)
    print(_("Listo: reinicia Emojify (emojify --quit y vuelve a abrirlo).") if ok else _("No se instaló la regla."))
    return 0 if ok else 1


def cmd_setup() -> int:
    """Per-user desktop setup (used by the installer and the PKGBUILD hint)."""
    from PySide6.QtGui import QGuiApplication

    from . import config, paths, state
    from .app import exec_path

    QGuiApplication(["emojify", "-platform", "offscreen"])
    cfg = config.load() if paths.CONFIG_FILE.exists() else config.first_run()
    if sys.platform == "win32":
        from . import win

        config.save(cfg)
        win.set_autostart(cfg.system.autostart, exec_path())
        return 0
    from . import desktop

    desk = desktop.current()
    print(f"Escritorio: {desk.name}")
    config.save(cfg)
    desk.set_autostart(cfg.system.autostart, exec_path())
    if desk.id != "kde":
        # X11: Emojify takes the shortcut itself when it starts. GNOME: a custom shortcut in its settings.
        # Sway/Hyprland: a runtime binding, added by the daemon at every start.
        desk._exec = exec_path()
        if desk.shortcut_kind == "compositor" and desk.id == "gnome":
            desk.set_shortcut(cfg.general.shortcut)
        conflict = desk.conflict or desk.shortcut_conflict(cfg.general.shortcut)
        print(f"Atajo: {cfg.general.shortcut.replace('Meta', 'Super')}" + (f" (ocupado: {conflict})" if conflict else ""))
        if conflict or desk.shortcut_kind == "manual":
            print(desk.shortcut_help(cfg.general.shortcut))
        print("Inicio con la sesión:", "servicio systemd" if desk.uses_systemd_session() else "autostart XDG")
        return 0
    from . import kde

    st = state.load()
    changes = kde.free_shortcut(cfg.general.shortcut)
    running = kde.install_kwin_script()
    kde.set_shortcut(cfg.general.shortcut)
    st.shortcut_conflict_resolved = True
    state.save(st)
    print(f"Script de KWin: {'activo' if running else 'NO cargado'}")
    print(f"Atajo: {cfg.general.shortcut}")
    for c in changes:
        print("Conflicto resuelto:", c)
    return 0 if running else 1


def cmd_unsetup() -> int:
    from PySide6.QtGui import QGuiApplication

    from .app import exec_path

    QGuiApplication(["emojify", "-platform", "offscreen"])
    call_daemon("Quit")
    if sys.platform == "win32":
        from . import win

        win.set_autostart(False, exec_path())
        return 0
    from . import desktop

    desk = desktop.current()
    desk.set_autostart(False, exec_path())
    line = desk.unsetup()
    if line:
        print(line)
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="emojify", description="Selector de emojis")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--daemon", action="store_true", help="iniciar en segundo plano sin mostrar la ventana")
    group.add_argument("--show", action="store_true", help="mostrar el selector (por defecto: alternar)")
    group.add_argument("--settings", action="store_true", help="abrir la ventana de ajustes")
    group.add_argument("--welcome", action="store_true", help="abrir la ventana de bienvenida")
    group.add_argument("--update", action="store_true", help="descargar los datos de emojis más recientes")
    group.add_argument("--quit", action="store_true", help="cerrar la instancia en ejecución")
    group.add_argument("--setup", action="store_true", help="configurar la integración con el escritorio (atajo, inicio)")
    group.add_argument("--unsetup", action="store_true", help="quitar la integración con el escritorio")
    group.add_argument("--input-access", action="store_true",
                       help="dar a tu sesión acceso al teclado (regla udev; solo Plasma/GNOME en Wayland)")
    group.add_argument("--worker", choices=["update", "update-force", "app-version", "app-update"],
                       help=argparse.SUPPRESS)
    parser.add_argument("--force", action="store_true", help="con --update: descargar aunque no haya versión nueva")
    parser.add_argument("--version", action="version", version=f"emojify {__version__}")
    args = parser.parse_args(argv)

    if args.worker:
        return cmd_worker(args.worker)
    if args.update:
        code = cmd_update(args.force)
        if code in (0, UPDATED_NO_NEW):
            call_daemon("Reload")
        return 0 if code in (UP_TO_DATE, UPDATED_NO_NEW) else code
    if args.setup:
        return cmd_setup()
    if args.unsetup:
        return cmd_unsetup()
    if args.input_access:
        return cmd_input_access()
    if args.quit:
        return 0 if call_daemon("Quit") else 1
    if args.welcome:
        if call_daemon("Welcome"):
            return 0
        from .app import run_daemon

        return run_daemon(show="welcome-window")

    if args.daemon:
        from .app import run_daemon

        return run_daemon()
    if sys.platform == "win32" and not (args.settings or args.show):
        # Started from the Start menu: open the settings if already running, else start quietly.
        if call_daemon("Settings"):
            return 0
        from .app import run_daemon

        return run_daemon(show="welcome")
    method = "Settings" if args.settings else "Show" if args.show else "Toggle"
    margs = ["string:", "string:", "string:"] if method == "Toggle" else []
    token = os.environ.get("XDG_ACTIVATION_TOKEN", "")
    if method == "Toggle" and token:
        # Run by the desktop's keybinding (GNOME, Sway...): the token lets the picker take the focus.
        method, margs = "ToggleToken", [f"string:{token}"]
    if call_daemon(method, *margs):
        return 0
    from .app import run_daemon  # no instance running: become the daemon

    return run_daemon(show="settings" if args.settings else "picker")

