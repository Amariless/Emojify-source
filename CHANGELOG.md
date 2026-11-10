# Cambios

## 1.0.1

- Linux: con un programa que conserva el portapapeles (`wl-clip-persist`, incluido en Caelestia) el emoji se
  pegaba, pero salía el aviso de que la ventana no lo aceptó y los siguientes solo quedaban copiados.

## 1.0.0

**Windows**
- Emojify ahora funciona en Windows 10 y 11: instalador (solo para tu usuario, sin permisos de
  administrador) y versión portable.
- Win+. abre Emojify en lugar del panel de emojis de Windows. El emoji se escribe directamente en el chat,
  sin tocar el portapapeles.
- Banderas y los emojis más nuevos, con la fuente Twemoji incluida.

**Inserción más rápida y segura**
- El chat ya no pierde el foco al abrir el selector: Emojify lee el teclado mientras está abierto, así que
  pulsar Enter muchas veces seguidas nunca envía el mensaje.
- El emoji aparece en unos 5 ms. Si eliges varios mientras se pega uno, se pegan juntos.
- El portapapeles se guarda y se restaura sin necesitar el foco (protocolo Wayland data-control).
- Tildes y teclas muertas funcionan en el buscador; respeta tu distribución de teclado.
- Clic en el chat con el selector abierto: el teclado vuelve al chat y los clics en emojis siguen
  insertando.

**Más**
- Solo avisa de la actualización diaria de datos cuando hay emojis nuevos.
- Aviso cuando hay una versión nueva de Emojify (se puede desactivar).
- *Ajustes → Inserción → Diagnóstico*: qué funciona y cómo arreglar lo que no.
- El nombre del emoji aparece al pasar el ratón, y los lectores de pantalla lo leen.
- Tabla de atajos de teclado en *Ajustes → Acerca de*.
- Los errores inesperados quedan en `emojify.log`.
- La estrella de favoritos ya no se corta en la esquina de la selección.

## 0.3.0

- Primera versión pública para KDE Plasma 6.
