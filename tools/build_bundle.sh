#!/usr/bin/env bash
# Self-contained Linux build (Python + Qt) with PyInstaller, into $BUILD/bundle/emojify.
#
# Python comes from python-build-standalone (through uv): built for glibc 2.17 with OpenSSL, libffi, zlib...
# inside, so nothing from the build machine raises the glibc floor. PySide6's wheels need glibc 2.28, so the
# bundle runs on Debian 11+, Ubuntu 20.04+, RHEL/Alma 8+, openSUSE Leap 15+ (with PySide6 6.9). The build fails if anything
# needs a newer glibc than GLIBC_MAX.
#
# Needs uv, binutils, patchelf and the libraries Qt's X11 plugin links to, so PyInstaller can collect the small xcb
# helpers (Debian/Ubuntu: libxcb-cursor0 libxcb-icccm4 libxcb-image0 libxcb-keysyms1 libxcb-render-util0
# libxcb-util1 libxcb-shape0 libegl1 libgl1 libxkbcommon0 libxkbcommon-x11-0 libfontconfig1 libdbus-1-3).
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
BUILD="${BUILD:-$ROOT/build}"
PY="${PYTHON_VERSION:-3.12}"
GLIBC_MAX="${GLIBC_MAX:-2.28}"
# 6.9.3 is the last PySide6 with manylinux_2_28 wheels; 6.10 and newer need glibc 2.34 (Ubuntu 22.04+,
# Debian 12+). PYSIDE="PySide6-Essentials" GLIBC_MAX=2.34 builds with the newest Qt instead.
PYSIDE="${PYSIDE:-PySide6-Essentials==6.9.3}"
VENV="$BUILD/venv"
OUT="$BUILD/bundle/emojify"

mkdir -p "$BUILD"
rm -rf "$BUILD/bundle" "$BUILD/pyinstaller"
uv venv --quiet --clear --python "$PY" --managed-python "$VENV"
uv pip install --quiet --python "$VENV/bin/python" pyinstaller fonttools "$PYSIDE"  # fonttools: tools/rename_font.py

cd "$ROOT"
"$VENV/bin/pyinstaller" --noconfirm --clean --name emojify --paths "$ROOT" --strip --log-level WARN \
    --distpath "$BUILD/bundle" --workpath "$BUILD/pyinstaller" --specpath "$BUILD" \
    --add-data "$ROOT/emojify/resources:emojify/resources" \
    --add-data "$ROOT/emojify/locales:emojify/locales" \
    --add-data "$ROOT/emojify/kwin:emojify/kwin" \
    --hidden-import emojify.app --hidden-import emojify.cli --hidden-import emojify.kde \
    --hidden-import emojify.x11 --hidden-import emojify.wayland --hidden-import emojify.portal \
    --hidden-import emojify.keygrab --hidden-import emojify.wlclip --hidden-import emojify.insert \
    --hidden-import emojify.inputdev --hidden-import emojify.ui.settings --hidden-import emojify.ui.welcome \
    --hidden-import PySide6.QtDBus --hidden-import PySide6.QtSvg \
    --exclude-module emojify.winhook --exclude-module emojify.win --exclude-module emojify.ipc \
    --exclude-module tkinter --exclude-module unittest --exclude-module pydoc \
    --exclude-module PySide6.QtQml --exclude-module PySide6.QtQuick --exclude-module PySide6.QtQuickWidgets \
    --exclude-module PySide6.QtOpenGL --exclude-module PySide6.QtPdf --exclude-module PySide6.QtWebEngineCore \
    --exclude-module PySide6.QtNetwork \
    "$ROOT/packaging/launch.py"

# Leave out the libraries every desktop system has: older copies can't read the system's newer font and
# keyboard configuration (and the AppImage must not carry libwayland-client). Qt's own libraries, ICU and
# the small X11 protocol helpers (libxcb-*, libSM, libICE) stay: GTK desktops often lack libxcb-cursor0, and
# minimal installs lack libxcb-render0/libxcb-shape0.
# libgthread and libxkbcommon-x11 are missing on some desktops: they go to fallback/, which packaging/launch.py
# only uses when the system lacks them. libxkbcommon goes along: both share private structures, so
# our libxkbcommon-x11 can't work with the system's libxkbcommon.
cd "$OUT/_internal"
mkdir fallback
for f in lib*.so*; do
    case $f in
        libpython*|libQt6*|libicu*|libpyside*|libshiboken*) ;;
        libgthread-2.0.so.0|libxkbcommon.so.0|libxkbcommon-x11.so.0)
            cp -L "$f" "fallback/$f" && rm -f "$f"
            command -v patchelf >/dev/null && patchelf --set-rpath '$ORIGIN:$ORIGIN/../PySide6/Qt/lib' "fallback/$f" ;;
        libxcb-*|libSM.so*|libICE.so*) ;;  # X11 protocol helpers: stable ABIs, often missing on GTK desktops
        *) rm -f "$f" ;;
    esac
done
# Qt plugins Emojify never uses (other platforms, GTK theme, image formats besides SVG/PNG...).
find . -path '*plugins*' \( -name 'libqgtk3.so' -o -path '*egldeviceintegrations*' -o -name 'libqeglfs.so' \
    -o -name 'libqlinuxfb.so' -o -name 'libqvnc.so' -o -name 'libqvkkhrdisplay.so' -o -name 'libqminimal*.so' \
    -o -path '*/plugins/generic/*' -o -path '*networkinformation*' -o -path '*tls*' \
    -o -name 'libivi-shell.so' -o -name 'libfullscreen-shell-v1.so' -o -name 'libwl-shell-plugin.so' \
    -o -name 'libqgif.so' -o -name 'libqtiff.so' -o -name 'libqwebp.so' -o -name 'libqjpeg.so' \
    -o -name 'libqicns.so' -o -name 'libqtga.so' -o -name 'libqwbmp.so' -o -name 'libqpdf.so' \) -delete
find . -path '*/Qt/translations' -prune -exec rm -rf {} + 2>/dev/null || true
# Qt libraries only the removed plugins use (nothing links QtNetwork: ipc.py is Windows-only).
rm -f {.,PySide6/Qt/lib}/libQt6EglFSDeviceIntegration.so* {.,PySide6/Qt/lib}/libQt6EglFsKmsSupport.so* \
    {.,PySide6/Qt/lib}/libQt6Network.so*
# The xcb helpers go next to Qt's libraries: their RUNPATH is $ORIGIN, and Qt 6.5+ dlopens libxcb-cursor at
# runtime, which only searches there (PyInstaller puts them in _internal/, never on the loader's path).
for f in libxcb-*.so* libSM.so* libICE.so*; do
    [ -e "$f" ] || continue
    mv -f "$(readlink -f "$f")" "PySide6/Qt/lib/${f}" && rm -f "$f"
    # They find each other (libxcb-cursor needs libxcb-render-util...) in their own folder.
    command -v patchelf >/dev/null && patchelf --set-rpath '$ORIGIN' "PySide6/Qt/lib/${f}"
done

cd "$ROOT"
find "$OUT" -path '*plugins/platforms/libqwayland-generic.so' | grep -q . || { echo "no Wayland plugin" >&2; exit 1; }
find "$OUT" -path '*plugins/platforms/libqxcb.so' | grep -q . || { echo "no X11 plugin" >&2; exit 1; }
[ -e "$OUT/_internal/PySide6/Qt/lib/libxcb-cursor.so.0" ] || { echo "libxcb-cursor.so.0 missing next to Qt" >&2; exit 1; }
for f in libgthread-2.0.so.0 libxkbcommon.so.0 libxkbcommon-x11.so.0; do
    [ -e "$OUT/_internal/fallback/$f" ] || { echo "$f missing in fallback/" >&2; exit 1; }
done
# Every xcb helper Qt's X11 plugin asks for must be in the bundle (libxcb.so.1 itself is a dependency).
missing=$(find "$OUT/_internal/PySide6/Qt/lib" "$OUT/_internal/PySide6/Qt/plugins/platforms" -name '*xcb*.so*' -exec objdump -p {} + \
    | awk '$1 == "NEEDED" && $2 ~ /^libxcb-/ { print $2 }' | sort -u \
    | while read -r lib; do [ -e "$OUT/_internal/PySide6/Qt/lib/$lib" ] || echo "$lib"; done)
[ -z "$missing" ] || { echo "missing next to Qt:" $missing >&2; exit 1; }
# Except the spare libxkbcommon (glibc 2.33 when built on Ubuntu 22.04): older systems just go on without it.
need=$(find "$OUT" -type f \( -name '*.so*' -o -name emojify \) ! -path '*/fallback/libxkbcommon.so.0' -exec objdump -T {} + 2>/dev/null \
    | grep -oE 'GLIBC_[0-9]+\.[0-9]+(\.[0-9]+)?' | sed 's/GLIBC_//' | sort -Vu | tail -1)
echo "bundle: $(du -sh "$OUT" | cut -f1), needs glibc $need"
if [ "$(printf '%s\n%s\n' "$need" "$GLIBC_MAX" | sort -V | tail -1)" != "$GLIBC_MAX" ]; then
    echo "error: the bundle needs glibc $need, more than $GLIBC_MAX" >&2
    find "$OUT" -type f \( -name '*.so*' -o -name emojify \) -exec sh -c \
        'objdump -T "$1" 2>/dev/null | grep -q "GLIBC_$2" && echo "  $1"' _ {} "$need" \; >&2
    exit 1
fi
