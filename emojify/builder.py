"""Builds the local emoji database from Emojibase and Unicode CLDR.

The output is a gzip JSON file with one entry per base emoji (skin tone variants
are attached to their base). Parsing is kept free of network access so it can be
tested with fixtures; `update()` adds downloading, validation and atomic replace.
"""

from __future__ import annotations

import gzip
import json
import os
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from .i18n import _

SCHEMA = 2  # 2: shortcodes ("s")
READABLE_SCHEMAS = (1, 2)
COMPONENT_GROUP = 2  # skin tone / hair modifiers, not pickable on their own
MIN_EMOJIS = 1000

# Locales published by emojibase-data; anything else is taken from CLDR.
EMOJIBASE_LOCALES = {
    "bn", "da", "de", "en", "en-gb", "es", "es-mx", "et", "fi", "fr", "hi", "hu", "it",
    "ja", "ko", "lt", "ms", "nb", "nl", "pl", "pt", "ru", "sv", "th", "uk", "zh", "zh-hant",
}
DEFAULT_LOCALES = ["en", "es", "es-419"]
# Shortcodes people know from GitHub and Slack/Discord (:sob:, :+1:), merged in this order.
SHORTCODE_SETS = ["github", "iamcal"]

JSDELIVR_API = "https://data.jsdelivr.com/v1/package/npm/{pkg}"
EMOJIBASE_URL = "https://cdn.jsdelivr.net/npm/emojibase-data@{ver}/{loc}/{file}"
CLDR_URL = "https://cdn.jsdelivr.net/npm/cldr-annotations-full@{ver}/annotations/{loc}/annotations.json"
CLDR_DERIVED_URL = (
    "https://cdn.jsdelivr.net/npm/cldr-annotations-derived-full@{ver}/annotationsDerived/{loc}/annotations.json"
)

Fetch = Callable[[str], Any]
LocaleMaps = tuple[dict[str, str], dict[str, list[str]]]


class DataError(Exception):
    pass


def key(emoji: str) -> str:
    """Lookup key: emoji without variation selectors (CLDR omits them)."""
    return emoji.replace("️", "").replace("︎", "")


def cldr_code(locale: str) -> str:
    """CLDR folder name: es-419, pt-PT, zh-Hant."""
    parts = locale.split("-")
    out = [parts[0].lower()]
    for p in parts[1:]:
        out.append(p.title() if len(p) == 4 else p.upper())
    return "-".join(out)


def parent_locales(locale: str) -> list[str]:
    """es-419 -> [es-419, es]."""
    parts = locale.split("-")
    return ["-".join(parts[:i]) for i in range(len(parts), 0, -1)]


def emojibase_maps(data: list[dict[str, Any]]) -> LocaleMaps:
    names: dict[str, str] = {}
    keywords: dict[str, list[str]] = {}
    for item in data:
        k = key(item["emoji"])
        if item.get("label"):
            names[k] = item["label"]
        if item.get("tags"):
            keywords[k] = list(item["tags"])
    return names, keywords


def cldr_maps(annotations: dict[str, Any], derived: dict[str, Any] | None = None) -> LocaleMaps:
    names: dict[str, str] = {}
    keywords: dict[str, list[str]] = {}
    for source in (derived or {}, annotations):  # base annotations win over derived
        for emoji, entry in source.items():
            k = key(emoji)
            if entry.get("tts"):
                names[k] = entry["tts"][0]
            if entry.get("default"):
                keywords[k] = list(entry["default"])
    return names, keywords


def build(
    base: list[dict[str, Any]],
    locales: list[str],
    locale_maps: dict[str, LocaleMaps],
    group_messages: dict[str, dict[str, str]],
    sources: dict[str, str] | None = None,
    shortcodes: dict[str, list[str]] | None = None,
) -> dict[str, Any]:
    """Merge the English Emojibase structure with per-locale names and keywords.

    `locale_maps` may also contain parent locales (e.g. "es" for "es-419") that are
    only used as fallback for names and keywords missing in the child locale.
    """
    group_keys = sorted(
        {item["group"] for item in base if item.get("group") is not None and item["group"] != COMPONENT_GROUP}
    )
    group_index = {g: i for i, g in enumerate(group_keys)}

    def lookup(table: int, loc: str, k: str) -> Any:
        for candidate in parent_locales(loc):
            maps = locale_maps.get(candidate)
            if maps and k in maps[table]:
                return maps[table][k]
        return None

    groups = []
    for g in group_keys:
        names = {}
        for loc in locales:
            for candidate in parent_locales(loc) + ["en"]:
                msg = group_messages.get(candidate, {}).get(str(g))
                if msg:
                    names[loc] = msg
                    break
        groups.append({"id": g, "names": names})

    emojis = []
    for item in sorted(base, key=lambda i: i.get("order", 1 << 30)):
        g = item.get("group")
        if g is None or g == COMPONENT_GROUP:
            continue
        k = key(item["emoji"])
        entry: dict[str, Any] = {"e": item["emoji"], "g": group_index[g], "v": item.get("version", 0)}
        entry["n"] = {loc: n for loc in locales if (n := lookup(0, loc, k) or (item["label"] if loc == "en" else None))}
        entry["k"] = {loc: kw for loc in locales if (kw := lookup(1, loc, k))}
        if item.get("skins"):
            entry["t"] = [[s["tone"], s["emoji"], s.get("version", entry["v"])] for s in item["skins"]]
        codes = (shortcodes or {}).get(item.get("hexcode", ""))
        if codes:
            entry["s"] = codes
        emoticon = item.get("emoticon")
        if emoticon:
            entry["x"] = emoticon if isinstance(emoticon, list) else [emoticon]
        emojis.append(entry)

    return {
        "schema": SCHEMA,
        "built": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "sources": sources or {},
        "locales": locales,
        "groups": groups,
        "emojis": emojis,
    }


def validate(data: Any) -> None:
    if not isinstance(data, dict) or data.get("schema") not in READABLE_SCHEMAS:
        raise DataError("formato desconocido")
    emojis, groups = data.get("emojis"), data.get("groups")
    if not isinstance(emojis, list) or len(emojis) < MIN_EMOJIS:
        raise DataError(f"muy pocos emojis ({len(emojis) if isinstance(emojis, list) else 0})")
    if not isinstance(groups, list) or not groups:
        raise DataError("sin categorías")
    if "en" not in data.get("locales", []):
        raise DataError("falta el idioma en")
    for entry in emojis:
        if not isinstance(entry.get("e"), str) or not entry["e"]:
            raise DataError("emoji vacío")
        if not isinstance(entry.get("n", {}).get("en"), str):
            raise DataError(f"emoji sin nombre: {entry.get('e')!r}")
        if not 0 <= entry.get("g", -1) < len(groups):
            raise DataError(f"categoría inválida: {entry.get('e')!r}")


def load(path: Path) -> dict[str, Any]:
    with gzip.open(path, "rt", encoding="utf-8") as fh:
        data = json.load(fh)
    validate(data)
    return data


def save_atomic(data: dict[str, Any], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".emojis-", suffix=".tmp")
    try:
        with os.fdopen(fd, "wb") as raw, gzip.GzipFile(fileobj=raw, mode="wb", mtime=0) as fh:
            fh.write(json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode())
        load(Path(tmp))  # re-read what we wrote before replacing anything
        os.chmod(tmp, 0o644)
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


# --- network -----------------------------------------------------------------

def http_json(url: str, timeout: float = 20) -> Any:
    import urllib.request  # ~5 MB with TLS: only when downloading

    req = urllib.request.Request(url, headers={"User-Agent": "emojify"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.load(resp)


def latest_version(pkg: str, fetch: Fetch = http_json) -> str:
    return fetch(JSDELIVR_API.format(pkg=pkg))["tags"]["latest"]


def download(locales: list[str], fetch: Fetch = http_json) -> dict[str, Any]:
    eb_ver = latest_version("emojibase-data", fetch)
    cldr_ver = latest_version("cldr-annotations-full", fetch)
    base = fetch(EMOJIBASE_URL.format(ver=eb_ver, loc="en", file="data.json"))

    needed: list[str] = []
    for loc in locales:
        for candidate in parent_locales(loc):
            if candidate not in needed:
                needed.append(candidate)

    maps: dict[str, LocaleMaps] = {}
    messages: dict[str, dict[str, str]] = {}
    for loc in needed:
        if loc in EMOJIBASE_LOCALES:
            maps[loc] = emojibase_maps(base if loc == "en" else fetch(EMOJIBASE_URL.format(ver=eb_ver, loc=loc, file="data.json")))
            msgs = fetch(EMOJIBASE_URL.format(ver=eb_ver, loc=loc, file="messages.json"))
            messages[loc] = {str(g["order"]): g["message"] for g in msgs.get("groups", [])}
        else:
            ann = fetch(CLDR_URL.format(ver=cldr_ver, loc=cldr_code(loc)))["annotations"]["annotations"]
            try:
                der = fetch(CLDR_DERIVED_URL.format(ver=cldr_ver, loc=cldr_code(loc)))["annotationsDerived"]["annotations"]
            except Exception:
                der = {}
            maps[loc] = cldr_maps(ann, der)

    return build(base, locales, maps, messages, {"emojibase": eb_ver, "cldr": cldr_ver},
                 merge_shortcodes(fetch(EMOJIBASE_URL.format(ver=eb_ver, loc="en", file=f"shortcodes/{name}.json"))
                                  for name in SHORTCODE_SETS))


def merge_shortcodes(sets) -> dict[str, list[str]]:
    """Emojibase shortcode files (hexcode -> code or [codes]) merged into hexcode -> [codes]."""
    merged: dict[str, list[str]] = {}
    for data in sets:
        for hexcode, codes in data.items():
            out = merged.setdefault(hexcode, [])
            for code in [codes] if isinstance(codes, str) else codes:
                if code not in out:
                    out.append(code)
    return merged


def update(path: Path, locales: list[str], current: dict[str, Any] | None = None, force: bool = False,
           fetch: Fetch = http_json) -> tuple[bool, str]:
    """Download, validate and replace `path`. Returns (changed, human readable status line)."""
    locales = list(dict.fromkeys(["en", *locales]))
    if current and not force:
        same_sources = current.get("sources", {}) == {
            "emojibase": latest_version("emojibase-data", fetch),
            "cldr": latest_version("cldr-annotations-full", fetch),
        }
        if same_sources and set(locales) <= set(current.get("locales", [])) and current.get("schema") == SCHEMA:
            return False, _("Los datos ya están al día.")
    data = download(locales, fetch)
    validate(data)
    save_atomic(data, path)
    src = data["sources"]
    return True, _("Datos actualizados: {n} emojis (Emojibase {eb}, CLDR {cldr}).").format(
        n=len(data["emojis"]), eb=src["emojibase"], cldr=src["cldr"])
