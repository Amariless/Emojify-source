#!/usr/bin/env bash
# Instalación de usuario de Emojify. Uso: ./install.sh
# Funciona en cualquier distro x86_64 (Plasma, GNOME, Cinnamon, XFCE, MATE, LXQt, Sway, Hyprland...).
# No instala paquetes: la release trae Python, Qt y la fuente de emojis. Solo pide sudo en Plasma Wayland,
# si tu sesión todavía no puede leer el teclado (regla udev).
set -euo pipefail

SRC="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
DATA="${XDG_DATA_HOME:-$HOME/.local/share}"
CONF="${XDG_CONFIG_HOME:-$HOME/.config}"
APP="$DATA/emojify"
BIN="$HOME/.local/bin/emojify"
RULE=/etc/udev/rules.d/70-emojify-input.rules

say() { printf '\033[1;34m==>\033[0m %s\n' "$*"; }
warn() { printf '\033[1;33m!!\033[0m %s\n' "$*"; }
die() { printf '\033[1;31mxx\033[0m %s\n' "$*"; exit 1; }

# 0. Entorno
desk="${XDG_CURRENT_DESKTOP:-}"
session="${XDG_SESSION_TYPE:-}"
[[ -z "$session" && -n "${WAYLAND_DISPLAY:-}" ]] && session=wayland
[[ -z "$session" ]] && session=x11
kde=0; [[ "$desk" == *KDE* ]] && kde=1
if [[ $kde == 1 ]] && command -v kwin_wayland >/dev/null; then
    kwin_major=$(kwin_wayland --version 2>/dev/null | grep -oE '[0-9]+' | head -1 || echo 0)
    [[ "${kwin_major:-0}" -ge 6 ]] || die "Emojify necesita Plasma 6 (KWin ${kwin_major:-?} detectado)."
fi
say "Escritorio: ${desk:-desconocido} ($session)"

# 1. Acceso al teclado. Solo hace falta en Plasma Wayland: sirve para leer lo que escribes en la búsqueda
#    sin quitarle el foco al chat. En X11 lo da el servidor X; en GNOME Wayland se pega con el portal de
#    escritorio remoto (el sistema pregunta una vez); en Sway, Hyprland, niri, river, labwc y Wayfire, con
#    el protocolo de teclado virtual. Con el grupo «input» ya lo hay; si no, una regla udev.
needs_rule=0
if [[ "$session" == wayland && $kde == 1 ]]; then
    needs_rule=1
fi
in_input_group() { id -nG | tr ' ' '\n' | grep -qx input; }
[[ -n "${EMOJIFY_UPDATING:-}" ]] && needs_rule=0  # update from the app: no password prompt
if [[ $needs_rule == 1 ]] && ! { [[ -w /dev/uinput ]] && in_input_group; } && ! cmp -s "$SRC/packaging/70-emojify-input.rules" "$RULE"; then
    say "Dando a tu sesión acceso al teclado (regla udev con «uaccess»; pide tu contraseña una vez)"
    if sudo install -Dm644 "$SRC/packaging/70-emojify-input.rules" "$RULE"; then
        sudo rm -f /etc/udev/rules.d/60-emojify-uinput.rules  # older name
        echo uinput | sudo tee /etc/modules-load.d/emojify-uinput.conf >/dev/null
        sudo modprobe uinput || true
        sudo udevadm control --reload
        sudo udevadm trigger --subsystem-match=input --subsystem-match=misc
        sudo udevadm settle || true
    else
        warn "Sin la regla, Emojify solo copia los emojis al portapapeles. Vuelve a ejecutar ./install.sh cuando puedas."
    fi
fi

# 2. Programa: el código para el Python del sistema (cada versión compatible) y la versión autónoma.
#    El lanzador elige al arrancar: el sistema si tiene PySide6, si no la autónoma.
say "Copiando la app a $APP"
if [[ -z "${EMOJIFY_UPDATING:-}" ]]; then  # the app restarts itself after an update
    systemctl --user stop emojify.service 2>/dev/null || true
    "$BIN" --quit 2>/dev/null || true
fi
rm -rf "$APP/app" "$APP/bundle" "$APP/venv"
mkdir -p "$APP/app"
if [[ -d "$SRC/emojify" ]]; then  # checkout del código
    mkdir -p "$APP/app/src"
    cp -r "$SRC/emojify" "$APP/app/src/"
    find "$APP/app" -name __pycache__ -prune -exec rm -rf {} +
else
    cp -r "$SRC"/build/py3* "$APP/app/"
    [[ -d "$SRC/bundle" ]] && cp -a "$SRC/bundle" "$APP/bundle"
fi
if [[ -d "$SRC/fonts" ]]; then
    rm -rf "$APP/fonts"  # older releases shipped it as NotoColorEmoji.ttf
    mkdir -p "$APP/fonts"
    cp "$SRC"/fonts/*.ttf "$APP/fonts/"
fi
mkdir -p "$(dirname "$BIN")"
sed "s|@ROOT@|$APP|g" "$SRC/packaging/emojify-launcher.sh" > "$BIN"
chmod +x "$BIN"
if ! "$BIN" --version >/dev/null 2>&1; then
    if ldd --version 2>&1 | grep -qi musl; then
        die "Emojify no arranca: la versión autónoma necesita glibc. En Alpine y otras distros con musl, instala PySide6 del sistema (apk add py3-pyside6) y vuelve a ejecutar ./install.sh."
    fi
    die "Emojify no arranca: ni Python con PySide6 ni la versión autónoma funcionan."
fi
case ":$PATH:" in *":$HOME/.local/bin:"*) ;; *) warn "~/.local/bin no está en tu PATH; usa $BIN o añádelo.";; esac

subst() { sed "s|@EXEC@|$BIN|g" "$1"; }
install -d "$DATA/applications" "$DATA/dbus-1/services" "$CONF/systemd/user"
subst "$SRC/packaging/emojify.desktop" > "$DATA/applications/emojify.desktop"
subst "$SRC/packaging/org.emojify.Emojify.service" > "$DATA/dbus-1/services/org.emojify.Emojify.service"
subst "$SRC/packaging/emojify.service" > "$CONF/systemd/user/emojify.service"
rm -f "$DATA/icons/hicolor/scalable/apps/emojify.svg" "$DATA"/icons/hicolor/*/apps/emojify.png  # older icon names
if [[ -d "$SRC/icons/hicolor" ]]; then
    cp -r "$SRC/icons/hicolor" "$DATA/icons/"
else
    QT_QPA_PLATFORM=offscreen python3 "$SRC/packaging/make_icons.py" "$SRC/emojify/resources/emojify.png" "$DATA/icons/hicolor" \
        || warn "No se pudieron generar los iconos."
fi
touch "$DATA/icons/hicolor"
update-desktop-database "$DATA/applications" 2>/dev/null || true
kbuildsycoca6 >/dev/null 2>&1 || true

# 3. Servicio. Las versiones anteriores pegaban con ydotoold; ya no hace falta el servicio propio.
systemctl --user disable --now emojify-ydotoold.service 2>/dev/null || true
rm -f "$CONF/systemd/user/emojify-ydotoold.service"
systemctl --user daemon-reload 2>/dev/null || true  # sin systemd de usuario (MX, Devuan, Void): autostart XDG

# 4. Escritorio: en KDE el script de KWin, la regla de foco y el atajo (antes de arrancar el servicio, que
#    si no también lo instalaría a la vez); en GNOME un atajo personalizado. También el inicio con la sesión:
#    servicio systemd donde la sesión lo arranca (Plasma, GNOME), autostart XDG en los demás.
say "Configurando el escritorio"
if ! "$BIN" --setup; then
    [[ $kde == 1 ]] && warn "El script de KWin no se cargó; revisa Ajustes del sistema → Gestión de ventanas → Scripts de KWin"
fi
if [[ -n "${EMOJIFY_UPDATING:-}" ]]; then
    :  # the running Emojify restarts itself
elif systemctl --user is-enabled emojify.service >/dev/null 2>&1; then
    systemctl --user restart emojify.service
elif [[ $kde == 1 ]]; then
    systemctl --user enable emojify.service
    systemctl --user restart emojify.service
else
    setsid -f "$BIN" --daemon >/dev/null 2>&1 < /dev/null || true
fi

say "Listo. Pulsa Super+. (en Plasma, Meta+.) para abrir Emojify (ajustes: emojify --settings)."
