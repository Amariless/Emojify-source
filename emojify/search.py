"""Multilingual emoji search: accent/case insensitive, typo tolerant, ranked.

Ranking tiers (higher wins): emoticon > exact name > name prefix > name word
prefix > exact keyword > keyword prefix > substring > fuzzy. Ties are broken by
the caller supplied boost (usage) and then by Unicode order.
"""

from __future__ import annotations

import bisect
import sys
import unicodedata
from collections import defaultdict
from typing import Iterable

from .emojidata import Emoji

EMOTICON, EXACT, NAME_PREFIX, WORD_PREFIX, KEYWORD, KEYWORD_PREFIX, FUZZY, SUBSTRING = (
    1100, 1000, 900, 800, 700, 600, 300, 150,
)
SHORTCODE = 950  # ":sob:" typed exactly: above a name that merely starts with it
CUSTOM, CUSTOM_PREFIX = 1050, 960  # the user's own words for an emoji win over everything but emoticons


_ASCII = {c: chr(c).lower() if chr(c).isalnum() else " " for c in range(128)}


def normalize(text: str) -> str:
    if text.isascii():  # most keywords: the same result, much faster
        return " ".join(text.translate(_ASCII).split())
    decomposed = unicodedata.normalize("NFKD", text.casefold())
    out = []
    for ch in decomposed:
        if unicodedata.combining(ch):
            continue
        out.append(ch if ch.isalnum() else " ")
    return " ".join("".join(out).split())


def max_distance(token: str) -> int:
    n = len(token)
    return 0 if n < 3 else 1 if n < 6 else 2


def distance(a: str, b: str, limit: int) -> int:
    """Optimal string alignment distance, returns limit + 1 as soon as it is exceeded."""
    lb = len(b)
    if abs(len(a) - lb) > limit:
        return limit + 1
    prev2: list[int] = []
    prev = list(range(lb + 1))
    a_prev = ""
    for i, ai in enumerate(a, 1):
        cur = [i] * (lb + 1)
        best = i
        left = i  # cur[j - 1]
        diag = prev[0]  # prev[j - 1]
        b_prev = ""
        for j, bj in enumerate(b, 1):
            up = prev[j]
            v = diag if ai == bj else diag + 1
            if up + 1 < v:
                v = up + 1
            if left + 1 < v:
                v = left + 1
            if ai == b_prev and a_prev == bj and i > 1 and prev2[j - 2] + 1 < v:
                v = prev2[j - 2] + 1
            cur[j] = left = v
            if v < best:
                best = v
            diag = up
            b_prev = bj
        if best > limit:
            return limit + 1
        prev2, prev = prev, cur
        a_prev = ai
    return prev[-1]


class _Normalized(dict):
    """text -> normalize(text), interned. The same words repeat across emojis and languages."""

    def __missing__(self, text: str) -> str:
        out = self[text] = sys.intern(normalize(text))
        return out


class _Entry:
    # Tuples of interned strings: the index lives as long as the daemon, and sets/lists of
    # duplicated words were most of its memory.
    __slots__ = ("emoji", "names", "name_words", "keywords", "custom")

    def __init__(self, emoji: Emoji, locales: list[str], custom: Iterable[str], norm: _Normalized) -> None:
        self.emoji = emoji
        self.custom = tuple(dict.fromkeys(w for c in custom if (w := norm[c])))
        self.names = tuple(dict.fromkeys(norm[emoji.names[l]] for l in locales if l in emoji.names))
        self.keywords = tuple(dict.fromkeys(w for k in (
            *(k for l in locales for k in emoji.keywords.get(l, ())), *emoji.shortcodes) if (w := norm[k])))
        self.name_words = tuple(dict.fromkeys(sys.intern(w) for n in self.names for w in n.split()))

    def tokens(self) -> set[str]:
        return {*self.name_words, *(sys.intern(w) for k in (*self.keywords, *self.custom) for w in k.split())}


class SearchIndex:
    def __init__(self, emojis: Iterable[Emoji], locales: list[str], custom: dict[str, list[str]] | None = None) -> None:
        self._emojis = list(emojis)
        self.custom = custom if custom is not None else {}  # emoji (base) -> the user's own words
        self.set_locales(locales)

    def set_custom(self, custom: dict[str, list[str]]) -> None:
        self.custom = custom
        self.set_locales(self.locales)

    def set_locales(self, locales: list[str]) -> None:
        self.locales = list(locales) or ["en"]
        norm = _Normalized()
        self._entries = [_Entry(e, self.locales, self.custom.get(e.char, ()), norm) for e in self._emojis]
        postings: dict[str, list[int]] = defaultdict(list)
        for i, entry in enumerate(self._entries):
            for tok in entry.tokens():
                postings[tok].append(i)
        self._postings = {tok: tuple(ids) for tok, ids in postings.items()}
        self._vocab = sorted(postings)
        # Fuzzy matching only looks at tokens that share the first or second letter (or the swapped pair).
        self._by_first: dict[str, list[str]] = defaultdict(list)
        self._by_second: dict[str, list[str]] = defaultdict(list)
        for tok in self._vocab:
            self._by_first[tok[0]].append(tok)
            if len(tok) > 1:
                self._by_second[tok[1]].append(tok)
        self._fuzzy_cache: dict[str, dict[str, int]] = {}
        self._emoticons: dict[str, list[int]] = defaultdict(list)
        self._shortcodes: dict[str, list[int]] = defaultdict(list)
        for i, entry in enumerate(self._entries):
            for emo in entry.emoji.emoticons:
                self._emoticons[emo.casefold()].append(i)
            for code in entry.emoji.shortcodes:
                self._shortcodes[code.casefold()].append(i)

    # -- token level helpers --------------------------------------------------

    def _prefix_tokens(self, qt: str) -> list[str]:
        i = bisect.bisect_left(self._vocab, qt)
        out = []
        while i < len(self._vocab) and self._vocab[i].startswith(qt):
            out.append(self._vocab[i])
            i += 1
        return out

    def _fuzzy_tokens(self, qt: str) -> dict[str, int]:
        """Vocabulary tokens within the typo budget of `qt` (also as a prefix)."""
        cached = self._fuzzy_cache.get(qt)
        if cached is not None:
            return cached
        limit = max_distance(qt)
        found: dict[str, int] = {}
        if limit:
            n = len(qt)
            near = dict.fromkeys(self._by_first.get(qt[0], ()))
            near.update(dict.fromkeys(self._by_second.get(qt[1], ())))
            near.update(dict.fromkeys(t for t in self._by_first.get(qt[1], ()) if t[1:2] == qt[0]))
            for tok in near:
                if len(tok) < n - limit:
                    continue
                # Compare with the whole token and with a same-length prefix so a
                # typo while still typing ("corazn" -> "corazon") is tolerated.
                d = distance(qt, tok, limit)
                if len(tok) > n:
                    d = min(d, distance(qt, tok[:n], limit))
                if d <= limit:
                    found[tok] = d
        if len(self._fuzzy_cache) > 512:
            self._fuzzy_cache.clear()
        self._fuzzy_cache[qt] = found
        return found

    # -- query ----------------------------------------------------------------

    def search(self, query: str, boost: dict[Emoji, float] | None = None, limit: int | None = None) -> list[Emoji]:
        raw = query.strip().casefold()
        q = normalize(query)
        scores: dict[int, float] = {}

        for i in self._emoticons.get(raw, []):
            scores[i] = EMOTICON
        code = raw.strip(":")
        for i in self._shortcodes.get(code, []) if code else []:
            scores[i] = max(scores.get(i, 0), SHORTCODE + 30 * self._entries[i].emoji.popularity)

        q_tokens = q.split()
        if q_tokens:
            # Candidate emojis: every query token must match some token (prefix or fuzzy).
            per_token: list[dict[int, int]] = []  # emoji index -> best typo distance for that token
            for qt in q_tokens:
                hits: dict[int, int] = {}
                for tok in self._prefix_tokens(qt):
                    for i in self._postings[tok]:
                        hits[i] = 0
                for tok, d in self._fuzzy_tokens(qt).items():
                    for i in self._postings[tok]:
                        if hits.get(i, 99) > d:
                            hits[i] = d
                per_token.append(hits)
            candidates = set(per_token[0])
            for hits in per_token[1:]:
                candidates &= hits.keys()

            # Substring matches in names catch queries that span word boundaries.
            if len(q) >= 3:
                for i, entry in enumerate(self._entries):
                    if any(q in n for n in entry.names):
                        candidates.add(i)

            memo: dict[tuple[str, str], int] = {}  # name words repeat across emojis
            for i in candidates:
                entry = self._entries[i]
                matched = all(i in hits for hits in per_token)
                typos = sum(hits[i] for hits in per_token) if matched else None
                # Popularity only reorders inside a tier (tiers are >= 50 apart).
                score = self._score(entry, q, q_tokens, typos, memo) + 30 * entry.emoji.popularity
                scores[i] = max(scores.get(i, 0), score)

        ranked = sorted(
            scores,
            key=lambda i: (
                -scores[i],
                -(boost.get(self._entries[i].emoji, 0) if boost else 0),
                self._entries[i].emoji.order,
            ),
        )
        result = [self._entries[i].emoji for i in ranked]
        return result[:limit] if limit else result

    @staticmethod
    def _score(entry: _Entry, q: str, q_tokens: list[str], typos: int | None,
               memo: dict[tuple[str, str], int] | None = None) -> float:
        """`typos` is None when the emoji only matched as a name substring."""
        if q in entry.custom:
            return CUSTOM
        if typos == 0 and any(c.startswith(q) for c in entry.custom):
            return CUSTOM_PREFIX
        if q in entry.names:
            return EXACT
        # The query as whole word(s) of a name ("heart" in "red heart") beats a
        # name that merely starts with it ("corazon" vs "corazones").
        if any(f" {q} " in f" {n} " for n in entry.names):
            return NAME_PREFIX + 50
        if any(n.startswith(q) for n in entry.names):
            return NAME_PREFIX
        if typos is None:
            return SUBSTRING
        if typos == 0 and all(any(w.startswith(qt) for w in entry.name_words) for qt in q_tokens):
            return WORD_PREFIX
        if q in entry.keywords:
            return KEYWORD
        if typos == 0 and any(k.startswith(q) for k in entry.keywords):
            return KEYWORD_PREFIX + 50
        if typos == 0:
            return KEYWORD_PREFIX
        # Typos: prefer emojis whose *name* is close to the query over keyword hits.
        name_typos = 0
        memo = {} if memo is None else memo
        for qt in q_tokens:
            limit = max_distance(qt)
            best = limit + 1
            for w in entry.name_words:
                d = memo.get((qt, w))
                if d is None:
                    d = distance(qt, w, limit)
                    if len(w) > len(qt):
                        d = min(d, distance(qt, w[: len(qt)], limit))
                    memo[(qt, w)] = d
                best = min(best, d)
            if best > limit:
                return FUZZY - 40 * typos
            name_typos += best
        return FUZZY + 100 - 40 * name_typos
