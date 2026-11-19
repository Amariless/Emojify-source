#!/bin/sh
# Emojify: the system's Python and PySide6 when they work (KWin blur, native look);
# otherwise the self-contained build in bundle/, which needs nothing from the system.
ROOT="@ROOT@"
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
