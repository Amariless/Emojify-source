#!/usr/bin/env bash
# Desinstala la instalación de usuario de Emojify. Tus ajustes e historial se conservan
# salvo que pases --purge.
set -euo pipefail

DATA="${XDG_DATA_HOME:-$HOME/.local/share}"
CONF="${XDG_CONFIG_HOME:-$HOME/.config}"
BIN="$HOME/.local/bin/emojify"

[[ -x "$BIN" ]] && "$BIN" --unsetup || true
systemctl --user disable --now emojify.service 2>/dev/null || true
systemctl --user disable --now emojify-ydotoold.service 2>/dev/null || true
rm -f "$CONF/systemd/user/emojify.service" "$CONF/systemd/user/emojify-ydotoold.service" "$DATA/dbus-1/services/org.emojify.Emojify.service" \
      "$DATA/applications/emojify.desktop" "$DATA"/icons/hicolor/*/apps/emojify-app.png \
      "$CONF/autostart/emojify.desktop" "$BIN"
rm -rf "$DATA/emojify/app" "$DATA/emojify/bundle" "$DATA/emojify/fonts" "$DATA/emojify/venv"
systemctl --user daemon-reload

if [[ "${1:-}" == "--purge" ]]; then
    rm -rf "$DATA/emojify" "$CONF/emojify" "${XDG_CACHE_HOME:-$HOME/.cache}/emojify"
fi
echo "Emojify desinstalado. La regla udev (si se creó) se deja como está; para quitarla:"
echo "  sudo rm -f /etc/udev/rules.d/70-emojify-input.rules /etc/modules-load.d/emojify-uinput.conf"
