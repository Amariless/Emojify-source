"""Usage history and favorites stored in ~/.local/share/emojify/state.json."""

from __future__ import annotations

import json
import os
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path

from . import paths


@dataclass
class State:
    recents: list[str] = field(default_factory=list)  # most recent first (emoji as inserted, with tone)
    counts: dict[str, int] = field(default_factory=dict)
    favorites: list[str] = field(default_factory=list)
    last_category: int = 0
    last_update_check: float = 0.0
    shortcut_conflict_resolved: bool = False
    tone_pref: dict[str, str] = field(default_factory=dict)  # base emoji -> variant chosen with Space
    pinned_pos: dict[str, list[int]] = field(default_factory=dict)  # screen name -> [x, y] on that screen
    notified_version: str = ""  # newest Emojify release the user was already told about

    def record(self, emoji: str, recents_max: int) -> None:
        if emoji in self.recents:
            self.recents.remove(emoji)
        self.recents.insert(0, emoji)
        del self.recents[recents_max:]
        self.counts[emoji] = self.counts.get(emoji, 0) + 1

    def frequent(self, limit: int = 100) -> list[str]:
        return sorted(self.counts, key=lambda e: -self.counts[e])[:limit]

    def toggle_favorite(self, emoji: str) -> bool:
        if emoji in self.favorites:
            self.favorites.remove(emoji)
            return False
        self.favorites.append(emoji)
        return True

    def clear_history(self) -> None:
        self.recents.clear()
        self.counts.clear()

    def update_check_due(self, days: float = 7) -> bool:
        return time.time() - self.last_update_check > days * 86400


def load(path: Path = paths.STATE_FILE) -> State:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return State()
    st = State()
    if isinstance(data.get("recents"), list):
        st.recents = [e for e in data["recents"] if isinstance(e, str)]
    if isinstance(data.get("counts"), dict):
        st.counts = {k: int(v) for k, v in data["counts"].items() if isinstance(v, int)}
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


def save(st: State, path: Path = paths.STATE_FILE) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(asdict(st), ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, path)
