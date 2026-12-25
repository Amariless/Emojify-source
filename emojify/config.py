"""User configuration stored in config.toml (~/.config/emojify, or %APPDATA%\\Emojify on Windows)."""

from __future__ import annotations

import sys
import tomllib
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path
from typing import Any

from . import paths

OPEN_VIEWS = ("recents", "favorites", "last_category")
POSITIONS = ("tray", "center", "cursor")
THEMES = ("auto", "system", "light", "dark")
METHODS = ("paste", "clipboard")

DEFAULT_TERMINALS = [
    "org.kde.konsole", "konsole", "org.kde.yakuake", "yakuake", "kitty", "alacritty", "foot", "footclient",
    "org.wezfurlong.wezterm", "wezterm", "com.mitchellh.ghostty", "ghostty", "xterm", "uxterm", "urxvt",
    "terminator", "tilix", "com.gexperts.tilix", "org.gnome.terminal", "gnome-terminal-server",
    "org.gnome.console", "kgx", "xfce4-terminal", "lxterminal", "st", "warp", "dev.warp.warp", "rio",
    "blackbox", "com.raggesilver.blackbox", "contour", "cool-retro-term",
]


@dataclass
class General:
    ui_language: str = ""  # "" = idioma del sistema
    shortcut: str = "Meta+."
    open_view: str = "recents"  # recents | favorites | last_category
    languages: list[str] = field(default_factory=lambda: ["es", "es-419", "en"])
    skin_tone: int = 0  # 0 = amarillo, 1 (claro) ... 5 (oscuro)
    close_on_select: bool = True  # cerrar la ventana al elegir un emoji
    shift_inverts: bool = True  # Shift hace lo contrario de close_on_select
    recents_max: int = 36


@dataclass
class Insertion:
    method: str = "paste"  # paste (pegar en la ventana activa) | clipboard (solo copiar)
    keep_in_clipboard: bool = False  # dejar el emoji en el portapapeles en vez de restaurar el anterior
    capture_keyboard: bool = True  # el chat conserva el foco; Emojify lee el teclado mientras está abierto
    paste_delay_ms: int = 0  # terminals always wait at least TERMINAL_MIN_DELAY_MS
    terminals: list[str] = field(default_factory=lambda: list(DEFAULT_TERMINALS))


@dataclass
class Window:
    position: str = "tray"  # tray (junto a la bandeja) | center | cursor
    pinned: bool = False  # abrir donde se dejó la última vez (botón 📌)
    show_in_taskbar: bool = True
    theme: str = "auto"  # auto (own palette, light/dark like the system) | system (desktop colors) | light | dark
    emoji_size: int = 32
    columns: int = 9
    rows: int = 6
    animations: bool = True
    blur: bool = True


@dataclass
class System:
    autostart: bool = True
    tray_icon: bool = sys.platform == "win32"  # Windows: the usual place to reach a resident app
    check_updates: bool = True
    check_app_updates: bool = True  # avisar cuando haya una versión nueva de Emojify


@dataclass
class Config:
    general: General = field(default_factory=General)
    insertion: Insertion = field(default_factory=Insertion)
    window: Window = field(default_factory=Window)
    system: System = field(default_factory=System)

    def validate(self) -> None:
        g, i, w = self.general, self.insertion, self.window
        from .i18n import UI_LANGUAGES

        if g.ui_language not in UI_LANGUAGES:
            g.ui_language = ""
        if g.open_view not in OPEN_VIEWS:
            g.open_view = "recents"
        g.languages = [l for l in g.languages if isinstance(l, str) and l] or ["en"]
        g.skin_tone = min(max(int(g.skin_tone), 0), 5)
        g.recents_max = min(max(int(g.recents_max), 0), 200)
        if i.method not in METHODS:
            i.method = "paste"
        i.paste_delay_ms = min(max(int(i.paste_delay_ms), 0), 1000)
        if w.position not in POSITIONS:
            w.position = "tray"
        if w.theme not in THEMES:
            w.theme = "auto"
        w.emoji_size = min(max(int(w.emoji_size), 16), 96)
        w.columns = min(max(int(w.columns), 4), 20)
        w.rows = min(max(int(w.rows), 2), 15)


def _merge(section: Any, values: dict[str, Any]) -> None:
    for f in fields(section):
        if f.name in values:
            value = values[f.name]
            default = getattr(section, f.name)
            if isinstance(default, bool):
                if isinstance(value, bool):
                    setattr(section, f.name, value)
            elif isinstance(default, int):
                if isinstance(value, int) and not isinstance(value, bool):
                    setattr(section, f.name, value)
            elif isinstance(default, list):
                if isinstance(value, list):
                    setattr(section, f.name, [str(v) for v in value])
            elif isinstance(value, type(default)):
                setattr(section, f.name, value)


def first_run(path: Path = paths.CONFIG_FILE) -> Config:
    """Config for a new user: search languages from the system locale; the interface stays on Automatic ("")."""
    from . import i18n

    cfg = Config()
    cfg.general.languages = i18n.default_search_languages()
    cfg.validate()
    save(cfg, path)
    return cfg


def _read(path: Path) -> dict[str, Any] | None:
    """The file's contents, {} without a file, None if it can't be read (a typo, half written...)."""
    try:
        with open(path, "rb") as fh:
            return tomllib.load(fh)
    except FileNotFoundError:
        return {}
    except (OSError, ValueError):  # TOMLDecodeError and UnicodeDecodeError are ValueErrors
        return None


def readable(path: Path = paths.CONFIG_FILE) -> bool:
    return _read(path) is not None


def load(path: Path = paths.CONFIG_FILE) -> Config:
    cfg = Config()
    data = _read(path) or {}
    for f in fields(cfg):
        if isinstance(data.get(f.name), dict):
            _merge(getattr(cfg, f.name), data[f.name])
    cfg.validate()
    return cfg


COMMENTS = {
    "general": {
        "ui_language": "Idioma de la interfaz: es, en, pt, fr, de, it (vacío = el del sistema)",
        "shortcut": "Atajo global (formato Qt, p. ej. \"Meta+.\" o \"Ctrl+Alt+E\")",
        "open_view": "Qué mostrar al abrir: recents | favorites | last_category",
        "languages": "Idiomas de búsqueda (el primero se usa para los nombres)",
        "skin_tone": "Tono de piel por defecto: 0 amarillo, 1 claro, 2 claro medio, 3 medio, 4 oscuro medio, 5 oscuro",
        "close_on_select": "Cerrar la ventana al elegir un emoji (false = sigue abierta y cada emoji se inserta al instante)",
        "shift_inverts": "Shift+Enter / Shift+clic hace lo contrario de close_on_select",
        "recents_max": "Cantidad de recientes a guardar",
    },
    "insertion": {
        "method": "paste = insertar solo en la ventana activa | clipboard = solo copiar al portapapeles",
        "keep_in_clipboard": "Dejar el emoji copiado en el portapapeles (false = restaurar lo que había antes)",
        "capture_keyboard": "Mientras el selector está abierto, Emojify lee el teclado y el chat no pierde el foco"
                            " (más rápido; nunca envía el mensaje por error)",
        "paste_delay_ms": "Espera extra tras devolver el foco antes de pegar (ms); las terminales esperan al menos 20",
        "terminals": "Clases de ventana que se tratan como terminal (pegan con Ctrl+Shift+V)",
    },
    "window": {
        "position": "Posición: tray (sobre la bandeja) | center | cursor (encima del ratón)",
        "pinned": "Abrir donde la dejaste al arrastrarla (botón 📌 de la ventana)",
        "show_in_taskbar": "Mostrar el icono en la barra de tareas mientras está abierta",
        "theme": "Tema: auto | system | light | dark",
        "emoji_size": "Tamaño de los emojis en píxeles lógicos",
        "columns": "Columnas de la cuadrícula",
        "rows": "Filas visibles de la cuadrícula",
        "animations": "Animaciones cortas al abrir/cerrar",
        "blur": "Desenfoque del fondo (si KWin lo permite)",
    },
    "system": {
        "autostart": "Iniciar con la sesión",
        "tray_icon": "Mostrar icono en la bandeja del sistema",
        "check_updates": "Buscar datos de emojis nuevos (una vez al día)",
        "check_app_updates": "Avisar cuando haya una versión nueva de Emojify (una vez al día)",
    },
}


def _toml_value(value: Any) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int):
        return str(value)
    if isinstance(value, list):
        return "[" + ", ".join(_toml_value(v) for v in value) + "]"
    text = str(value).replace("\\", "\\\\").replace('"', '\\"')
    return f'"{text}"'


def dumps(cfg: Config) -> str:
    lines = ["# Configuración de Emojify. Se recarga sola al guardar.", ""]
    for section, values in asdict(cfg).items():
        lines.append(f"[{section}]")
        for k, v in values.items():
            comment = COMMENTS.get(section, {}).get(k)
            if comment:
                lines.append(f"# {comment}")
            lines.append(f"{k} = {_toml_value(v)}")
        lines.append("")
    return "\n".join(lines)


def save(cfg: Config, path: Path = paths.CONFIG_FILE) -> bool:
    if not readable(path):
        paths.set_aside(path)  # edited by hand with a typo: keep the user's version
    return paths.write_atomic(path, dumps(cfg))
