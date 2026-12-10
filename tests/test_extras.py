from emojify import extras
from emojify.extras_i18n import GROUP_WORDS, LANGS, NAMES
from emojify.search import SearchIndex


def test_no_duplicates_and_every_category_has_items():
    for key, section in extras.sections().items():
        texts = [e.char for e in section.items]
        assert len(texts) == len(set(texts)), key
        assert section.texts == set(texts)
        for gi, group in enumerate(section.groups):
            assert any(e.group == gi for e in section.items), (key, group.title)


def test_symbols_that_are_emojis_are_left_out():
    symbols = extras.sections()[extras.SYMBOLS].texts
    assert not {"☝", "⚡", "⚓"} & symbols


def test_ascii_forms_find_their_symbol():
    index = SearchIndex(extras.sections()[extras.SYMBOLS].items, ["es", "en"])
    for typed, symbol in [("->", "→"), ("<=", "≤"), ("(c)", "©"), ("1/2", "½"), ("^2", "²"), ("!=", "≠")]:
        assert index.search(typed, limit=1)[0].char == symbol, typed
    assert set(extras.ASCII_FORMS) <= extras.sections()[extras.SYMBOLS].texts


def test_kaomoji_named_in_every_language():
    items = extras.sections()[extras.KAOMOJI].items
    assert len({e.names["en"] for e in items}) == len(items)  # the key of the translations
    assert set(NAMES) == {e.names["en"] for e in items}
    for e in items:
        assert all(e.names.get(lang) for lang in ("es", "en", *LANGS)), e.char
    titles = {g.title for s in extras.sections().values() for g in s.groups}
    assert titles <= set(GROUP_WORDS)
    assert all(len(words.split("|")) == len(LANGS) for words in GROUP_WORDS.values())


def test_search_in_other_languages():
    kao = SearchIndex(extras.sections()[extras.KAOMOJI].items, ["fr"])
    assert "(=^･ω･^=)" in [e.char for e in kao.search("chat", limit=3)]
    sym = SearchIndex(extras.sections()[extras.SYMBOLS].items, ["de"])
    assert sym.search("Pfeil", limit=1)[0].char == "→"
