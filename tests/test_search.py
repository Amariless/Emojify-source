import pytest

from emojify import emojidata
from emojify.emojidata import Emoji
from emojify.search import SearchIndex, distance, normalize


def make(char, order, en, es, en_kw=(), es_kw=(), emoticons=()):
    return Emoji(char, 0, 1.0, order, {"en": en, "es": es}, {"en": list(en_kw), "es": list(es_kw)},
                 emoticons=list(emoticons))


@pytest.fixture
def index():
    emojis = [
        make("😀", 0, "grinning face", "cara sonriendo", ["happy", "smile"], ["feliz", "sonrisa"]),
        make("❤️", 1, "red heart", "corazón rojo", ["love"], ["amor", "corazón"], ["<3"]),
        make("💔", 2, "broken heart", "corazón roto", ["sad"], ["triste"]),
        make("♥️", 3, "heart suit", "palo de corazones", ["card"], ["carta"]),
        make("🔥", 4, "fire", "fuego", ["flame", "lit"], ["llama"]),
        make("🐶", 5, "dog face", "cara de perro", ["pet"], ["mascota", "perro"]),
        make("🚀", 6, "rocket", "cohete", ["space"], ["espacio"]),
        make("🙂", 7, "slightly smiling face", "cara sonriendo ligeramente", ["smile"], ["sonrisa"]),
    ]
    return SearchIndex(emojis, ["es", "en"])


def chars(results):
    return [e.char for e in results]


def test_normalize_strips_accents_case_and_punctuation():
    assert normalize("  CORAZÓN  Rojo!! ") == "corazon rojo"
    assert normalize("Ñandú") == "nandu"
    assert normalize("bandera: Perú") == "bandera peru"


def test_distance_bounded():
    assert distance("corazon", "corazon", 2) == 0
    assert distance("corazn", "corazon", 2) == 1
    assert distance("coarzon", "corazon", 2) == 1  # transposition
    assert distance("abc", "xyzxyz", 1) == 2  # returns limit + 1 when exceeded


def test_accents_and_case_are_ignored(index):
    assert chars(index.search("corazón")) == chars(index.search("CORAZON"))
    assert chars(index.search("corazon"))[0] == "❤️"


def test_languages_are_mixed(index):
    assert chars(index.search("heart"))[:2] == ["❤️", "💔"]
    assert chars(index.search("corazón"))[:2] == ["❤️", "💔"]
    assert "❤️" in chars(index.search("love"))
    assert "❤️" in chars(index.search("amor"))


def test_ranking_exact_beats_prefix_beats_keyword_beats_fuzzy(index):
    # exact name
    assert chars(index.search("fuego"))[0] == "🔥"
    # name prefix beats keyword match ("perro" is a keyword of 🐶 but "cara" prefixes names)
    res = chars(index.search("cara"))
    assert res[:3] == ["😀", "🐶", "🙂"]
    # keyword only
    assert chars(index.search("mascota")) == ["🐶"]
    # whole first word ("corazon rojo") ranks above longer words ("corazones")
    res = chars(index.search("corazon"))
    assert res.index("❤️") < res.index("♥️")


def test_typos_are_tolerated(index):
    assert chars(index.search("cohte"))[0] == "🚀"
    assert chars(index.search("fuefo"))[0] == "🔥"
    assert chars(index.search("corazn"))[0] in {"❤️", "💔"}
    # typo while still typing a prefix
    assert "🚀" in chars(index.search("coheet"))


def test_short_queries_do_not_fuzzy_match(index):
    assert "🔥" not in chars(index.search("xz"))


def test_multi_word_queries(index):
    assert chars(index.search("cara perro")) == ["🐶"]
    assert chars(index.search("corazon roto"))[0] == "💔"


def test_emoticon(index):
    assert chars(index.search("<3"))[0] == "❤️"


def test_boost_breaks_ties(index):
    plain = chars(index.search("sonrisa"))
    assert plain[:2] == ["😀", "🙂"]
    boosted = index.search("sonrisa", boost={index._entries[7].emoji: 5})
    assert chars(boosted)[0] == "🙂"


def test_empty_query(index):
    assert index.search("") == []
    assert index.search("   ") == []


def test_locale_switch(index):
    index.set_locales(["en"])
    assert chars(index.search("fire"))[0] == "🔥"
    assert "🔥" not in chars(index.search("llama"))


def test_real_data_common_queries():
    db = emojidata.load()
    idx = SearchIndex(db.emojis, ["es", "es-419", "en"])
    assert chars(idx.search("corazón"))[0] == "❤️"
    assert chars(idx.search("heart", limit=10)).count("❤️") == 1
    assert chars(idx.search("fuego"))[0] == "🔥"
    assert chars(idx.search("pulgar arriba"))[0] == "👍"
    assert "🇨🇴" in chars(idx.search("colombia"))
    assert "😂" in chars(idx.search("jaja", limit=5))
    assert chars(idx.search("cohete"))[0] == "🚀"
    assert chars(idx.search("perrro"))[0] in {"🐕", "🐶"}


def test_shortcodes():
    sob = Emoji("😭", 0, 1.0, 0, {"en": "loudly crying face", "es": "cara llorando fuerte"}, {}, shortcodes=("sob",))
    up = Emoji("👍", 0, 1.0, 1, {"en": "thumbs up", "es": "pulgar hacia arriba"}, {}, shortcodes=("+1", "thumbsup"))
    env = Emoji("✉️", 0, 1.0, 2, {"en": "envelope", "es": "sobre"}, {"es": ["sobre", "carta"]})
    index = SearchIndex([env, sob, up], ["es", "en"])
    assert chars(index.search("sob"))[0] == "😭"  # not ✉️ ("sobre")
    assert chars(index.search(":sob:"))[0] == "😭"
    assert chars(index.search("+1")) [0] == "👍"
    assert chars(index.search(":thumbs"))[0] == "👍"


def test_custom_words(index):
    assert "🚀" not in chars(index.search("internet"))
    index.set_custom({"🚀": ["internet", "Lanzamiento rápido"]})
    assert chars(index.search("internet"))[0] == "🚀"
    assert chars(index.search("lanzamiento"))[0] == "🚀"  # normalized like everything else
    assert chars(index.search("fuego"))[0] == "🔥"  # other searches don't change
    index.set_custom({})
    assert "🚀" not in chars(index.search("internet"))
