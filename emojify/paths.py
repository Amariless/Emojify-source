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


def runtime_dir() -> Path:
    return Path(os.environ.get("XDG_RUNTIME_DIR", f"/run/user/{os.getuid()}"))
