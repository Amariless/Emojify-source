#!/usr/bin/env bash
# AppImage, .deb and .rpm from the self-contained build (tools/build_bundle.sh), into dist/.
#   BUNDLE=<onedir folder> (default build/bundle/emojify)  FONT=<NotoColorEmoji.ttf> (optional)
# Needs: dpkg-deb, rpmbuild, zsyncmake, the bundle's venv (for the icons), and network once for the pinned
# appimagetool and AppImage runtime (or TOOLS_DIR=<folder that has them>). Each package gets a .sha256 file: the in-app updater checks it.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
BUILD="${BUILD:-$ROOT/build}"
DIST="${DIST:-$ROOT/dist}"
BUNDLE="${BUNDLE:-$BUILD/bundle/emojify}"
FONT="${FONT:-}"
VERSION=$(python3 -c "import sys; sys.path.insert(0, '$ROOT'); import emojify; print(emojify.__version__)")
PY="$BUILD/venv/bin/python"
[ -x "$PY" ] || PY=python3
STAGE="$BUILD/stage"
mkdir -p "$DIST"

# -- common tree: the app in $1, launcher, menu entry, icons, D-Bus activation, user service ---------------
tree() {  # tree <root> <app dir inside root, e.g. /opt/emojify>
    local root="$1" app="$2"
    rm -rf "$root"
    mkdir -p "$root$app" "$root/usr/bin" "$root/usr/share/applications" "$root/usr/share/dbus-1/services" \
        "$root/usr/lib/systemd/user" "$root/usr/share/doc/emojify" "$root/usr/share/metainfo"
    cp -a "$BUNDLE/." "$root$app/"
    if [ -n "$FONT" ]; then
        install -d "$root$app/_internal/emojify/resources/fonts"
        "$PY" "$ROOT/tools/rename_font.py" "$FONT" "$root$app/_internal/emojify/resources/fonts/EmojifyColorEmoji.ttf"
        chmod 644 "$root$app/_internal/emojify/resources/fonts/EmojifyColorEmoji.ttf"
    fi
    ln -s "$app/emojify" "$root/usr/bin/emojify"
    sed "s|@EXEC@|emojify|g" "$ROOT/packaging/emojify.desktop" > "$root/usr/share/applications/emojify.desktop"
    printf '[D-BUS Service]\nName=org.emojify.Emojify\nExec=/usr/bin/emojify --daemon\nSystemdService=emojify.service\n' \
        > "$root/usr/share/dbus-1/services/org.emojify.Emojify.service"
    sed "s|@EXEC@|/usr/bin/emojify|g" "$ROOT/packaging/emojify.service" > "$root/usr/lib/systemd/user/emojify.service"
    QT_QPA_PLATFORM=offscreen "$PY" "$ROOT/packaging/make_icons.py" "$ROOT/emojify/resources/emojify.png" \
        "$root/usr/share/icons/hicolor" >/dev/null
    install -m644 "$ROOT/LICENSE" "$root/usr/share/doc/emojify/copyright"
    install -m644 "$ROOT/THIRD-PARTY-NOTICES.md" "$root/usr/share/doc/emojify/THIRD-PARTY-NOTICES.md"
    install -m644 "$ROOT/packaging/70-emojify-input.rules" "$root/usr/share/doc/emojify/70-emojify-input.rules"
    install -m644 "$ROOT/packaging/io.github.amariless.Emojify.metainfo.xml" "$root/usr/share/metainfo/"
}

sha() { (cd "$(dirname "$1")" && sha256sum "$(basename "$1")" > "$(basename "$1").sha256"); }

# -- .deb ---------------------------------------------------------------------------------------------
tree "$STAGE/deb" /opt/emojify
mkdir -p "$STAGE/deb/DEBIAN"
size=$(du -sk "$STAGE/deb" | cut -f1)
cat > "$STAGE/deb/DEBIAN/control" <<EOF
Package: emojify
Version: $VERSION
Architecture: amd64
Maintainer: Amariless <179225926+Amariless@users.noreply.github.com>
Installed-Size: $size
Depends: libc6 (>= 2.28), libxkbcommon0, libxkbcommon-x11-0, libfontconfig1, libfreetype6, libdbus-1-3, dbus-bin | dbus, libegl1, libgl1, libglib2.0-0 | libglib2.0-0t64, libx11-6, libx11-xcb1, libxcb1, libstdc++6, libgcc-s1 | libgcc1, zlib1g, libzstd1
Recommends: libxtst6, libwayland-client0, libwayland-cursor0, libwayland-egl1
Section: utils
Priority: optional
Homepage: https://github.com/Amariless/Emojify
Description: Emoji, kaomoji and symbol picker that types into the active window
 Opens with Super+. on X11 desktops, GNOME, Sway, Hyprland, river and Plasma,
 searches in several languages at once and inserts the emoji where you are
 typing. Works offline.
EOF
cat > "$STAGE/deb/DEBIAN/postinst" <<'EOF'
#!/bin/sh
set -e
command -v update-desktop-database >/dev/null && update-desktop-database -q /usr/share/applications || true
command -v gtk-update-icon-cache >/dev/null && gtk-update-icon-cache -q /usr/share/icons/hicolor || true
exit 0
EOF
chmod 755 "$STAGE/deb/DEBIAN/postinst"
DEB="$DIST/emojify_${VERSION}_amd64.deb"
dpkg-deb --root-owner-group -Zxz --build "$STAGE/deb" "$DEB" >/dev/null
sha "$DEB"

# -- .rpm ---------------------------------------------------------------------------------------------
tree "$STAGE/rpm/root" /opt/emojify
mkdir -p "$STAGE/rpm/"{BUILD,RPMS,SPECS,SOURCES,SRPMS}
cat > "$STAGE/rpm/SPECS/emojify.spec" <<EOF
Name: emojify
Version: $VERSION
Release: 1
Summary: Emoji, kaomoji and symbol picker that types into the active window
License: MIT
URL: https://github.com/Amariless/Emojify
BuildArch: x86_64
# The bundled Qt and Python provide their own libraries: only the system ones are required, by soname,
# so the same package installs on Fedora and openSUSE.
AutoReqProv: no
Requires: /usr/bin/dbus-send
Requires: libxkbcommon.so.0()(64bit), libxkbcommon-x11.so.0()(64bit), libfontconfig.so.1()(64bit)
Requires: libfreetype.so.6()(64bit), libdbus-1.so.3()(64bit), libEGL.so.1()(64bit), libGL.so.1()(64bit)
Requires: libglib-2.0.so.0()(64bit), libX11.so.6()(64bit), libX11-xcb.so.1()(64bit), libxcb.so.1()(64bit)
Requires: libgthread-2.0.so.0()(64bit), libstdc++.so.6()(64bit), libgcc_s.so.1()(64bit), libz.so.1()(64bit), libzstd.so.1()(64bit)
Recommends: libXtst.so.6()(64bit), libwayland-client.so.0()(64bit), libwayland-cursor.so.0()(64bit), libwayland-egl.so.1()(64bit)

%description
Opens with Super+. on X11 desktops, GNOME, Sway, Hyprland, river and Plasma, searches in several
languages at once and inserts the emoji where you are typing. Works offline.

%global __os_install_post %{nil}
%global debug_package %{nil}

%install
cp -a $STAGE/rpm/root/. %{buildroot}/

%files
/opt/emojify
/usr/bin/emojify
/usr/share/applications/emojify.desktop
/usr/share/dbus-1/services/org.emojify.Emojify.service
/usr/lib/systemd/user/emojify.service
/usr/share/icons/hicolor/*/apps/emojify-app.png
/usr/share/doc/emojify
/usr/share/metainfo/io.github.amariless.Emojify.metainfo.xml
EOF
rpmbuild --quiet --define "_topdir $STAGE/rpm" --define "_build_id_links none" -bb "$STAGE/rpm/SPECS/emojify.spec"
RPM="$DIST/emojify-$VERSION-1.x86_64.rpm"
cp "$STAGE/rpm/RPMS/x86_64/emojify-$VERSION-1.x86_64.rpm" "$RPM"
sha "$RPM"

# -- AppImage -----------------------------------------------------------------------------------------
APPDIR="$STAGE/Emojify.AppDir"
tree "$APPDIR" /usr/lib/emojify
rm -f "$APPDIR/usr/bin/emojify" && ln -s ../lib/emojify/emojify "$APPDIR/usr/bin/emojify"
rm -rf "$APPDIR/usr/lib/systemd"  # the AppImage starts itself through XDG autostart
cp "$APPDIR/usr/share/applications/emojify.desktop" "$APPDIR/emojify.desktop"
cp "$APPDIR/usr/share/icons/hicolor/256x256/apps/emojify-app.png" "$APPDIR/emojify-app.png"
ln -sf emojify-app.png "$APPDIR/.DirIcon"
cat > "$APPDIR/AppRun" <<'EOF'
#!/bin/sh
HERE="$(dirname "$(readlink -f "$0")")"
exec "$HERE/usr/lib/emojify/emojify" "$@"
EOF
chmod 755 "$APPDIR/AppRun"
# Fixed versions, checked against their SHA-256. The type2 runtime is static (musl + fuse3 built in), so
# the AppImage opens without libfuse2, which Fedora 45 and Ubuntu 26.04 no longer install.
RUNTIME_URL=https://github.com/AppImage/type2-runtime/releases/download/20251108/runtime-x86_64
RUNTIME_SHA=2fca8b443c92510f1483a883f60061ad09b46b978b2631c807cd873a47ec260d
TOOL_URL=https://github.com/AppImage/appimagetool/releases/download/1.9.1/appimagetool-x86_64.AppImage
TOOL_SHA=ed4ce84f0d9caff66f50bcca6ff6f35aae54ce8135408b3fa33abfc3cb384eb0
fetch() {  # fetch <url> <sha256> <dest>
    if [ ! -f "$3" ] || ! echo "$2  $3" | sha256sum -c --status; then
        curl -fsSL -o "$3" "$1"
        echo "$2  $3" | sha256sum -c --status || { echo "error: $1 doesn't match its SHA-256" >&2; rm -f "$3"; exit 1; }
    fi
    chmod +x "$3"
}
TOOLS="${TOOLS_DIR:-$BUILD}"
mkdir -p "$TOOLS"
fetch "$RUNTIME_URL" "$RUNTIME_SHA" "$TOOLS/runtime-x86_64-20251108"
fetch "$TOOL_URL" "$TOOL_SHA" "$TOOLS/appimagetool-1.9.1-x86_64.AppImage"
IMG="$DIST/Emojify-$VERSION-x86_64.AppImage"
UPDATE="gh-releases-zsync|Amariless|Emojify|latest|Emojify-*-x86_64.AppImage.zsync"
rm -f "$IMG" "$IMG.zsync"
( cd "$DIST" && APPIMAGE_EXTRACT_AND_RUN=1 ARCH=x86_64 "$TOOLS/appimagetool-1.9.1-x86_64.AppImage" --no-appstream \
    --runtime-file "$TOOLS/runtime-x86_64-20251108" -u "$UPDATE" "$APPDIR" "$IMG" >/dev/null )
# The runtime must be static: no libfuse2 (nor any other library) needed to open the AppImage.
if ldd "$IMG" 2>&1 | grep -qvE "not a dynamic executable|statically linked"; then
    echo "error: the AppImage runtime is dynamic:" >&2; ldd "$IMG" >&2; exit 1
fi
sha "$IMG"

ls -la "$DIST"/emojify_*.deb "$DIST"/emojify-*.rpm "$DIST"/Emojify-*.AppImage
