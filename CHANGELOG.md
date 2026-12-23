# Cambios

## Sin publicar

- **Fuera de KDE:** Emojify funciona en Cinnamon (Linux Mint), XFCE, MATE, LXQt y GNOME en X11 sin permisos
  especiales: el atajo, la captura del teclado y el pegado van por el servidor X. En Sway y Hyprland registra
  su atajo y escribe con el teclado virtual de Wayland; en GNOME Wayland crea un atajo personalizado y, donde
  no puede pegar solo, copia el emoji y lo dice.
- Si **Super+. ya está ocupado**, Emojify lo detecta, avisa (en GNOME, dice qué lo usa) y deja elegir otro.
- **Bienvenida nueva:** prueba el atajo de verdad dentro de la ventana, elige tono de piel, tema, tamaño, si
  se cierra al elegir y el inicio con la sesión; dice qué escritorio detectó. Se puede volver a abrir desde
  Ajustes → Acerca de, la bandeja o `emojify --welcome`.
- Arreglado: un hilo despertaba dos veces por segundo aunque no se usara Emojify; un error al cerrar mientras
  se leía el portapapeles; la interfaz se congelaba hasta 3 s al arrancar en Plasma mientras configuraba KWin;
  y un cierre inesperado al arrancar con Qt de la distro cuando falta la fuente de algún kaomoji.
- `install.sh` ya no falla en distros sin systemd de usuario.

## 1.2.1

- **Bienvenida:** la primera vez que se abre Emojify, una ventanita deja elegir idioma, tema, tono de piel,
  dónde aparece el selector, si se cierra al elegir y si arranca al iniciar sesión.
- **Tus textos:** nueva pestaña Textos para guardar lo que escribes a menudo (firmas, respuestas, tus propios
  kaomoji). Ctrl+N o ＋ añade uno; clic derecho para editarlo o quitarlo. Se buscan como todo lo demás.
- **Asa para mover la ventana:** una pequeña barra arriba del selector para arrastrarlo cómodamente.
- **Palabras propias en Ajustes:** en General se ven todas, se cambian con doble clic y se quitan.
- Los kaomoji tienen nombre en portugués, francés, alemán e italiano, y las categorías de kaomoji y
  símbolos se encuentran en esos idiomas («chat», «Pfeil», «gatto»…).
- Kaomoji y símbolos que tus fuentes no pueden dibujar ya no salen como cuadritos vacíos, y los símbolos
  que se veían como emoji a color (☝ ⚡ ⚓) ya no aparecen en Símbolos.
- El clic derecho sobre un emoji con tonos ofrece «Tono de piel… (Espacio)»; el tono elegido se recuerda
  para ese emoji.
- **Retoques visuales:** desplegables con flecha propia; la fila de idioma lleva un globo y la palabra
  «Language»; títulos de sección más sobrios en Ajustes; los atajos se muestran como teclas; la pestaña
  Textos usa íconos propios, y el aviso de lista vacía queda centrado.
- **Más legible y accesible:** los textos secundarios, la selección y el anillo de foco ajustan su color
  para leerse bien en cualquier tema (también en los de poco contraste); todo control enfocado con Tab se
  marca; las casillas de idiomas usan el estilo de la app; los botones de solo ícono y los controles de
  Ajustes tienen nombre para lectores de pantalla; las tarjetas de Ajustes se elevan con una sombra suave.
- **Ctrl+C copia** el emoji, kaomoji, símbolo o texto que está bajo el ratón (o el seleccionado), y lo
  copiado se queda en el portapapeles aunque luego insertes otro.
- **Animaciones:** la selección se desliza entre celdas, la pestaña y la categoría activas se deslizan, el
  contenido aparece con un fundido corto al cambiar de categoría y las ventanas aparecen suavemente.
  Siguen el interruptor «Animaciones» y la velocidad de animación de Plasma.
- Linux, versión autónoma: usa los colores del tema de Plasma aunque estén escritos como `#rrggbb`
  (Caelestia y similares), y los sigue si cambian.

## 1.2.0

- **Kaomoji y símbolos** tienen su propio apartado: pestañas Emojis · Kaomoji · Símbolos arriba del
  selector (o Ctrl+Tab). Hay más de 300 kaomoji en 10 categorías (alegría, amor, vergüenza, tristeza,
  enojo, sorpresa, dudas, saludos, acción y animales) y unos 860 símbolos (flechas, matemáticas, números,
  monedas, puntuación, letras con acentos, signos, formas, adornos, líneas para cajas y griego). Los
  símbolos también aparecen si escribes su forma ASCII: `->` da →, `<=` da ≤, `(c)` da ©, `1/2` da ½.
  Si buscas algo que solo está en otro apartado, el selector te lo dice.
- **Shortcodes de Discord y Slack:** `:sob:`, `+1`, `thumbsup` o `joy` encuentran el emoji. La vista
  previa muestra su shortcode.
- **Palabras propias:** clic derecho en un emoji, «Palabras propias…» (o Ctrl+T), y escribe las palabras
  con las que tú lo buscas, separadas por comas. Salen primero en los resultados.
- **Lo reciente pesa más:** lo que usas a menudo ahora pierde la mitad de su peso cada 30 días sin usarlo,
  así lo que usas hoy sube antes que lo que usabas hace meses.
- Con algunos estilos de ventana (como Darkly) a cada fila le faltaba una columna y quedaba un hueco a la
  derecha. Ahora la cuadrícula siempre llena el ancho.

## 1.1.1

- Usa unos 15 MB menos de memoria. El índice de búsqueda ocupa la mitad con los mismos resultados, y en Linux
  las descargas (datos de emojis y avisos de versión) se hacen en un proceso aparte que termina al acabar.

## 1.1.0

**Linux: funciona sin depender de lo que tengas instalado**
- La release trae su propio Python, Qt y la fuente Noto Color Emoji. Si tu sistema tiene Python y
  PySide6, Emojify los usa (así conserva el desenfoque de KWin); si faltan, se borran o cambian de
  versión, usa los suyos sin que tengas que hacer nada.
- Ya no necesita python-evdev: lee el teclado directamente. Al desinstalar otro programa que lo había
  traído, el selector volvía al modo antiguo y un Enter rápido podía enviar el mensaje.
- Ya no necesita ydotool: pega con su propio teclado virtual.
- Las notificaciones ya no necesitan libnotify.
- El instalador no instala paquetes. Solo pide tu contraseña una vez si tu sesión no tiene acceso al
  teclado, y ya no hace falta estar en el grupo `input` ni cerrar sesión.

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
