import sys

from emojify import config, state


def test_roundtrip(tmp_path):
    path = tmp_path / "config.toml"
    cfg = config.Config()
    cfg.general.close_on_select = False
    cfg.insertion.keep_in_clipboard = True
    cfg.general.languages = ["en", "pt"]
    cfg.general.shortcut = 'Ctrl+"'
    config.save(cfg, path)
    loaded = config.load(path)
    assert loaded == cfg


def test_invalid_values_fall_back(tmp_path):
    path = tmp_path / "config.toml"
    path.write_text('[general]\nopen_view = "nope"\nskin_tone = 9\nclose_on_select = "si"\n[window]\ncolumns = 1\n')
    cfg = config.load(path)
    assert cfg.general.open_view == "recents"
    assert cfg.general.skin_tone == 5
    assert cfg.general.close_on_select is True  # wrong type ignored
    assert cfg.window.columns == 4


def test_broken_file_gives_defaults(tmp_path):
    path = tmp_path / "config.toml"
    path.write_text("[general\nshortcut = ")
    assert config.load(path) == config.Config()


def test_state_recents(tmp_path):
    st = state.State()
    for e in "abcab":
        st.record(e, 3, now=1000.0)
    assert st.recents == ["b", "a", "c"]
    assert {e: st.score(e, 1000.0) for e in "abc"} == {"a": 2, "b": 2, "c": 1}
    st.record("d", 3)
    assert st.recents == ["d", "b", "a"]
    assert st.toggle_favorite("x") is True and st.toggle_favorite("x") is False
    path = tmp_path / "s.json"
    state.save(st, path)
    assert state.load(path) == st


def test_usage_fades_with_time(tmp_path):
    day = 86400
    st = state.State()
    for _ in range(10):
        st.record("old", 36, now=0)  # a favourite from long ago
    for _ in range(3):
        st.record("new", 36, now=120 * day)  # what the user picks lately
    assert st.score("old", 120 * day) == 10 * 0.5 ** 4
    assert st.frequent() == ["new", "old"] or st.score("new") > st.score("old")
    st.record("kaomoji", 36, extra=True, now=0)
    assert st.recents_extra == ["kaomoji"] and "kaomoji" not in st.recents
    (tmp_path / "v11.json").write_text('{"counts": {"a": 4, "b": 0}, "recents": ["a"]}')  # Emojify 1.1
    old = state.load(tmp_path / "v11.json")
    assert round(old.score("a")) == 4 and "b" not in old.usage
    st.custom_words = {"🌐": ["internet"], "x": []}
    state.save(st, tmp_path / "s.json")
    assert state.load(tmp_path / "s.json").custom_words == {"🌐": ["internet"]}


def test_position_and_pin(tmp_path):
    path = tmp_path / "config.toml"
    path.write_text('[window]\nposition = "remember"\npinned = true\n')
    cfg = config.load(path)
    assert cfg.window.position == "tray"  # old value from 0.1 falls back to the new default
    assert cfg.window.pinned is True
    assert config.Config().system.tray_icon is (sys.platform == "win32")
    st = state.State(pinned_pos={"DP-1": [10, 20], "HDMI-A-1": [5, 900]})
    state.save(st, tmp_path / "s.json")
    assert state.load(tmp_path / "s.json").pinned_pos == {"DP-1": [10, 20], "HDMI-A-1": [5, 900]}
    (tmp_path / "old.json").write_text('{"pinned_pos": [1, 2]}')  # format of 0.2
    assert state.load(tmp_path / "old.json").pinned_pos == {}


def test_first_run_leaves_the_interface_on_automatic(tmp_path):
    cfg = config.first_run(tmp_path / "config.toml")
    assert cfg.general.ui_language == ""
    assert config.load(tmp_path / "config.toml").general.ui_language == ""
