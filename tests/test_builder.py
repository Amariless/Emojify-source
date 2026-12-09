import gzip
import json

import pytest

from emojify import builder, emojidata

BASE = [
    {"label": "regional indicator A", "emoji": "🇦", "hexcode": "1F1E6", "version": 0},  # no group: skipped
    {"label": "grinning face", "emoji": "😀", "hexcode": "1F600", "tags": ["face", "grin"], "group": 0, "order": 1, "version": 1,
     "emoticon": ":D"},
    {"label": "red heart", "emoji": "❤️", "tags": ["heart"], "group": 0, "order": 2, "version": 0.6,
     "emoticon": ["<3", "♥"]},
    {"label": "light skin tone", "emoji": "🏻", "group": 2, "order": 3, "version": 1},  # component: skipped
    {"label": "waving hand", "emoji": "👋", "tags": ["wave"], "group": 1, "order": 4, "version": 0.6,
     "skins": [{"emoji": "👋🏻", "tone": 1, "version": 1}, {"emoji": "👋🏿", "tone": 5, "version": 1}]},
    {"label": "handshake", "emoji": "🤝", "tags": ["deal"], "group": 1, "order": 5, "version": 3,
     "skins": [{"emoji": "🤝🏻", "tone": 1}, {"emoji": "🫱🏻‍🫲🏿", "tone": [1, 5]}]},
]
ES = [
    {"label": "cara sonriendo", "emoji": "😀", "tags": ["cara", "sonrisa"]},
    {"label": "corazón rojo", "emoji": "❤️", "tags": ["corazón"]},
    {"label": "mano saludando", "emoji": "👋", "tags": ["saludo"]},
]
CLDR_419 = {"❤": {"default": ["amor", "corazón"]}, "😀": {"default": ["feliz"], "tts": ["carita feliz"]}}
MESSAGES = {"en": {"0": "smileys & emotion", "1": "people & body"}, "es": {"0": "emoticonos", "1": "personas"}}


def build():
    maps = {
        "en": builder.emojibase_maps(BASE),
        "es": builder.emojibase_maps(ES),
        "es-419": builder.cldr_maps(CLDR_419),
    }
    return builder.build(BASE, ["en", "es", "es-419"], maps, MESSAGES, {"emojibase": "x"})


def test_key_ignores_variation_selectors():
    assert builder.key("❤️") == builder.key("❤") == "❤"


def test_parent_locales():
    assert builder.parent_locales("es-419") == ["es-419", "es"]
    assert builder.parent_locales("en") == ["en"]


def test_build_skips_components_and_ungrouped():
    data = build()
    assert [e["e"] for e in data["emojis"]] == ["😀", "❤️", "👋", "🤝"]
    assert [g["id"] for g in data["groups"]] == [0, 1]


def test_names_keywords_and_fallback():
    heart = build()["emojis"][1]
    assert heart["n"] == {"en": "red heart", "es": "corazón rojo", "es-419": "corazón rojo"}  # es-419 falls back to es
    assert heart["k"]["es-419"] == ["amor", "corazón"]  # CLDR key without FE0F matched
    smile = build()["emojis"][0]
    assert smile["n"]["es-419"] == "carita feliz"
    hand = build()["emojis"][2]
    assert hand["k"]["es-419"] == ["saludo"]  # inherited from es


def test_groups_names_fallback():
    groups = build()["groups"]
    assert groups[0]["names"] == {"en": "smileys & emotion", "es": "emoticonos", "es-419": "emoticonos"}


def test_skins_and_emoticons():
    data = build()
    hand, shake = data["emojis"][2], data["emojis"][3]
    assert hand["t"][0][:2] == [1, "👋🏻"]
    assert data["emojis"][0]["x"] == [":D"]
    assert data["emojis"][1]["x"] == ["<3", "♥"]
    db = emojidata.from_dict(data, None)
    assert db.emojis[2].with_tone(5) == "👋🏿"
    assert db.emojis[2].with_tone(3) == "👋"  # missing tone -> base
    assert db.emojis[3].with_tone(1) == "🤝🏻"
    assert db.find("👋🏿") is db.emojis[2]


def test_cldr_maps_prefers_base_annotations_over_derived():
    names, kws = builder.cldr_maps({"👋": {"default": ["hola"], "tts": ["mano"]}},
                                   {"👋": {"default": ["x"], "tts": ["y"]}, "👋🏻": {"tts": ["mano: claro"]}})
    assert names["👋"] == "mano" and kws["👋"] == ["hola"]
    assert names["👋🏻"] == "mano: claro"


def _valid():
    data = build()
    data["emojis"] = data["emojis"] * 300
    return data


def test_validate_accepts_good_data():
    builder.validate(_valid())


@pytest.mark.parametrize("breaker", [
    lambda d: d.update(schema=99),
    lambda d: d.update(emojis=d["emojis"][:10]),
    lambda d: d.update(locales=["es"]),
    lambda d: d.update(groups=[]),
    lambda d: d["emojis"].__setitem__(0, {"e": "", "n": {"en": "x"}, "g": 0}),
    lambda d: d["emojis"].__setitem__(0, {"e": "😀", "n": {}, "g": 0}),
    lambda d: d["emojis"].__setitem__(0, {"e": "😀", "n": {"en": "x"}, "g": 7}),
])
def test_validate_rejects_bad_data(breaker):
    data = _valid()
    breaker(data)
    with pytest.raises(builder.DataError):
        builder.validate(data)


def test_save_atomic_roundtrip_and_keeps_old_on_failure(tmp_path):
    path = tmp_path / "emojis.json.gz"
    good = _valid()
    builder.save_atomic(good, path)
    assert builder.load(path)["emojis"][0]["e"] == "😀"
    bad = _valid()
    bad["schema"] = 0
    with pytest.raises(builder.DataError):
        builder.save_atomic(bad, path)
    assert builder.load(path)["schema"] == builder.SCHEMA  # previous file untouched
    assert [p.name for p in tmp_path.iterdir()] == ["emojis.json.gz"]  # no temp leftovers


def test_update_with_fake_network(tmp_path):
    files = {
        "https://data.jsdelivr.com/v1/package/npm/emojibase-data": {"tags": {"latest": "1.0.0"}},
        "https://data.jsdelivr.com/v1/package/npm/cldr-annotations-full": {"tags": {"latest": "2.0.0"}},
    }
    big_base = [dict(e, order=i) for i, e in enumerate(BASE * 300)]

    def fetch(url):
        if url in files:
            return files[url]
        if url.endswith("/en/data.json"):
            return big_base
        if url.endswith("/es/data.json"):
            return ES
        if url.endswith("/shortcodes/github.json"):
            return {"1F600": "grinning"}
        if url.endswith("/shortcodes/iamcal.json"):
            return {"1F600": ["grinning", "grin_face"]}
        if url.endswith("messages.json"):
            return {"groups": [{"order": 0, "message": "g0"}, {"order": 1, "message": "g1"}]}
        if "annotationsDerived/es-419" in url:
            raise OSError("404")
        if "annotations/es-419" in url:
            return {"annotations": {"annotations": CLDR_419}}
        raise AssertionError(url)

    path = tmp_path / "e.json.gz"
    changed, msg = builder.update(path, ["es", "es-419"], fetch=fetch)
    assert changed and "actualizados" in msg
    data = builder.load(path)
    assert data["locales"] == ["en", "es", "es-419"]
    assert data["sources"] == {"emojibase": "1.0.0", "cldr": "2.0.0"}
    assert builder.update(path, ["es"], current=data, fetch=fetch) == (False, "Los datos ya están al día.")
    assert data["emojis"][0]["s"] == ["grinning", "grin_face"]
    assert builder.update(path, ["es"], current=dict(data, schema=1), fetch=fetch)[0]  # old format: rebuilt


def test_bundled_data_is_valid():
    from emojify import paths
    with gzip.open(paths.BUNDLED_EMOJI_FILE, "rt", encoding="utf-8") as fh:
        data = json.load(fh)
    builder.validate(data)
    assert {"en", "es", "es-419"} <= set(data["locales"])
