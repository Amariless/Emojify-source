#!/usr/bin/env bash
# Instalación de usuario de Emojify. Uso: ./install.sh
# Funciona en Arch/CachyOS/Manjaro, Debian/Ubuntu/Kubuntu/KDE neon, Fedora y openSUSE con Plasma 6.
# Solo pide sudo para instalar paquetes que falten o si /dev/uinput no es accesible.
set -euo pipefail

SRC="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
DATA="${XDG_DATA_HOME:-$HOME/.local/share}"
CONF="${XDG_CONFIG_HOME:-$HOME/.config}"
APP_DIR="$DATA/emojify/app"
VENV="$DATA/emojify/venv"
BIN="$HOME/.local/bin/emojify"
PY=python3

say() { printf '\033[1;34m==>\033[0m %s\n' "$*"; }
warn() { printf '\033[1;33m!!\033[0m %s\n' "$*"; }
die() { printf '\033[1;31mxx\033[0m %s\n' "$*"; exit 1; }

# 0. Entorno
[[ "${XDG_CURRENT_DESKTOP:-}" == *KDE* ]] || warn "No parece una sesión de KDE Plasma: el atajo y la posición dependen de KWin."
if command -v kwin_wayland >/dev/null; then
    kwin_major=$(kwin_wayland --version 2>/dev/null | grep -oE '[0-9]+' | head -1 || echo 0)
    [[ "${kwin_major:-0}" -ge 6 ]] || die "Emojify necesita Plasma 6 (KWin ${kwin_major:-?} detectado)."
fi
python3 -c 'import sys; sys.exit(sys.version_info < (3, 11))' || die "Emojify necesita Python 3.11 o superior."

# 1. Dependencias, con los nombres de paquete de cada distro
if command -v pacman >/dev/null; then
    PM=(sudo pacman -S --needed)
    PKG_QT=pyside6 PKG_YDO=ydotool PKG_NOTIFY=libnotify PKG_KCONF=kconfig PKG_DBUS=dbus
    PKG_FONT=noto-fonts-emoji PKG_EVDEV=python-evdev PKG_VENV=""
elif command -v apt-get >/dev/null; then
    PM=(sudo apt-get install -y)
    PKG_QT="python3-pyside6.qtwidgets python3-pyside6.qtdbus python3-pyside6.qtsvg" PKG_YDO=ydotool
    PKG_NOTIFY=libnotify-bin PKG_KCONF=libkf6config-bin PKG_DBUS=dbus-bin PKG_FONT=fonts-noto-color-emoji
    PKG_EVDEV=python3-evdev PKG_VENV=python3-venv
elif command -v dnf >/dev/null; then
    PM=(sudo dnf install -y)
    PKG_QT=python3-pyside6 PKG_YDO=ydotool PKG_NOTIFY=libnotify PKG_KCONF=kf6-kconfig PKG_DBUS=dbus-tools
    PKG_FONT=google-noto-color-emoji-fonts PKG_EVDEV=python3-evdev PKG_VENV=""
elif command -v zypper >/dev/null; then
    PM=(sudo zypper install -y)
    PKG_QT=python3-PySide6 PKG_YDO=ydotool PKG_NOTIFY=libnotify-tools PKG_KCONF=kf6-kconfig-imports
    PKG_DBUS=dbus-1-tools PKG_FONT=google-noto-coloremoji-fonts PKG_EVDEV=python3-evdev PKG_VENV=""
else
    PM=()
fi

missing=()
python3 -c 'import PySide6.QtDBus, PySide6.QtSvg' 2>/dev/null || missing+=($PKG_QT)
command -v ydotoold >/dev/null || missing+=($PKG_YDO)
command -v notify-send >/dev/null || missing+=($PKG_NOTIFY)
command -v kwriteconfig6 >/dev/null || missing+=($PKG_KCONF)
command -v dbus-send >/dev/null || missing+=($PKG_DBUS)
[[ -n "$(fc-list 'Noto Color Emoji' 2>/dev/null)" ]] || missing+=($PKG_FONT)
python3 -c 'import evdev' 2>/dev/null || missing+=($PKG_EVDEV)
if ((${#missing[@]})); then
    if ((${#PM[@]})); then
        say "Instalando dependencias: ${missing[*]}"
        "${PM[@]}" "${missing[@]}" || warn "Algunos paquetes no se pudieron instalar; sigo con lo que haya."
    else
        warn "Distro desconocida: instala a mano PySide6, ydotool (≥ 1.0), libnotify, kwriteconfig6, dbus-send, Noto Color Emoji y python-evdev."
    fi
fi

# PySide6 sin paquete en la distro: entorno virtual con pip (sin integración de tema de KDE ni blur).
if ! python3 -c 'import PySide6.QtDBus, PySide6.QtSvg' 2>/dev/null; then
    say "PySide6 no está disponible como paquete: lo instalo con pip en $VENV"
    [[ -n "$PKG_VENV" ]] && "${PM[@]}" $PKG_VENV || true
    python3 -m venv --system-site-packages "$VENV"
    "$VENV/bin/pip" install --upgrade PySide6 evdev
    PY="$VENV/bin/python"
fi
command -v ydotoold >/dev/null || die "Falta ydotool (≥ 1.0)."
"$PY" -c 'import evdev' 2>/dev/null || warn "Sin python-evdev: en modo «seguir abierta», una tecla pulsada mientras se pega podría llegar al chat."

# 2. Acceso a /dev/uinput para ydotoold (teclado virtual con el que se pega)
if [[ ! -w /dev/uinput ]]; then
    say "Dando acceso a /dev/uinput a tu sesión (regla udev con 'uaccess')"
    sudo install -Dm644 "$SRC/packaging/60-emojify-uinput.rules" /etc/udev/rules.d/60-emojify-uinput.rules
    echo uinput | sudo tee /etc/modules-load.d/emojify-uinput.conf >/dev/null
    sudo modprobe uinput
    sudo udevadm control --reload
    sudo udevadm trigger --name-match=uinput
fi
id -nG | tr ' ' '\n' | grep -qx input || warn "Tu usuario no está en el grupo «input»: no se podrá proteger el teclado durante el pegado (sudo usermod -aG input $USER y reinicia sesión)."

# 3. Programa: el código fuente si es un checkout, o el bytecode de la release para esta versión de Python
if [[ -d "$SRC/emojify" ]]; then
    APP_SRC="$SRC/emojify"
else
    PYV=$("$PY" -c 'import sys; print(f"py{sys.version_info[0]}{sys.version_info[1]}")')
    APP_SRC="$SRC/build/$PYV/emojify"
    [[ -d "$APP_SRC" ]] || die "Esta versión de Emojify no incluye Python ${PYV#py} (disponibles: $(ls "$SRC/build" | tr '\n' ' '))."
fi
say "Copiando la app a $APP_DIR"
rm -rf "$APP_DIR"
mkdir -p "$APP_DIR"
cp -r "$APP_SRC" "$APP_DIR/"
find "$APP_DIR" -name __pycache__ -prune -exec rm -rf {} +
mkdir -p "$(dirname "$BIN")"
cat > "$BIN" <<EOF
#!/bin/sh
PYTHONPATH="$APP_DIR\${PYTHONPATH:+:\$PYTHONPATH}" exec "$PY" -m emojify "\$@"
EOF
chmod +x "$BIN"
case ":$PATH:" in *":$HOME/.local/bin:"*) ;; *) warn "~/.local/bin no está en tu PATH; usa $BIN o añádelo.";; esac

subst() { sed "s|@EXEC@|$BIN|g" "$1"; }
install -d "$DATA/applications" "$DATA/dbus-1/services" "$CONF/systemd/user"
subst "$SRC/packaging/emojify.desktop" > "$DATA/applications/emojify.desktop"
subst "$SRC/packaging/org.emojify.Emojify.service" > "$DATA/dbus-1/services/org.emojify.Emojify.service"
subst "$SRC/packaging/emojify.service" > "$CONF/systemd/user/emojify.service"
rm -f "$DATA/icons/hicolor/scalable/apps/emojify.svg" "$DATA"/icons/hicolor/*/apps/emojify.png  # older icon names
QT_QPA_PLATFORM=offscreen "$PY" "$SRC/packaging/make_icons.py" "$APP_SRC/resources/emojify.png" "$DATA/icons/hicolor"
touch "$DATA/icons/hicolor"
update-desktop-database "$DATA/applications" 2>/dev/null || true
kbuildsycoca6 >/dev/null 2>&1 || true

# 4. Servicios. Arch trae ydotool.service de usuario; otras distros no (o lo traen como servicio del
#    sistema con root): en ese caso se usa uno propio.
say "Activando ydotoold y Emojify como servicios de usuario"
systemctl --user daemon-reload
if systemctl --user cat ydotool.service >/dev/null 2>&1; then
    systemctl --user enable --now ydotool.service
else
    sed "s|@YDOTOOLD@|$(command -v ydotoold)|g" "$SRC/packaging/emojify-ydotoold.service" > "$CONF/systemd/user/emojify-ydotoold.service"
    systemctl --user daemon-reload
    systemctl --user enable --now emojify-ydotoold.service
fi
systemctl --user stop emojify.service 2>/dev/null || true
"$BIN" --quit 2>/dev/null || true

# 5. KDE: script de KWin, regla de foco, atajo y conflicto con el selector de Plasma
#    (antes de arrancar el servicio, que si no también lo instalaría a la vez)
say "Configurando KDE"
"$BIN" --setup || warn "El script de KWin no se cargó; revisa Ajustes del sistema → Gestión de ventanas → Scripts de KWin"
systemctl --user enable emojify.service
systemctl --user restart emojify.service

say "Listo. Pulsa Meta+. para abrir Emojify (ajustes: emojify --settings)."
