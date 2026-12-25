"""Usage history and favorites stored in ~/.local/share/emojify/state.json."""

from __future__ import annotations

import json
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path

from . import paths

HALF_LIFE_DAYS = 30  # an emoji not used for a month counts half as much: this month's habits win


@dataclass
class State:
    recents: list[str] = field(default_factory=list)  # most recent first (emoji as inserted, with tone)
    usage: dict[str, list[float]] = field(default_factory=dict)  # emoji -> [score, last use (epoch)]
    recents_extra: list[str] = field(default_factory=list)  # kaomoji and symbols, most recent first
    custom_words: dict[str, list[str]] = field(default_factory=dict)  # base emoji / kaomoji -> words of the user
    texts: list[str] = field(default_factory=list)  # the user's saved texts (Textos tab), in their order
    favorites: list[str] = field(default_factory=list)
    last_category: int = 0
    last_update_check: float = 0.0
    shortcut_conflict_resolved: bool = False
    tone_pref: dict[str, str] = field(default_factory=dict)  # base emoji -> variant chosen with Space
    pinned_pos: dict[str, list[int]] = field(default_factory=dict)  # screen name -> [x, y] on that screen
    notified_version: str = ""  # newest Emojify release the user was already told about

    def record(self, emoji: str, recents_max: int, extra: bool = False, now: float | None = None) -> None:
        recents = self.recents_extra if extra else self.recents
        if emoji in recents:
            recents.remove(emoji)
        recents.insert(0, emoji)
        del recents[recents_max:]
        now = time.time() if now is None else now
        self.usage[emoji] = [self.score(emoji, now) + 1.0, now]

    def score(self, emoji: str, now: float | None = None) -> float:
        """Uses of `emoji`, each one worth half as much every HALF_LIFE_DAYS (frecency)."""
        entry = self.usage.get(emoji)
        if not entry:
            return 0.0
        age_days = max(0.0, ((time.time() if now is None else now) - entry[1]) / 86400)
        return entry[0] * 0.5 ** (age_days / HALF_LIFE_DAYS)

    def scores(self) -> dict[str, float]:
        now = time.time()
        return {e: self.score(e, now) for e in self.usage}

    def frequent(self, limit: int = 100) -> list[str]:
        scores = self.scores()
        return sorted(scores, key=lambda e: -scores[e])[:limit]

    def toggle_favorite(self, emoji: str) -> bool:
        if emoji in self.favorites:
            self.favorites.remove(emoji)
            return False
        self.favorites.append(emoji)
        return True

    def clear_history(self) -> None:
        self.recents.clear()
        self.recents_extra.clear()
        self.usage.clear()

    def update_check_due(self, days: float = 7) -> bool:
        return time.time() - self.last_update_check > days * 86400


def load(path: Path = paths.STATE_FILE) -> State:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            raise ValueError("not an object")
    except FileNotFoundError:
        return State()
    except (OSError, ValueError):
        paths.set_aside(path)  # favorites and saved texts live here: the next save must not wipe them
        return State()
    st = State()
    if isinstance(data.get("recents"), list):
        st.recents = [e for e in data["recents"] if isinstance(e, str)]
    if isinstance(data.get("recents_extra"), list):
        st.recents_extra = [e for e in data["recents_extra"] if isinstance(e, str)]
    if isinstance(data.get("usage"), dict):
        st.usage = {str(k): [float(v[0]), float(v[1])] for k, v in data["usage"].items()
                    if isinstance(v, list) and len(v) == 2 and all(isinstance(n, (int, float)) for n in v)}
    elif isinstance(data.get("counts"), dict):  # Emojify 1.1 and older: plain counts, as if used today
        now = time.time()
        st.usage = {str(k): [float(v), now] for k, v in data["counts"].items() if isinstance(v, int) and v > 0}
    words = data.get("custom_words")
    if isinstance(words, dict):
        st.custom_words = {str(k): [str(w) for w in v if isinstance(w, str) and w.strip()]
                           for k, v in words.items() if isinstance(v, list)}
        st.custom_words = {k: v for k, v in st.custom_words.items() if v}
    if isinstance(data.get("texts"), list):
        st.texts = list(dict.fromkeys(t for t in data["texts"] if isinstance(t, str) and t.strip()))
    if isinstance(data.get("favorites"), list):
        st.favorites = [e for e in data["favorites"] if isinstance(e, str)]
    if isinstance(data.get("last_category"), int):
        st.last_category = data["last_category"]
    if isinstance(data.get("last_update_check"), (int, float)):
        st.last_update_check = float(data["last_update_check"])
    if isinstance(data.get("tone_pref"), dict):
        st.tone_pref = {str(k): str(v) for k, v in data["tone_pref"].items()}
    pins = data.get("pinned_pos")
    if isinstance(pins, dict):
        st.pinned_pos = {str(k): [int(v[0]), int(v[1])] for k, v in pins.items()
                         if isinstance(v, list) and len(v) == 2 and all(isinstance(n, int) for n in v)}
    if isinstance(data.get("notified_version"), str):
        st.notified_version = data["notified_version"]
    if isinstance(data.get("shortcut_conflict_resolved"), bool):
        st.shortcut_conflict_resolved = data["shortcut_conflict_resolved"]
    return st


def save(st: State, path: Path = paths.STATE_FILE) -> bool:
    return paths.write_atomic(path, json.dumps(asdict(st), ensure_ascii=False, indent=1))
