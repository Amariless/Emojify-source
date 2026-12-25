"""Where the app keeps its files (XDG on Linux, %APPDATA% / %LOCALAPPDATA% on Windows)."""

from __future__ import annotations

import os
import sys
from pathlib import Path

from . import APP_ID


def _xdg(var: str, default: str) -> Path:
    value = os.environ.get(var)
    return Path(value) if value and os.path.isabs(value) else Path.home() / default


if sys.platform == "win32":
    CONFIG_DIR = Path(os.environ.get("APPDATA") or Path.home() / "AppData" / "Roaming") / "Emojify"
    DATA_DIR = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local") / "Emojify"
    CACHE_DIR = DATA_DIR / "cache"
else:
    CONFIG_DIR = _xdg("XDG_CONFIG_HOME", ".config") / APP_ID
    DATA_DIR = _xdg("XDG_DATA_HOME", ".local/share") / APP_ID
    CACHE_DIR = _xdg("XDG_CACHE_HOME", ".cache") / APP_ID

CONFIG_FILE = CONFIG_DIR / "config.toml"
STATE_FILE = DATA_DIR / "state.json"
USER_EMOJI_FILE = DATA_DIR / "emojis.json.gz"
BUNDLED_EMOJI_FILE = Path(__file__).parent / "resources" / "emojis.json.gz"
KWIN_SCRIPT_SRC = Path(__file__).parent / "kwin"


on_write_error = None  # the daemon sets it: called with the OSError when a file can't be saved


def write_atomic(path: Path, text: str) -> bool:
    """Replaces `path` in one step (a symlink keeps pointing to its file). False, never an exception, when
    it can't (disk full, read-only folder): the file on disk stays as it was and the app keeps working."""
    path = Path(os.path.realpath(path))
    tmp = path.with_suffix(".tmp")
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp.write_text(text, encoding="utf-8")
        os.replace(tmp, path)
        return True
    except OSError as exc:
        try:
            tmp.unlink(missing_ok=True)
        except OSError:
            pass
        print(f"emojify: cannot save {path}: {exc}", file=sys.stderr)
        if on_write_error is not None:
            on_write_error(exc)
        return False


def set_aside(path: Path) -> None:
    """Keeps a file that can't be read as <name>.damaged, so the next save doesn't destroy it."""
    try:
        os.replace(path, path.with_name(path.name + ".damaged"))
        print(f"emojify: {path} is damaged; kept as {path.name}.damaged", file=sys.stderr)
    except OSError:
        pass


def runtime_dir() -> Path:
    return Path(os.environ.get("XDG_RUNTIME_DIR", f"/run/user/{os.getuid()}"))
