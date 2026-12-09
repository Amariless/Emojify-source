"""User interface translations. Source strings are Spanish; catalogs live in emojify/locales/<code>.json."""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

LOCALES_DIR = Path(__file__).parent / "locales"
UI_LANGUAGES = {
    "es": "Español", "en": "English", "pt": "Português", "fr": "Français", "de": "Deutsch", "it": "Italiano",
}
SOURCE = "es"

_current = SOURCE


@lru_cache(maxsize=None)
def _catalog(code: str) -> dict[str, str]:
    try:
        return json.loads((LOCALES_DIR / f"{code}.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def set_language(code: str) -> None:
    global _current
    _current = code if code in UI_LANGUAGES else system_language()


def current() -> str:
    return _current


def N_(text: str) -> str:
    """Marks a string for translation where it is defined; `_()` translates it where it is shown."""
    return text


def _(text: str) -> str:
    if _current == SOURCE:
        return text
    return _catalog(_current).get(text) or text


def system_locale() -> str:
    """e.g. "es_CO"."""
    from PySide6.QtCore import QLocale

    return QLocale.system().name()


def system_language() -> str:
    base = system_locale().split("_")[0].lower()
    return base if base in UI_LANGUAGES else "en"


def default_search_languages(locale_name: str | None = None) -> list[str]:
    """Search locales for a first run: the system language (+ Latin American Spanish when it
    applies) plus English."""
    from .builder import EMOJIBASE_LOCALES

    name = (locale_name or system_locale()).replace("_", "-")
    base, _sep, region = name.partition("-")
    base = base.lower()
    langs: list[str] = []
    if base == "es":
        langs = ["es"] if region.upper() in ("ES", "") else ["es", "es-419"]
    elif base == "pt":
        langs = ["pt"] if region.upper() != "PT" else ["pt-pt", "pt"]
    elif base == "zh":
        langs = ["zh-hant"] if region.upper() in ("TW", "HK", "MO") else ["zh"]
    elif base in EMOJIBASE_LOCALES or base:
        langs = [base]
    if "en" not in langs:
        langs.append("en")
    return langs
