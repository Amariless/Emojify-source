"""Timing log enabled with EMOJIFY_DEBUG=1 (goes to stderr, i.e. the systemd journal)."""

from __future__ import annotations

import os
import sys
import time

ENABLED = os.environ.get("EMOJIFY_DEBUG") == "1"
_T0 = time.monotonic()


def log(*parts: object) -> None:
    if ENABLED:
        print(f"[{(time.monotonic() - _T0) * 1000:9.1f} ms]", *parts, file=sys.stderr, flush=True)
