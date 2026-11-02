# Emojify

Selector de emojis para **KDE Plasma** y **Windows** que se abre con **Meta+.** (Win+. en Windows) e
**inserta el emoji directamente** en la ventana donde estás escribiendo: WhatsApp, Discord, Telegram, el
navegador, la terminal… Sin copiar y pegar a mano.

- Abre al instante: la app queda residente.
- Funciona como un **teclado en pantalla**: el chat nunca pierde el foco. Mientras el selector está abierto,
  lo que escribes va al buscador y ninguna tecla llega al chat, así que poner muchos emojis seguidos (aunque
  aprietes Enter muy rápido) **nunca envía el mensaje** por error.
- Muestra tus **recientes** al abrir.
- Busca en **español, español latinoamericano e inglés a la vez** ("corazón" = "heart"), sin importar
  mayúsculas ni tildes y con tolerancia a errores ("corzon").
- Tonos de piel (Espacio), secuencias ZWJ y banderas. Oculta lo que tu fuente no puede dibujar.
- Funciona 100 % sin conexión. Una vez al día busca datos nuevos de emojis y avisa solo si hay emojis nuevos.

## Instalación

### Windows 10 / 11

Descarga `Emojify-<versión>-windows-setup.exe` de la
[página de descargas](https://github.com/Amariless/Emojify-releases/releases/latest) y ejecútalo. Se instala
solo para tu usuario (no pide permisos de administrador), arranca con Windows y queda en la bandeja del
sistema. También hay una versión portable (`.zip`). Se desinstala desde *Configuración → Aplicaciones*.

**Win+.** abre Emojify en lugar del panel de emojis de Windows. Si prefieres otro atajo, cámbialo en los
ajustes de Emojify.

### Linux (KDE Plasma 6)

#### Opción A: script de usuario (recomendado para probar)

```bash
./install.sh
```

Qué hace:

1. Instala lo que falte con el gestor de tu distro (`pacman`, `apt`, `dnf` o `zypper`; pide sudo solo si
   hace falta): PySide6, ydotool, libnotify, kwriteconfig6, Noto Color Emoji y python-evdev. Si tu distro
   no empaqueta PySide6, lo instala con pip en un entorno virtual. En ese caso funciona igual, pero sin el
   tema de KDE ni el desenfoque.
2. Si tu usuario no puede escribir en `/dev/uinput`, crea `/etc/udev/rules.d/60-emojify-uinput.rules`
   (etiqueta `uaccess`: solo el usuario de la sesión activa tiene acceso, no hace falta el grupo `input`).
3. Copia la app a `~/.local/share/emojify/app` y crea `~/.local/bin/emojify`.
4. Instala el servicio systemd de usuario `emojify.service`, la activación por D-Bus, el `.desktop` y el icono.
5. Activa `ydotool.service` de usuario (Arch lo trae; en otras distros crea `emojify-ydotoold.service`) y
   `emojify.service`.
6. Ejecuta `emojify --setup` (script de KWin, atajo y conflicto con el selector de Plasma).

Para desinstalar: `./uninstall.sh` (añade `--purge` para borrar también ajustes e historial).

#### Opción B: paquete (PKGBUILD)

```bash
cd packaging
makepkg -si
```

Luego, como tu usuario:

```bash
systemctl --user enable --now ydotool.service emojify.service
```

```bash
emojify --setup
```

No mezcles las dos opciones. Si ya usaste `install.sh`, primero ejecuta `./uninstall.sh`.

## Uso

| Tecla | Acción |
|---|---|
| **Meta+.** (Win+. en Windows) | Abrir / cerrar el selector (configurable) |
| Escribir | Buscar (no hace falta hacer clic) |
| ← ↑ → ↓, RePág/AvPág | Moverse por la cuadrícula, incluso mientras escribes |
| **Enter** / clic | Insertar el emoji al instante (y cerrar, si "Cerrar la ventana" está activado) |
| Pasar el ratón | Muestra el nombre del emoji |
| **Shift+Enter** / Shift+clic | Lo contrario: insertar sin cerrar, o insertar y cerrar |
| Esc | Limpiar la búsqueda o cerrar (en ese orden) |
| Tab / Shift+Tab, **Shift+← / Shift+→** | Pestaña anterior / siguiente (Recientes, Favoritos, categorías) |
| **Espacio** (búsqueda vacía) | Elegir el tono de piel del emoji seleccionado: aparece el mismo emoji en cada tono; ← → y Enter, o clic. El tono elegido se recuerda para ese emoji |
| Ctrl+D o clic derecho | Añadir/quitar de favoritos (clic derecho: copiar, copiar nombre…) |
| Ctrl+0 … Ctrl+5 | Tono de piel: amarillo, claro … oscuro |
| Ctrl+, | Ajustes |

**Modo "seguir abierta"** (desactiva *Cerrar la ventana al elegir un emoji* en los ajustes, o usa Shift+Enter
para un solo emoji): cada Enter o clic inserta al
instante y el selector sigue abierto, así que puedes poner varios seguidos, moverte con las flechas o buscar
otro. Si haces **clic en el chat** para seguir escribiendo, el teclado vuelve al chat y los clics en los emojis
siguen insertando. Para volver a buscar, haz clic en el buscador o pulsa Meta+..

Se cierra con ✕, con Esc (con la búsqueda vacía) o con Meta+.. En el modo "cerrar al elegir" también se
cierra al hacer clic fuera. Alt+Tab, Meta+otra tecla o Meta solo cierran el selector y van al sistema.

**Posición**: por defecto aparece sobre la bandeja del sistema, en la esquina de la barra de tareas de la
pantalla activa. El botón de **pin** (se ve clavado cuando está activo) la fija: arrástrala por cualquier zona vacía y se abrirá ahí. **Cada pantalla
recuerda su propia posición**; en una pantalla donde todavía no la fijaste, aparece sobre la bandeja. Con
clic derecho en el pin eliges "Sobre la bandeja", "Centrada" o "Encima del ratón".

**Idioma**: la interfaz está en español, inglés, portugués, francés, alemán e italiano. En el primer
arranque se usa el idioma del sistema, y también se eligen los idiomas de búsqueda según el sistema
(por ejemplo `es_CO` → `es`, `es-419` y `en`). Se cambia en Ajustes → General → Idioma.

Línea de comandos:

```text
emojify              alternar el selector (arranca el servicio si no está corriendo)
emojify --settings   ajustes
emojify --update     buscar datos nuevos de emojis (--force para descargar igual)
emojify --setup      (re)configurar la integración con el escritorio
emojify --unsetup    quitar la integración (en Plasma devuelve Meta+. a su selector)
emojify --quit       cerrar la instancia residente
```

## Cómo se inserta el emoji (y por qué así)

**En Windows** es sencillo: un *hook* de teclado de bajo nivel atiende el atajo (antes que el panel de
emojis del sistema) y, mientras el selector está abierto, manda las teclas al buscador en vez de al chat.
La ventana del selector no se activa nunca (igual que el teclado en pantalla de Windows), y el emoji se
escribe en el chat con `SendInput` como caracteres Unicode. El portapapeles no se toca.

**En Plasma Wayland** ninguna app puede "escribir" texto Unicode en otra ventana: ydotool y el portal
RemoteDesktop/libei solo envían códigos de teclas físicas, no caracteres. La única vía sin portapapeles sería
un método de entrada (fcitx5/ibus), que reemplaza tu configuración de teclado y no funciona bien en
Chromium/Electron sin flags. Emojify usa el portapapeles de forma transparente:

1. El selector se abre **sin quitarle el foco al chat** (una regla de KWin). Emojify **toma el teclado
   físico** (evdev) y traduce las teclas con tu distribución de teclado, tildes y teclas muertas incluidas,
   para el buscador. Por eso ninguna tecla llega al chat mientras eliges.
2. Al abrir, guarda una copia de lo que tenías en el portapapeles. Lo hace con el protocolo *data-control*
   de Wayland (el mismo que usa Klipper), que no necesita el foco.
3. Al elegir, pone el emoji en el portapapeles, marcado para que **Klipper no lo guarde en el historial**.
4. Envía **Ctrl+V** con `ydotoold`, o **Ctrl+Shift+V** en terminales. Como el chat ya tiene el foco, el
   emoji aparece en unos 5 ms.
5. Al terminar, **restaura lo que tenías copiado**. Si eliges varios mientras se pega uno, se pegan juntos.

Sin el grupo `input` o sin python-evdev, Emojify vuelve al modo anterior: toma el foco y se lo devuelve al
chat para pegar. Ese modo también funciona, pero es algo más lento y un Enter muy rápido podría llegar al chat.

Si algo falla (ydotoold caído, o la ventana destino no aceptó el pegado), el emoji queda en el portapapeles
y aparece una notificación. Nunca falla en silencio. *Ajustes → Inserción → Diagnóstico* muestra qué
funciona y cómo arreglar lo que no.

Probado en: apps Qt nativas de Wayland, apps XWayland, Konsole, Brave/Chromium y Firefox.

## Qué toca en KDE

- **Script de KWin** `~/.local/share/kwin/scripts/emojify` (activado en `kwinrc` → `[Plugins] emojifyEnabled`).
  Registra el atajo y coloca la ventana (en Wayland las apps no pueden posicionarse solas). Sin captura del
  teclado, también le da el foco al selector y se lo devuelve al chat para pegar. Emojify le manda
  órdenes a través del título de su ventana, porque un script de KWin no puede recibir llamadas D-Bus.
  Lo ves en *Ajustes del sistema → Gestión de ventanas → Scripts de KWin*.
- **Regla de ventana** "Emojify: no robar el foco al hacer clic" en `kwinrulesrc`. Solo afecta al selector
  cuando su título contiene `|nofocus|`. La ves en *Ajustes del sistema → Reglas de ventana*;
  `emojify --unsetup` la quita.
- **Atajo**: queda en *Ajustes del sistema → Atajos → KWin → "Emojify: abrir el selector de emojis"*.
  Puedes cambiarlo ahí o en los ajustes de Emojify; los dos se mantienen sincronizados.
- **Conflicto con el selector de Plasma**: el *Selector de emojis* de Plasma (`plasma-emojier`) usa
  Meta+. por defecto. La primera vez, Emojify **le quita solo Meta+.** y le deja
  **Meta+Ctrl+Alt+Shift+Espacio**, así puedes seguir abriéndolo. `emojify --unsetup` lo deja como estaba.
  Si eliges un atajo que usa otro programa, se le quita a ese programa y se avisa con una notificación.

## Ajustes

Desde la ventana de ajustes (botón ⚙, `Ctrl+,` o `emojify --settings`) o editando
`config.toml` (`~/.config/emojify/` en Linux, `%APPDATA%\Emojify\` en Windows). En la ventana, los cambios se guardan con **Aplicar** o **Aceptar**.
**Cancelar** los descarta, y al cerrar con ✕ pregunta si quieres guardarlos. Cada sección tiene un botón
**Restablecer**. Si editas `config.toml` a mano, los cambios se aplican solos al guardar el archivo.

| Sección | Clave | Descripción |
|---|---|---|
| general | `ui_language` | Idioma de la interfaz: `es`, `en`, `pt`, `fr`, `de`, `it` (vacío = el del sistema) |
| | `shortcut` | Atajo global (`"Meta+."`, `"Ctrl+Alt+E"`…) |
| | `open_view` | Al abrir: `recents`, `favorites`, `last_category` |
| | `languages` | Idiomas de búsqueda; el primero se usa para los nombres |
| | `skin_tone` | 0 amarillo, 1 claro, 2 claro medio, 3 medio, 4 oscuro medio, 5 oscuro |
| | `close_on_select` | Cerrar la ventana al elegir (`false` = sigue abierta y cada emoji se inserta al instante) |
| | `shift_inverts` | Shift hace lo contrario de `close_on_select` |
| | `recents_max` | Cuántos recientes guardar |
| insertion | `method` | `paste` (insertar en la ventana) o `clipboard` (solo copiar) |
| | `keep_in_clipboard` | Dejar el emoji copiado (`false` = restaurar lo que había antes) |
| | `capture_keyboard` | Linux: el chat conserva el foco y Emojify lee el teclado mientras está abierto (`true` por defecto) |
| | `paste_delay_ms` | Espera extra antes de pegar (0 por defecto) |
| | `terminals` | Clases de ventana que pegan con Ctrl+Shift+V |
| window | `position` | `tray` (sobre la bandeja), `center`, `cursor` (encima del ratón) |
| | `pinned` | Abrir donde la dejaste al arrastrarla (botón de pin); una posición por pantalla, guardada en `state.json` |
| | `show_in_taskbar` | Mostrar el icono en la barra de tareas mientras está abierta |
| | `theme` | `system`, `light`, `dark` (por defecto sigue el esquema y el acento de Plasma) |
| | `emoji_size`, `columns`, `rows` | Tamaño de la cuadrícula |
| | `animations`, `blur` | Animación al abrir y fondo translúcido con desenfoque de KWin |
| system | `autostart`, `tray_icon` | Inicio con la sesión; icono en la bandeja (por defecto solo en Windows) |
| | `check_updates`, `check_app_updates` | Búsqueda diaria de datos de emojis nuevos y de versiones nuevas de Emojify |

Historial y favoritos: `state.json` (`~/.local/share/emojify/` o `%LOCALAPPDATA%\Emojify\`). Los errores
inesperados quedan en `emojify.log`, en la misma carpeta. El botón *Borrar historial* está en Ajustes → General.

## Datos e idiomas

- Fuentes: [Emojibase](https://emojibase.dev) (estructura, categorías, tonos, nombres `en`/`es`) y
  [Unicode CLDR](https://cldr.unicode.org) (anotaciones `es-419`).
- La app incluye una copia (`emojify/resources/emojis.json.gz`). `emojify --update` descarga la versión
  más reciente, **la valida** y recién ahí reemplaza `~/.local/share/emojify/emojis.json.gz`. Un fallo de red
  o datos inválidos nunca tocan la copia que funciona.
- Con `check_updates = true` revisa una vez al día, en segundo plano, si hay una versión nueva de Emojibase o CLDR.

**Añadir un idioma de la interfaz**: copia `emojify/locales/en.json` a `<código>.json`, traduce los
valores (las claves son el texto original en español) y añade el código a `UI_LANGUAGES` en
`emojify/i18n.py`. `tests/test_i18n.py` avisa si falta algún texto o algún marcador `{...}`.

**Añadir un idioma de búsqueda**: márcalo en Ajustes → General → Idiomas, o añádelo a `languages` en `config.toml`
(p. ej. `["es", "es-419", "en", "pt"]`). Emojify descarga lo que falte automáticamente. Puedes usar cualquier
código de Emojibase (`pt`, `fr`, `de`, `it`, `ja`…) o de CLDR (`ca`, `gl`, `eu`, `pt-PT`…). Los subidiomas
heredan del idioma padre (`es-419` → `es`).

## Compatibilidad

| | Estado |
|---|---|
| Arch, CachyOS, EndeavourOS, Manjaro | Probado en CachyOS (Plasma 6.8, Wayland). `install.sh` o PKGBUILD |
| Fedora KDE (40+), openSUSE Tumbleweed, Kubuntu 24.10+, KDE neon, Debian 13 | `install.sh` instala los paquetes con `dnf`, `zypper` o `apt` (sin probar) |
| Plasma 6 en X11 | Debería funcionar: KWin, ydotool y el portapapeles se comportan igual (sin probar) |
| Plasma 5 (Debian 12, Kubuntu 22.04/24.04) | No: el script de KWin usa la API de Plasma 6 |
| GNOME, Sway, Hyprland, otros | No: el atajo, la posición y el foco dependen del script de KWin |
| Windows 10 / 11 (64 bits) | Instalador o portable. Se prueba en Windows 11 automáticamente en cada versión |
| macOS | No |

Requisitos: Python ≥ 3.11, PySide6 ≥ 6.5, ydotool ≥ 1.0 (la versión 0.1.x de Debian 12 no sirve),
`kwriteconfig6`, `dbus-send` y una fuente de emojis a color. Recomendado: `python-evdev` y estar en el
grupo `input` (para que el chat no pierda el foco). Windows: nada, el instalador lo trae todo.

## Solución de problemas

**El atajo no hace nada.** Revisa que el script esté activo:

```bash
qdbus6 org.kde.KWin /Scripting org.kde.kwin.Scripting.isScriptLoaded emojify
```

Si da `false`, ejecuta `emojify --setup`. Comprueba también en *Ajustes del sistema → Atajos → KWin* que
"Emojify" tenga Meta+. y que nada más lo use.

**Se abre pero el emoji no se pega (llega una notificación).** ydotoold no está corriendo o no tiene acceso
a `/dev/uinput`:

```bash
systemctl --user status ydotool.service
```

```bash
ls -l /dev/uinput
```

Vuelve a ejecutar `./install.sh` para crear la regla udev. Mientras tanto, el emoji queda en el portapapeles.

**En una app concreta se pega tarde o no se pega.** Sube `paste_delay_ms` (por ejemplo a 80). Si es una
terminal que no está en la lista, añade su clase de ventana a `terminals`. Para ver la clase: *Ajustes del
sistema → Gestión de ventanas → Reglas de ventana → Detectar propiedades de ventana*.

**Al borrar una bandera en la barra de direcciones de Brave/Chrome queda una letra (🇨🇴 → 🇨).** No es
Emojify: una bandera son dos "letras regionales" y el omnibox de Chromium las borra de a una. Pasa igual
si pegas la bandera a mano. En los cuadros de texto normales se borra entera.

**Se pega lo que tenía copiado antes.** La app destino tardó más de lo normal en leer el portapapeles. Sube
`paste_delay_ms` o activa `keep_in_clipboard`.

**Wayland vs X11.** Está hecho y probado para Plasma Wayland. En Plasma X11 funciona igual: KWin, ydotool y
el portapapeles se comportan igual, aunque no lo probé. Fuera de KDE no funcionan el atajo ni la posición,
porque dependen del script de KWin.

**El chat pierde el foco al abrir Emojify** (Linux). Falta la captura del teclado: mira *Ajustes →
Inserción → Diagnóstico*. Normalmente basta con `sudo usermod -aG input $USER` y volver a iniciar sesión.

**Windows: Win+. sigue abriendo el panel de Windows.** Emojify no está corriendo (búscalo en el menú Inicio)
o un programa con permisos de administrador tiene el foco: Windows no deja que una app normal lea el teclado
de una ventana de administrador.

**Registros** (con `EMOJIFY_DEBUG=1` en el servicio se ven los tiempos de cada paso):

```bash
journalctl --user -u emojify -f
```

## Desarrollo

```text
emojify/
  builder.py     descarga, fusión Emojibase + CLDR, validación y reemplazo atómico
  emojidata.py   modelo en memoria (Emoji, grupos, tonos, populares)
  search.py      normalización, índice, ranking y tolerancia a errores
  config.py      config.toml (lectura, validación, escritura comentada)
  state.py       recientes, conteo de uso, favoritos
  app.py         servicio residente, bandeja, actualizaciones, flujo de inserción
  desktop.py     elige la integración del sistema: kde.py o win.py
  insert.py      Linux: portapapeles + ydotoold + restauración
  wlclip.py      Linux: portapapeles sin foco (protocolo Wayland data-control)
  keygrab.py     Linux: captura del teclado (evdev) y traducción (xkbcommon)
  kde.py         Linux: script KWin, atajos (kglobalaccel), notificaciones, autoinicio
  winhook.py     Windows: hooks de teclado/ratón, atajo, SendInput
  win.py, ipc.py Windows: notificaciones, autoinicio, instancia única
  appupdate.py   aviso de versiones nuevas
  i18n.py        traducciones de la interfaz (catálogos en locales/*.json, textos fuente en español)
  ui/            selector (picker.py), cuadrícula, ajustes, estilo común (chrome.py), iconos, tema, efectos
  kwin/          script de KWin (atajo, posición, foco)
```

Tests (`pacman -S python-pytest`):

```bash
QT_QPA_PLATFORM=offscreen python -m pytest
```

La build de Windows (PyInstaller + Inno Setup) y una prueba de extremo a extremo en un escritorio
Windows real corren en GitHub Actions (`.github/workflows/build.yml`, `tools/win_e2e.py`).

Ejecutar sin instalar, desde el repo:

```bash
python -m emojify --daemon
```

Copyright © 2026 Amariles. Todos los derechos reservados (ver `LICENSE`). Los datos de emojis son de
Emojibase (MIT) y Unicode CLDR (licencia Unicode).

## Créditos

- Icono de la app: [Sofyan Rofiq](https://www.flaticon.es/autores/sofyan-rofiq) (Flaticon).
- Datos: [Emojibase](https://emojibase.dev) y [Unicode CLDR](https://cldr.unicode.org).
- Emojis: Noto Color Emoji (Google) en Linux; en Windows, [Twemoji](https://github.com/mozilla/twemoji-colr)
  (Twitter/X, CC-BY 4.0).
