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
        st.record(e, 3)
    assert st.recents == ["b", "a", "c"]
    assert st.counts == {"a": 2, "b": 2, "c": 1}
    st.record("d", 3)
    assert st.recents == ["d", "b", "a"]
    assert st.toggle_favorite("x") is True and st.toggle_favorite("x") is False
    path = tmp_path / "s.json"
    state.save(st, path)
    assert state.load(path) == st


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
