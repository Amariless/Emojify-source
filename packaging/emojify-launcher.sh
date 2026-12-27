#!/bin/sh
# Emojify: the system's Python and PySide6 when they work (KWin blur, native look);
# otherwise the self-contained build in bundle/, which needs nothing from the system.
ROOT="@ROOT@"
# The shortcut of GNOME, Sway, Hyprland... runs this with no arguments. If Emojify is running, tell it to
# open here: starting Python to do the same takes twenty times longer. Anything unexpected goes on below.
if [ $# -eq 0 ] && command -v dbus-send >/dev/null 2>&1; then
    case $(dbus-send --session --print-reply --dest=org.freedesktop.DBus /org/freedesktop/DBus \
        org.freedesktop.DBus.NameHasOwner string:org.emojify.Emojify 2>/dev/null) in
    *"boolean true"*)
        if [ -n "$XDG_ACTIVATION_TOKEN" ]; then
            set -- ToggleToken "string:$XDG_ACTIVATION_TOKEN"
        else
            set -- Toggle string: string: string:
        fi
        method=$1; shift
        dbus-send --session --print-reply --dest=org.emojify.Emojify /Emojify \
            "org.emojify.Emojify.$method" "$@" >/dev/null 2>&1 && exit 0
        set -- ;;
    esac
fi
if [ -z "$EMOJIFY_BUNDLED" ] && command -v python3 >/dev/null 2>&1; then
    tag=$(python3 -c 'import sys; print("py%d%d" % sys.version_info[:2])' 2>/dev/null)
    for dir in "$ROOT/app/src" "$ROOT/app/$tag"; do
        if [ -d "$dir/emojify" ] && PYTHONPATH="$dir" python3 -c 'import PySide6.QtWidgets, PySide6.QtDBus, PySide6.QtSvg, emojify' 2>/dev/null; then
            PYTHONPATH="$dir${PYTHONPATH:+:$PYTHONPATH}" exec python3 -m emojify "$@"
        fi
    done
fi
[ -x "$ROOT/bundle/emojify" ] && exec "$ROOT/bundle/emojify" "$@"
echo "Emojify: no hay Python con PySide6 ni versión autónoma; vuelve a ejecutar install.sh." >&2
exit 1
