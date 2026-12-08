"""New Emojify versions, published on the public releases repository."""

from __future__ import annotations

import json
import re

from . import __version__

LATEST_API = "https://api.github.com/repos/Amariless/Emojify-releases/releases/latest"
RELEASES_PAGE = "https://github.com/Amariless/Emojify-releases/releases/latest"


def _parse(version: str) -> tuple[int, ...]:
    return tuple(int(n) for n in re.findall(r"\d+", version)[:3])


def is_newer(candidate: str, current: str = __version__) -> bool:
    return _parse(candidate) > _parse(current)


def latest_version(timeout: float = 15) -> str:
    """Version of the latest release, e.g. "1.0.1". Raises on network errors."""
    import urllib.request

    req = urllib.request.Request(LATEST_API, headers={"User-Agent": "emojify", "Accept": "application/vnd.github+json"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return str(json.load(resp)["tag_name"]).lstrip("v")
