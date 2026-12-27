"""The picker built offscreen: rows fill their columns, saved texts, kaomoji/symbol filtering."""

from PySide6.QtCore import QEvent, Qt
from PySide6.QtGui import QKeyEvent
from PySide6.QtWidgets import QApplication

from emojify import config, emojidata, state
from emojify.search import SearchIndex


def make_picker(columns=9, size=32, st=None):
    from emojify.ui.picker import Picker

    QApplication.instance() or QApplication([])
    db = emojidata.load()
    cfg = config.Config()
    cfg.window.columns, cfg.window.emoji_size, cfg.window.animations = columns, size, False
    p = Picker(cfg, st or state.State(), db, SearchIndex(db.emojis, cfg.general.languages),
               {e.char for e in db.emojis}, "Noto Color Emoji")
    p.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
    p.present()
    QApplication.processEvents()
    return p


def first_row(grid) -> int:
    y0 = grid.visualRect(grid.model_.index(0)).y()
    return sum(1 for i in range(min(grid.model_.rowCount(), 60)) if grid.visualRect(grid.model_.index(i)).y() == y0)


def test_rows_fill_every_column():
    from emojify.ui.picker import EMOJI, KAOMOJI, SYMBOLS

    for columns, size in [(9, 32), (7, 40), (12, 24), (4, 16)]:
        p = make_picker(columns, size)
        for mode in (EMOJI, KAOMOJI, SYMBOLS):
            p.set_mode(mode)
            p.show_view(0)
            QApplication.processEvents()
            assert first_row(p.grid) == p.grid.per_row, (columns, size, mode)
        p.hide()


def test_saved_texts():
    from emojify.ui.picker import TEXTS

    st = state.State()
    p = make_picker(st=st)

    def key(k, mods=Qt.KeyboardModifier.NoModifier):
        p._key_press(QKeyEvent(QEvent.Type.KeyPress, k, mods, ""))

    key(Qt.Key.Key_N, Qt.KeyboardModifier.ControlModifier)
    assert p.mode == TEXTS
    p.search.setText("Saludos, Ana")
    key(Qt.Key.Key_Return)
    assert st.texts == ["Saludos, Ana"]
    assert p.selected_text() == "Saludos, Ana"
    st.favorites.append("Saludos, Ana")
    p.start_writing(0)
    p.search.setText("Un saludo, Ana")
    key(Qt.Key.Key_Return)
    assert st.texts == ["Un saludo, Ana"] and st.favorites == ["Un saludo, Ana"]
    p.search.setText("saludo")
    assert p.selected_text() == "Un saludo, Ana"
    p.search.clear()
    p.start_writing(0)
    p.search.setText("")
    key(Qt.Key.Key_Return)  # empty deletes it
    assert st.texts == [] and st.favorites == []
    p.hide()


def test_drawable_sections_drop_what_fonts_cannot_draw(monkeypatch, tmp_path):
    from emojify import paths
    from emojify.ui import fontcheck, picker

    monkeypatch.setattr(paths, "CACHE_DIR", tmp_path)  # what it finds is kept on disk
    QApplication.instance() or QApplication([])
    real = fontcheck.text_problems
    fontcheck.text_problems = lambda texts, family, px=24: {
        "→": fontcheck.COLOR, "(◕‿◕)": fontcheck.MISSING, "(^_^)": fontcheck.COLOR}
    picker.drawable_sections.cache_clear()
    try:
        sections = picker.drawable_sections("test")
        assert "→" not in sections["symbols"].texts  # a symbol in color looks like an emoji
        assert "(◕‿◕)" not in sections["kaomoji"].texts  # an empty box
        assert "(^_^)" in sections["kaomoji"].texts  # a colored part is fine in a kaomoji
    finally:
        fontcheck.text_problems = real
        picker.drawable_sections.cache_clear()


def test_ctrl_c_copies_the_selected_item():
    p = make_picker()
    copied = []
    p.copy.connect(copied.append)
    p.search.setText("corazón")
    QApplication.processEvents()
    expected = p.selected_text()
    assert expected
    p._key_press(QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_C, Qt.KeyboardModifier.ControlModifier, ""))
    assert copied == [expected]
    p.search.selectAll()  # with text selected in the search box, Ctrl+C copies that instead (Qt's own)
    assert not p._key_press(QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_C, Qt.KeyboardModifier.ControlModifier, ""))
    assert copied == [expected]
    p.hide()


def test_nothing_is_written_if_the_focus_leaves_before_enter_is_released():
    """Staying open: the emoji chosen for one window was written half a second later in the next one."""
    p = make_picker()
    got = []
    p.insert.connect(lambda text, close: got.append(text))
    p.sticky, p.cfg.general.close_on_select = True, False
    p.search.setText("fire")
    p._enter_down = True
    p._key_press(QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Return, Qt.KeyboardModifier.NoModifier, ""))
    assert p._pending is not None
    p.set_passive(True)  # another window took the focus
    p._flush_pending(True)  # what the timer does after 500 ms
    assert got == []
    p.hide()
