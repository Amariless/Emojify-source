"""In-memory emoji model loaded from the database built by `builder`."""

from __future__ import annotations

import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from . import builder, paths

# Most used emojis worldwide (Unicode emoji frequency data), most popular first.
# Shown when there is no history yet and used as a small ranking prior.
POPULAR = (
    "😂❤️🤣👍😭🙏😘🥰😍😊🎉😁💕🥺😅🔥☺️🤦♥️🤷🙄😆🤗😉🎂🤔👏🙂😳🥳😎👌💜😔💪✨💖👀😋😏😢👉"
    "💗😩💯🌹💞🎈💙😃😡💐😜🙈🤞😄🤤🙌🤪❣️😀💋💀👇💔😌💓🤩🙃😬😱😴🤭😐🌞😒😇🌸😈🎶✌️🎊🥵😞"
    "💚☀️🖤💰😚👑🎁💥🙋☹️😑🥴👈💩✅👋🤝😷🙁😤🤬😓🫶🤡👻🎵⭐🌈🍀🥂🍻☕🎄🐶🐱"
)

# Skin tones as in Emojibase: 0 = none/yellow, 1 = light ... 5 = dark.
TONE_SWATCHES = ["✋", "✋🏻", "✋🏼", "✋🏽", "✋🏾", "✋🏿"]


@dataclass(slots=True, eq=False)
class Emoji:
    char: str
    group: int
    version: float
    order: int
    names: dict[str, str]
    keywords: dict[str, tuple[str, ...]]
    tones: dict[Any, str] = field(default_factory=dict)  # tone (int or tuple) -> emoji
    emoticons: list[str] = field(default_factory=list)
    popularity: float = 0.0  # 0..1, from POPULAR
    shortcodes: tuple[str, ...] = ()  # GitHub / Slack style, without colons: "sob", "+1"

    def with_tone(self, tone: int) -> str:
        if not tone or not self.tones:
            return self.char
        return self.tones.get(tone) or self.tones.get((tone, tone)) or self.char

    def name(self, locales: list[str]) -> str:
        for loc in locales:
            if loc in self.names:
                return self.names[loc]
        return self.names.get("en", "")


@dataclass(slots=True)
class Group:
    id: int
    names: dict[str, str]

    def name(self, locales: list[str]) -> str:
        for loc in locales:
            if loc in self.names:
                return self.names[loc]
        return self.names.get("en", "")


@dataclass(slots=True)
class EmojiDB:
    emojis: list[Emoji]
    groups: list[Group]
    locales: list[str]
    sources: dict[str, str]
    path: Path
    schema: int = builder.SCHEMA  # older data lacks shortcodes until the next download
    by_char: dict[str, Emoji] = field(default_factory=dict)

    def __post_init__(self) -> None:
        for e in self.emojis:
            self.by_char[builder.key(e.char)] = e
            for variant in e.tones.values():
                self.by_char[builder.key(variant)] = e
        popular = self.popular()
        for rank, e in enumerate(popular):
            e.popularity = 1 - rank / len(popular)

    def popular(self) -> list[Emoji]:
        """POPULAR resolved against the data, in order."""
        found: list[Emoji] = []
        for ch in split_emojis(POPULAR):
            e = self.find(ch)
            if e and e not in found:
                found.append(e)
        return found

    def find(self, char: str) -> Emoji | None:
        return self.by_char.get(builder.key(char))


def split_emojis(text: str) -> list[str]:
    """Split a string of concatenated emojis (handles VS16 and ZWJ sequences)."""
    out: list[str] = []
    for ch in text:
        if out and (ch in "\ufe0f\u200d" or out[-1].endswith("\u200d") or 0x1F3FB <= ord(ch) <= 0x1F3FF):
            out[-1] += ch
        else:
            out.append(ch)
    return out


def from_dict(data: dict[str, Any], path: Path) -> EmojiDB:
    emojis = []
    for order, d in enumerate(data["emojis"]):
        tones = {(tuple(t) if isinstance(t, list) else t): ch for t, ch, *_ in d.get("t", [])}
        # Interned: the same keywords repeat across hundreds of emojis, and the search index shares them.
        names = {loc: sys.intern(n) for loc, n in d["n"].items()}
        keywords = {loc: tuple(sys.intern(k) for k in ks) for loc, ks in d.get("k", {}).items()}
        shortcodes = tuple(sys.intern(s) for s in d.get("s", []))
        emojis.append(Emoji(d["e"], d["g"], float(d.get("v", 0)), order, names, keywords, tones, d.get("x", []),
                            shortcodes=shortcodes))
    groups = [Group(g["id"], g["names"]) for g in data["groups"]]
    return EmojiDB(emojis, groups, data["locales"], data.get("sources", {}), path, int(data.get("schema", 1)))


def load() -> EmojiDB:
    """User-updated data if valid, otherwise the copy shipped with the app."""
    for path in (paths.USER_EMOJI_FILE, paths.BUNDLED_EMOJI_FILE):
        if path.exists():
            try:
                return from_dict(builder.load(path), path)
            except Exception:
                continue
    raise builder.DataError("No hay datos de emojis válidos")
