"""Timing log enabled with EMOJIFY_DEBUG=1 (stderr, i.e. the systemd journal), and the error log.

The Windows build has no console: there the debug log goes to debug.log in the data folder.
Uncaught exceptions always go to emojify.log in the data folder (and to stderr).
"""

from __future__ import annotations

import os
import sys
import time
import traceback

ENABLED = os.environ.get("EMOJIFY_DEBUG") == "1"
_T0 = time.monotonic()
_out = None
MAX_ERROR_LOG = 256 * 1024


def _stream():
    global _out
    if _out is None:
        _out = sys.stderr
        if _out is None:
            from .paths import DATA_DIR

            DATA_DIR.mkdir(parents=True, exist_ok=True)
            _out = open(DATA_DIR / "debug.log", "a", encoding="utf-8", buffering=1)
    return _out


def log(*parts: object) -> None:
    if ENABLED:
        print(f"[{(time.monotonic() - _T0) * 1000:9.1f} ms]", *parts, file=_stream(), flush=True)


def install_error_log() -> None:
    """Keep uncaught exceptions (also those raised in Qt slots) in emojify.log."""
    from .paths import DATA_DIR

    path = DATA_DIR / "emojify.log"

    def hook(exc_type, exc, tb) -> None:
        text = "".join(traceback.format_exception(exc_type, exc, tb))
        if sys.stderr is not None:
            sys.stderr.write(text)
        try:
            DATA_DIR.mkdir(parents=True, exist_ok=True)
            if path.exists() and path.stat().st_size > MAX_ERROR_LOG:
                path.replace(path.with_suffix(".log.old"))
            with open(path, "a", encoding="utf-8") as fh:
                fh.write(time.strftime("%Y-%m-%d %H:%M:%S ") + text + "\n")
        except OSError:
            pass

    sys.excepthook = hook
