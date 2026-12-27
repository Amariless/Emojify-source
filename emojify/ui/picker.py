"""The picker window: search field, emoji grid, preview and category bar."""

from __future__ import annotations

from functools import lru_cache

from PySide6.QtCore import (QEasingCurve, QEvent, QObject, QPropertyAnimation, QRect, QRectF, Qt, QTimer,
                            QVariantAnimation, Signal)
from PySide6.QtGui import (QAction, QColor, QCursor, QFont, QGuiApplication, QIcon, QKeyEvent, QMouseEvent, QPainter,
                           QPaintEvent)
from PySide6.QtWidgets import (
    QApplication, QGraphicsOpacityEffect, QHBoxLayout, QLabel, QLineEdit, QMenu, QSizePolicy, QToolButton,
    QVBoxLayout, QWidget,
)

from ..config import Config
from .. import desktop
from .. import extras, i18n
from ..extras import KAOMOJI, SYMBOLS, ExtraGroup, Section
from ..i18n import N_, _
from ..emojidata import TONE_SWATCHES, Emoji, EmojiDB
from ..search import SearchIndex
from ..state import State
from . import fontcheck, theme
from .effects import fade_in, kwindoweffects, ms, rounded_region, see_through, set_animations, shadow_pixmap
from .grid import SCROLLBAR_MARGIN, SCROLLBAR_WIDTH, EmojiGrid
from . import placement
from . import icons
from ..debug import log

PICKER_CAPTION = "Emojify Picker"  # matched by the KWin script and the Sway/Hyprland window rules
SELF_PLACED = desktop.current().places_window  # Windows, X11: the app positions the picker
KWIN = desktop.current().id == "kde"  # the KWin script places it and reads commands from its title
SHADOW = 18
RADIUS = 14
TONE_NAMES = ["Sin tono (amarillo)", "Claro", "Claro medio", "Medio", "Oscuro medio", "Oscuro"]  # translated on use
NAV_KEYS = {Qt.Key.Key_Up, Qt.Key.Key_Down, Qt.Key.Key_Left, Qt.Key.Key_Right, Qt.Key.Key_PageUp, Qt.Key.Key_PageDown}

# Views that are not emoji groups
RECENTS, FAVORITES = "recents", "favorites"
# Sections of the picker, each with its own categories (tabs above the grid, Ctrl+Tab)
EMOJI = "emoji"
TEXTS = "texts"  # the user's own saved texts
MODES = [EMOJI, KAOMOJI, SYMBOLS, TEXTS]
WIDE = (KAOMOJI, TEXTS)  # sections drawn as wide text cells
PLACEHOLDERS = {EMOJI: N_("Buscar emoji…"), KAOMOJI: N_("Buscar kaomoji…"), SYMBOLS: N_("Buscar símbolo…"),
                TEXTS: N_("Buscar en tus textos…")}
TEXTS_GROUP = ExtraGroup(N_("Mis textos"), "✎")


@lru_cache(maxsize=4)
def drawable_sections(family: str) -> dict[str, Section]:
    """Kaomoji and symbols without what the fonts can't draw: no empty boxes, and no symbol that
    would come out as a color emoji (☝ ⚡ ⚓ with some fonts)."""
    out = {}
    sections = extras.sections()
    problems = fontcheck.cached_text_problems([e.char for sec in sections.values() for e in sec.items], family)
    for key, sec in sections.items():
        bad = {t for t in sec.texts if problems.get(t) == fontcheck.MISSING or key == SYMBOLS and t in problems}
        if bad:
            log("hidden", key, "".join(sorted(bad)))
        items = [e for e in sec.items if e.char not in bad]
        out[key] = Section(sec.key, sec.title, sec.groups, items, {e.char for e in items})
    return out


class PillBar(QWidget):
    """A row of checkable buttons whose checked background slides from one button to the next."""

    def __init__(self, picker: "Picker", radius: int) -> None:
        super().__init__(picker)
        self.picker = picker
        self.radius = radius
        self.buttons: list[QToolButton] = []
        self._painted: QRectF | None = None  # the pill as last drawn
        self._from: QRectF | None = None
        self._anim = QVariantAnimation(self, startValue=0.0, endValue=1.0)
        self._anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._anim.valueChanged.connect(lambda _v: self.update())

    def add(self, button: QToolButton) -> None:
        button.setProperty("pill", True)  # its own checked background stays transparent
        button.toggled.connect(lambda on: on and self._moved())
        self.buttons.append(button)

    def _target(self) -> QRectF | None:
        b = next((b for b in self.buttons if b.isChecked() and b.isVisible()), None)
        return QRectF(b.geometry()) if b is not None else None

    def _moved(self) -> None:
        duration = ms(170)
        if self._painted is None or not self.isVisible() or duration <= 0:
            self._from = None
            self.update()
            return
        self._from = self._painted
        self._anim.stop()
        self._anim.setDuration(duration)
        self._anim.start()

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self._anim.stop()
        self._from = None  # no slide from where the pill was before this bar was hidden

    def paintEvent(self, event: QPaintEvent) -> None:
        target = self._target()
        if target is None:
            self._painted = None
            return
        rect = target
        if self._from is not None and self._anim.state() == QVariantAnimation.State.Running:
            t, a = float(self._anim.currentValue()), self._from
            rect = QRectF(a.x() + (target.x() - a.x()) * t, a.y() + (target.y() - a.y()) * t,
                          a.width() + (target.width() - a.width()) * t, a.height() + (target.height() - a.height()) * t)
        self._painted = rect
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(self.picker.colors.selected)
        p.drawRoundedRect(rect, self.radius, self.radius)


class DragHandle(QWidget):
    """Small grip at the top of the window: drag it to move the picker."""

    def __init__(self, picker: "Picker") -> None:
        super().__init__(picker)
        self.picker = picker
        self.setFixedHeight(10)
        self.setCursor(Qt.CursorShape.SizeAllCursor)
        self.setToolTip(_("Arrastra para mover la ventana"))
        self.setAttribute(Qt.WidgetAttribute.WA_Hover)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        handle = self.window().windowHandle()
        if event.button() == Qt.MouseButton.LeftButton and handle is not None:
            handle.startSystemMove()

    def paintEvent(self, event: QPaintEvent) -> None:
        c = self.picker.colors
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(c.muted if self.underMouse() else c.border)
        w = 40
        p.drawRoundedRect((self.width() - w) // 2, (self.height() - 4) // 2, w, 4, 2, 2)


class SearchField(QLineEdit):
    """Search box. While the keyboard is captured the window is not focused (the chat keeps the
    focus), so Qt hides the text cursor: it is drawn here instead."""

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self._captured = False
        self._blink_on = True
        self._blink = QTimer(self, timeout=self._toggle_blink)

    def set_captured(self, captured: bool) -> None:
        if captured == self._captured:
            return
        self._captured = captured
        self.setProperty("captured", captured)
        self.style().unpolish(self)
        self.style().polish(self)
        self._blink_on = True
        flash = QGuiApplication.styleHints().cursorFlashTime()
        if captured and flash > 0:
            self._blink.start(flash // 2)
        else:
            self._blink.stop()
        self.update()

    def _toggle_blink(self) -> None:
        self._blink_on = not self._blink_on
        self.update()

    def event(self, ev: QEvent) -> bool:
        if self._captured and ev.type() == QEvent.Type.KeyPress:
            self._blink_on = True  # solid while typing
            if self._blink.isActive():
                self._blink.start()
        return super().event(ev)

    def paintEvent(self, event: QPaintEvent) -> None:
        super().paintEvent(event)
        if self._captured and self._blink_on and not self.hasFocus():
            r = self.cursorRect()
            p = QPainter(self)
            p.fillRect(QRect(r.center().x(), r.top(), 1, r.height()), self.palette().text())


class TonePopup(QWidget):
    """Row with the same emoji in every skin tone; ← → to move, Enter/Space or click to insert."""

    chosen = Signal(object, str, object, bool)  # Emoji, variant, Qt.KeyboardModifiers, chosen with Enter

    def __init__(self, picker: "Picker") -> None:
        super().__init__(picker)  # an overlay inside the picker: no extra Wayland surface
        self.picker = picker
        self.hide()
        self.row = QHBoxLayout(self)
        self.row.setContentsMargins(8, 8, 8, 8)
        self.row.setSpacing(4)
        self.buttons: list[QToolButton] = []
        self.emoji: Emoji | None = None
        self.variants: list[str] = []
        self.index = 0

    def open(self, emoji: Emoji, variants: list[str], current: str, anchor) -> None:
        for b in self.buttons:
            b.deleteLater()
        self.buttons.clear()
        self.emoji, self.variants = emoji, variants
        self.index = variants.index(current) if current in variants else 0
        font = QFont(self.picker.emoji_family)
        font.setPixelSize(round(self.picker.cfg.window.emoji_size * 0.82))
        cell = self.picker.cfg.window.emoji_size + 14
        for i, v in enumerate(variants):
            b = QToolButton(self)
            b.setText(v)
            b.setFont(font)
            b.setFixedSize(cell, cell)
            b.setAutoRaise(True)
            b.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            b.clicked.connect(lambda _=False, k=i: self._choose(k, QGuiApplication.keyboardModifiers(), False))
            self.row.addWidget(b)
            self.buttons.append(b)
        c = self.picker.colors
        self.setStyleSheet(
            f"QToolButton {{ border: none; border-radius: 9px; background: transparent; }}"
            f"QToolButton:hover {{ background: rgba({c.text.red()},{c.text.green()},{c.text.blue()},0.09); }}")
        self._mark()
        self.adjustSize()
        card = self.picker.rect().adjusted(SHADOW + 6, SHADOW + 6, -SHADOW - 6, -SHADOW - 6)
        x = min(max(anchor.x(), card.left()), card.right() - self.width())
        y = anchor.y() if anchor.y() + self.height() <= card.bottom() else anchor.y() - self.height() - cell
        self.move(x, y)
        self.show()
        self.raise_()
        fade_in(self, 120)

    def _mark(self) -> None:
        c = self.picker.colors
        sel = f"rgba({c.accent.red()},{c.accent.green()},{c.accent.blue()},0.28)"
        for i, b in enumerate(self.buttons):
            b.setStyleSheet(f"QToolButton {{ background: {sel}; border: 1px solid {c.accent.name()}; }}"
                            if i == self.index else "")

    def _choose(self, index: int, modifiers, enter: bool) -> None:
        log("tone chosen", index)
        self.hide()
        if self.emoji is not None:
            self.chosen.emit(self.emoji, self.variants[index], modifiers, enter)

    def handle_key(self, ev: QKeyEvent) -> bool:
        key = ev.key()
        if key in (Qt.Key.Key_Left, Qt.Key.Key_Right):
            self.index = (self.index + (1 if key == Qt.Key.Key_Right else -1)) % len(self.variants)
            self._mark()
        elif key in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space):
            if not ev.isAutoRepeat():
                self._choose(self.index, ev.modifiers(), key != Qt.Key.Key_Space)
        elif Qt.Key.Key_0 <= key <= Qt.Key.Key_9 and key - Qt.Key.Key_0 < len(self.variants):
            self._choose(key - Qt.Key.Key_0, ev.modifiers(), False)
        elif key == Qt.Key.Key_Escape:
            self.hide()
        else:
            return False
        return True

    def keyPressEvent(self, ev: QKeyEvent) -> None:
        if not self.handle_key(ev):
            super().keyPressEvent(ev)

    def paintEvent(self, event: QPaintEvent) -> None:
        c = self.picker.colors
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(c.border)
        bg = QColor(c.window)
        bg.setAlpha(250)
        p.setBrush(bg)
        p.drawRoundedRect(self.rect().adjusted(0, 0, -1, -1), 12, 12)


class Picker(QWidget):
    insert = Signal(str, bool)  # emoji, close afterwards
    shown = Signal()
    hidden = Signal()
    want_keyboard = Signal()  # click on the search box while the chat has the keyboard
    moved = Signal(str, str, str)  # screen, x, y relative to it (Windows; KWin reports it on Plasma)
    open_settings = Signal()
    copy = Signal(str)  # Ctrl+C / "Copiar": put this text on the clipboard
    config_changed = Signal()  # e.g. skin tone picked in the header
    state_changed = Signal()

    def __init__(self, cfg: Config, st: State, db: EmojiDB, index: SearchIndex, supported: set[str],
                 emoji_family: str) -> None:
        super().__init__(None, Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint)
        self.cfg, self.st, self.db, self.index = cfg, st, db, index
        self.supported = supported
        self.emoji_family = emoji_family
        self.sections: dict[str, Section] = dict(drawable_sections(QApplication.font().family()))
        self._extra_texts: set[str] = set()
        self._extra_by_text: dict[str, Emoji] = {}
        self._extra_index: dict[str, SearchIndex] = {}
        self._extra_langs: tuple[str, ...] = ()
        self._load_texts()
        self.mode = EMOJI
        self.views: dict[str, object] = {mode: RECENTS for mode in MODES}
        self._tagging: tuple[Emoji, str, str] | None = None  # (item, its text, search to restore) while editing words
        self._writing: tuple[int, str] | None = None  # (index in st.texts or -1 for a new one, search to restore)
        self._pending: tuple[str, bool] | None = None  # (emoji, close) waiting for Enter to be released
        self._committing = False
        self.sticky = False  # stays open after inserting; focus loss no longer closes it
        self.passive = False  # chat has the keyboard; clicks insert without taking the focus
        # Keyboard captured by Emojify (keygrab.py): the window never takes the focus at all.
        self.capture_mode = False
        self._seq = 0  # command counter for the KWin script (see kwin/contents/code/main.js)
        self._anim: QPropertyAnimation | None = None
        self.colors = theme.colors(cfg.window.theme, see_through(cfg.window.blur))

        self._set_caption("")
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground)
        self._build()
        self._enter_down = False
        self._release_timer = QTimer(self, singleShot=True, interval=500, timeout=lambda: self._flush_pending(True))
        self._placing = False
        self._moved_timer = QTimer(self, singleShot=True, interval=400, timeout=self._report_move)
        self.apply_config()

    @property
    def view(self) -> object:
        return self.views[self.mode]

    @view.setter
    def view(self, value: object) -> None:
        self.views[self.mode] = value

    @property
    def cat_buttons(self) -> dict[object, QToolButton]:
        return self.cat_buttons_by_mode[self.mode]

    # -- construction ---------------------------------------------------------

    def _build(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(SHADOW + 10, SHADOW + 3, SHADOW + 10, SHADOW + 8)
        root.setSpacing(8)
        self.drag_handle = DragHandle(self)
        root.addWidget(self.drag_handle)
        root.addSpacing(-5)  # the grip sits in the top margin, close to the search box

        header = QHBoxLayout()
        header.setSpacing(6)
        self._search_action = None
        self.search = SearchField(self)
        self.search.setPlaceholderText(_("Buscar emoji…"))
        self.search.textChanged.connect(self.refresh)
        self.search.installEventFilter(self)  # keys, and clicks while passive
        self.search.setMinimumHeight(34)
        header.addWidget(self.search, 1)

        self.tone_btn = self._tool_button("", _("Tono de piel (Ctrl+0…5)"))
        self.tone_menu = QMenu(self)
        for tone, (swatch, name) in enumerate(zip(TONE_SWATCHES, TONE_NAMES)):
            act = QAction(f"{swatch}  {_(name)}", self.tone_menu)
            act.triggered.connect(lambda _=False, t=tone: self.set_tone(t))
            self.tone_menu.addAction(act)
        self.tone_btn.clicked.connect(lambda: self.tone_menu.popup(self.tone_btn.mapToGlobal(self.tone_btn.rect().bottomLeft())))
        header.addWidget(self.tone_btn)

        self.pin_btn = self._tool_button("", _("Fijar: arrastra la ventana y se abrirá siempre ahí") + "\n"
                                         + _("Clic derecho: dónde aparece"), checkable=True)
        self.pin_btn.clicked.connect(self.set_pinned)
        self.pin_btn.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.pin_btn.customContextMenuRequested.connect(self._position_menu)
        header.addWidget(self.pin_btn)

        self.gear_btn = self._tool_button("", _("Ajustes (Ctrl+,)"))
        self.gear_btn.clicked.connect(self.open_settings.emit)
        header.addWidget(self.gear_btn)

        self.close_btn = self._tool_button("", _("Cerrar (Esc)"))
        self.close_btn.clicked.connect(self.dismiss)
        header.addWidget(self.close_btn)
        root.addLayout(header)

        title_row = QHBoxLayout()
        title_row.setSpacing(2)
        self.title = QLabel(self)
        self.title.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        title_row.addWidget(self.title, 1)
        self.mode_buttons: dict[str, QToolButton] = {}
        self.mode_bar = PillBar(self, 7)
        tabs = QHBoxLayout(self.mode_bar)
        tabs.setContentsMargins(0, 0, 0, 0)
        tabs.setSpacing(2)
        for mode, label in ((EMOJI, _("Emojis")), (KAOMOJI, _("Kaomoji")), (SYMBOLS, _("Símbolos")),
                            (TEXTS, _("Textos"))):
            b = QToolButton(self)
            b.setText(label)
            b.setCheckable(True)
            b.setChecked(mode == EMOJI)
            b.setAutoRaise(True)
            b.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            b.setProperty("modeTab", True)
            b.setToolTip(_("Cambiar de apartado: Ctrl+Tab"))
            b.clicked.connect(lambda _=False, m=mode: self.set_mode(m))
            self.mode_buttons[mode] = b
            self.mode_bar.add(b)
            tabs.addWidget(b)
        title_row.addWidget(self.mode_bar)
        root.addLayout(title_row)

        self.tone_popup = TonePopup(self)
        self.tone_popup.chosen.connect(self._tone_chosen)

        self.grid = EmojiGrid()
        self.grid.selectionModel().currentChanged.connect(lambda *_: self._update_preview())
        self.grid.activated_with.connect(self._clicked)
        self.grid.context_requested.connect(self._context_menu)
        root.addWidget(self.grid)

        self.empty = QLabel(self.grid.viewport())
        self.empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty.setWordWrap(True)
        self.empty.setMargin(16)
        self.empty.hide()
        QVBoxLayout(self.grid.viewport()).addWidget(self.empty)

        preview = QHBoxLayout()
        preview.setSpacing(10)
        self.preview_emoji = QLabel(self)
        self.preview_emoji.setFixedSize(46, 46)
        self.preview_emoji.setAlignment(Qt.AlignmentFlag.AlignCenter)
        preview.addWidget(self.preview_emoji)
        names = QVBoxLayout()
        names.setSpacing(0)
        self.preview_name = QLabel(self)
        self.preview_other = QLabel(self)
        for lbl in (self.preview_name, self.preview_other):
            lbl.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        names.addStretch(1)
        names.addWidget(self.preview_name)
        names.addWidget(self.preview_other)
        names.addStretch(1)
        preview.addLayout(names, 1)
        root.addLayout(preview)

        # One category bar per section; only the current one is visible.
        self.cat_bars: dict[str, QWidget] = {}
        self.cat_buttons_by_mode: dict[str, dict[object, QToolButton]] = {}
        self.cat_icons: dict[tuple[str, object], str | None] = {}  # None: the button shows a glyph instead
        for mode in MODES:
            bar = PillBar(self, 8)
            cats = QHBoxLayout(bar)
            cats.setContentsMargins(0, 0, 0, 0)
            cats.setSpacing(2)
            entries: list[tuple[object, str | None, str]] = [
                (RECENTS, "recent", _("Recientes")), (FAVORITES, "favorites", _("Favoritos")),
            ]
            if mode == EMOJI:
                entries += [(i, icons.GROUP_ICONS.get(g.id, "symbols"),
                             g.name([i18n.current(), *self.cfg.general.languages])) for i, g in enumerate(self.db.groups)]
            else:
                entries += [(i, "texts" if mode == TEXTS else None, _(g.title))
                            for i, g in enumerate(self.sections[mode].groups)]
            buttons: dict[object, QToolButton] = {}
            for view, icon_name, tip in entries:
                btn = self._tool_button("", tip, checkable=True)
                if icon_name is None:
                    btn.setText(self.sections[mode].groups[int(view)].icon)  # type: ignore[call-overload]
                if mode in (KAOMOJI, SYMBOLS):  # more categories than emoji groups: share the bar's width
                    btn.setMinimumWidth(22)
                    btn.setMaximumWidth(16777215)
                    btn.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
                self.cat_icons[(mode, view)] = icon_name
                btn.clicked.connect(lambda _=False, v=view: self.show_view(v))
                buttons[view] = btn
                bar.add(btn)
                cats.addWidget(btn)
            if mode == TEXTS:
                cats.addStretch(1)
                self.add_text_btn = self._tool_button("", _("Nuevo texto (Ctrl+N)"))
                self.add_text_btn.clicked.connect(lambda: self.start_writing())
                cats.addWidget(self.add_text_btn)
            self.cat_bars[mode] = bar
            self.cat_buttons_by_mode[mode] = buttons
            bar.setVisible(mode == EMOJI)
            root.addWidget(bar)

    def _tool_button(self, text: str, tip: str, checkable: bool = False) -> QToolButton:
        btn = QToolButton(self)
        btn.setText(text)
        btn.setToolTip(tip)
        btn.setAccessibleName(tip.split("\n")[0])  # icon-only buttons: what a screen reader says
        btn.setCheckable(checkable)
        btn.setAutoRaise(True)
        btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        btn.setFixedSize(34, 32)
        return btn

    # -- appearance -------------------------------------------------------------

    def apply_config(self) -> None:
        w = self.cfg.window
        set_animations(w.animations)
        self.colors = c = theme.colors(w.theme, see_through(w.blur))
        self.grid.configure(self.emoji_family, w.emoji_size, w.columns, w.rows, c)
        self.grid.delegate.favorites = set(self.st.favorites)
        self._apply_grid_layout()

        emoji_font = QFont(self.emoji_family)
        emoji_font.setPixelSize(18)
        self.tone_btn.setFont(emoji_font)
        glyph_fonts = {mode: QFont() for mode in MODES}
        glyph_fonts[SYMBOLS].setPixelSize(17)
        glyph_fonts[KAOMOJI].setPixelSize(13)  # whole little faces: ^‿^, T_T, ┻━┻
        dpr = self.devicePixelRatioF()
        for (mode, view), icon_name in self.cat_icons.items():
            btn = self.cat_buttons_by_mode[mode][view]
            if icon_name is None:
                btn.setFont(glyph_fonts[mode])
                continue
            btn.setIcon(icons.icon(icon_name, c.muted, c.accent, 20, max(dpr, 2.0)))
            btn.setIconSize(icons.icon_size(20))
        for btn, name in ((self.gear_btn, "settings"), (self.close_btn, "close"), (self.add_text_btn, "plus")):
            btn.setIcon(icons.icon(name, c.muted, c.accent, 20, max(dpr, 2.0)))
            btn.setIconSize(icons.icon_size(20))
        # Pin: tilted outline when free, upright pushed-in pin (accent) when pinned; no box.
        pin = icons.icon("pin", c.muted, None, 20, max(dpr, 2.0))
        pin.addPixmap(icons._pixmap("pinned", c.accent.rgba(), 20, max(dpr, 2.0)), QIcon.Mode.Normal, QIcon.State.On)
        pin.addPixmap(icons._pixmap("pinned", c.accent.rgba(), 20, max(dpr, 2.0)), QIcon.Mode.Active, QIcon.State.On)
        self.pin_btn.setIcon(pin)
        self.pin_btn.setIconSize(icons.icon_size(20))
        self.pin_btn.setStyleSheet("QToolButton:checked { background: transparent; }")
        self.pin_btn.setChecked(self.cfg.window.pinned)
        if self._search_action is not None:
            self.search.removeAction(self._search_action)
        self._search_action = self.search.addAction(icons.icon("search", c.muted, None, 16, max(dpr, 2.0)),
                                                    QLineEdit.ActionPosition.LeadingPosition)
        self.tone_btn.setText(TONE_SWATCHES[self.cfg.general.skin_tone])
        langs = self.cfg.general.languages
        for i, g in enumerate(self.db.groups):
            if i in self.cat_buttons_by_mode[EMOJI]:
                self.cat_buttons_by_mode[EMOJI][i].setToolTip(g.name([i18n.current(), *langs]).capitalize())

        def rgba(col: QColor) -> str:
            return f"rgba({col.red()},{col.green()},{col.blue()},{col.alphaF():.3f})"

        self.setStyleSheet(f"""
            QWidget {{ color: {rgba(c.text)}; }}
            QLineEdit {{
                background: {rgba(c.surface)}; border: 1px solid {rgba(c.border)}; border-radius: 9px;
                padding: 4px 8px; selection-background-color: {rgba(c.accent)};
            }}
            QLineEdit:focus {{ border: 1px solid {rgba(c.focus)}; }}
            QLineEdit[captured="true"] {{ border: 1px solid {rgba(c.focus)}; }}
            QToolButton {{ border: none; border-radius: 8px; background: transparent; padding: 0; }}
            QToolButton:hover {{ background: {rgba(c.hover)}; }}
            QToolButton:checked {{ background: {rgba(c.selected)}; }}
            QToolButton[modeTab="true"] {{ padding: 3px 9px; border-radius: 7px; color: {rgba(c.muted)}; }}
            QToolButton[modeTab="true"]:checked {{ color: {rgba(c.text)}; font-weight: 600; }}
            QToolButton[pill="true"]:checked {{ background: transparent; }}
            QScrollBar:vertical {{ background: transparent; width: {SCROLLBAR_WIDTH}px; margin: {SCROLLBAR_MARGIN}px; }}
            QScrollBar::handle:vertical {{ background: {rgba(c.border)}; border-radius: 3px; min-height: 24px; }}
            QScrollBar::handle:vertical:hover {{ background: {rgba(c.muted)}; }}
            QScrollBar::add-line, QScrollBar::sub-line, QScrollBar::add-page, QScrollBar::sub-page {{
                background: none; height: 0; }}
            QMenu {{ background: {rgba(c.window)}; border: 1px solid {rgba(c.border)}; padding: 4px; border-radius: 8px; }}
            QMenu::item {{ padding: 5px 14px; border-radius: 6px; }}
            QMenu::item:selected {{ background: {rgba(c.selected)}; }}
        """)
        for lbl in (self.title, self.preview_other, self.empty):
            lbl.setStyleSheet(f"color: {rgba(c.muted)}; font-size: 9pt;")
        self.preview_name.setStyleSheet("font-weight: 600;")
        self.adjustSize()
        self.update()

    def _apply_grid_layout(self) -> None:
        """Cells and preview font of the current section: emojis, wide kaomoji or text symbols."""
        w = self.cfg.window
        text_family = QApplication.font().family()
        big = QFont(self.emoji_family if self.mode == EMOJI else text_family)
        big.setPixelSize(34 if self.mode == EMOJI else 30)
        self.preview_emoji.setFont(big)
        self.preview_emoji.setVisible(self.mode not in WIDE)
        if self.mode == EMOJI:
            self.grid.use_cells(self.emoji_family, round(w.emoji_size * 0.82), w.columns)
        elif self.mode == SYMBOLS:
            self.grid.use_cells(text_family, round(w.emoji_size * 0.66), w.columns)
        elif self.mode == KAOMOJI:
            self.grid.use_cells(text_family, max(13, round(w.emoji_size * 0.44)), max(2, w.columns // 3))
        else:  # texts can be long: fewer per row
            self.grid.use_cells(text_family, max(13, round(w.emoji_size * 0.42)), max(1, w.columns // 4))

    def set_mode(self, mode: str) -> None:
        """Switch between emojis, kaomoji, symbols and texts; the search text is kept."""
        self._finish_editing(False)
        for m, b in self.mode_buttons.items():
            b.setChecked(m == mode)
        if mode == self.mode:
            return
        self.mode = mode
        for m, bar in self.cat_bars.items():
            bar.setVisible(m == mode)
        if mode != EMOJI and self.view == RECENTS and not self._extra_items(self.st.recents_extra):
            self.view = 0  # nothing used yet: start on the first category, not on an empty list
        self.search.setPlaceholderText(_(PLACEHOLDERS[mode]))
        self._apply_grid_layout()
        self.refresh()
        if self.isVisible():
            self.grid.fade_in()

    def paintEvent(self, event: QPaintEvent) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        card = self.rect().adjusted(SHADOW, SHADOW, -SHADOW, -SHADOW)
        p.drawPixmap(0, 0, shadow_pixmap(card.width(), card.height(), SHADOW, RADIUS,
                                         120 if self.colors.dark else 70, self.devicePixelRatioF()))
        p.setPen(self.colors.border)
        p.setBrush(self.colors.window)
        p.drawRoundedRect(card.adjusted(0, 0, -1, -1), RADIUS, RADIUS)

    def _card_rect(self) -> QRect:
        return self.rect().adjusted(SHADOW, SHADOW, -SHADOW, -SHADOW)

    def _apply_blur(self) -> None:
        handle = self.windowHandle()
        if handle is not None and self.cfg.window.blur:
            kwindoweffects.set_blur(handle, True, rounded_region(self._card_rect(), RADIUS))

    # -- showing / hiding -------------------------------------------------------

    def present(self) -> None:
        log("present")
        self._committing = False
        self._pending = None
        self._enter_down = False
        self.sticky = not self.cfg.general.close_on_select
        self.passive = False
        self._set_caption("")
        self._finish_editing(False)
        self.set_mode(EMOJI)
        self.search.blockSignals(True)
        self.search.clear()
        self.search.blockSignals(False)
        view = self.cfg.general.open_view
        if view == "last_category":
            self.view = self.st.last_category if 0 <= self.st.last_category < len(self.db.groups) else RECENTS
        else:
            self.view = view
        self.refresh()
        if SELF_PLACED:
            self._place()
        if ms(140) > 0:
            effect = QGraphicsOpacityEffect(self)
            effect.setOpacity(0.0)
            self.setGraphicsEffect(effect)
            self._anim = QPropertyAnimation(effect, b"opacity", self)
            self._anim.setDuration(ms(140))
            self._anim.setStartValue(0.0)
            self._anim.setEndValue(1.0)
            self._anim.setEasingCurve(QEasingCurve.Type.OutCubic)
            self._anim.finished.connect(lambda: self.setGraphicsEffect(None))
        self.show()
        self.raise_()
        if not self.capture_mode:
            self.activateWindow()
        self.search.setFocus()
        self._apply_blur()
        if self._anim:
            self._anim.start()
            self._anim = None
        # The compositor sends the clipboard offer shortly after we get the focus.
        QTimer.singleShot(150, self.shown.emit)

    def _place(self) -> None:
        """Windows and X11: flags and position are ours to set (on Plasma the KWin script does it)."""
        flags = Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint
        if not self.cfg.window.show_in_taskbar:
            flags |= Qt.WindowType.Tool
        if self.capture_mode:
            flags |= Qt.WindowType.WindowDoesNotAcceptFocus  # WS_EX_NOACTIVATE, like the on-screen keyboard
        if self.windowFlags() != flags:
            self.setWindowFlags(flags)
        self.adjustSize()
        pos, _screen = placement.position((self.width(), self.height()), SHADOW, self.cfg.window.position,
                                          self.cfg.window.pinned, self.st.pinned_pos)
        self._placing = True
        self.move(pos)
        self._placing = False

    def moveEvent(self, event) -> None:
        super().moveEvent(event)
        if SELF_PLACED and self.isVisible() and not self._placing:
            self._moved_timer.start()  # dragged: remember where, once it stops

    def _report_move(self) -> None:
        where = placement.relative(self.frameGeometry())
        if where:
            self.moved.emit(where[0], str(where[1][0]), str(where[1][1]))

    def hideEvent(self, event) -> None:
        if SELF_PLACED:
            self._report_move()
        super().hideEvent(event)
        self.search.set_captured(False)
        self.hidden.emit()

    def dismiss(self) -> None:
        """Close without inserting."""
        self._pending = None
        if self.isVisible():
            self.hide()

    def _set_caption(self, command: str) -> None:
        """The title carries placement and commands for the KWin script."""
        w = self.cfg.window
        pins = ";".join(f"{screen}={x},{y}" for screen, (x, y) in self.st.pinned_pos.items())
        if command:
            self._seq += 1
        if not KWIN:
            self.setWindowTitle(PICKER_CAPTION)  # only the KWin script reads the rest
            return
        focus = "nofocus" if self.passive or self.capture_mode else "focus"
        self.setWindowTitle(f"{PICKER_CAPTION}|{w.position}|{int(w.pinned)}|{pins}|{int(w.show_in_taskbar)}|"
                            f"{focus}|{self._seq}:{command}")

    def set_passive(self, passive: bool) -> None:
        """Passive: KWin refuses to focus the picker (window rule on the title), so clicks on
        emojis go straight into the chat that keeps the keyboard, like an on-screen keyboard."""
        if passive:  # an emoji still waiting for Enter to be released was meant for the window we just left
            self._pending = None
            self.committed()
        if passive != self.passive:
            self.passive = passive
            self._set_caption("")

    def focus_target(self) -> None:
        """Give the keyboard back to the chat window while staying open (KWin does it)."""
        self._set_caption("target")

    def focus_self(self) -> None:
        """Take the keyboard back from the chat (KWin does it) so the next emoji can be typed."""
        if self.passive:
            self.set_passive(False)  # KWin re-evaluates the rule on the title change first
            QTimer.singleShot(30, lambda: self._set_caption("self"))
        else:
            self._set_caption("self")

    def committed(self) -> None:
        self._committing = False

    def changeEvent(self, event: QEvent) -> None:
        if event.type() == QEvent.Type.ActivationChange and not self.isActiveWindow() and self.isVisible():
            if not self._committing and not self.sticky and QApplication.activePopupWidget() is None:
                QTimer.singleShot(0, self._dismiss_if_inactive)
        super().changeEvent(event)

    def _dismiss_if_inactive(self) -> None:
        if self.isVisible() and not self.isActiveWindow() and not self._committing and not self.sticky:
            self.dismiss()

    # -- views and search -------------------------------------------------------

    def _tone(self, e: Emoji) -> str:
        preferred = self.st.tone_pref.get(e.char)  # chosen with Space for this emoji
        if preferred and preferred in self.supported:
            return preferred
        text = e.with_tone(self.cfg.general.skin_tone)
        return text if text in self.supported else e.char

    def _resolve(self, chars: list[str]) -> list[tuple[Emoji | None, str]]:
        out = []
        seen: set[str] = set()
        for ch in chars:
            if ch in self._extra_texts and self.db.find(ch) is None:
                continue  # a kaomoji, symbol or saved text among the favorites
            e = self.db.find(ch)
            if e is not None and (ch in self.supported or e.char in self.supported):
                text = ch if ch in self.supported else e.char
                if text.replace("\ufe0f", "") not in seen:  # "❤" and "❤️" are the same emoji
                    seen.add(text.replace("\ufe0f", ""))
                    out.append((e, text))
        return out

    def _extra_items(self, texts: list[str]) -> list[tuple[Emoji | None, str]]:
        """Kaomoji or symbols of the current section among `texts`, in that order."""
        section = self.sections.get(self.mode)
        return [(self._extra_by_text[t], t) for t in texts if section and t in section.texts]

    def _section_index(self, mode: str) -> SearchIndex:
        langs = tuple(self.cfg.general.languages)
        if langs != self._extra_langs:
            self._extra_index.clear()
            self._extra_langs = langs
            self._load_texts()
        index = self._extra_index.get(mode)
        if index is None:
            index = self._extra_index[mode] = SearchIndex(self.sections[mode].items, list(langs), self.st.custom_words)
        return index

    def show_view(self, view: object) -> None:
        self._finish_editing(False)
        self.view = view
        if isinstance(view, int) and self.mode == EMOJI:
            self.st.last_category = view
        if self.search.text():
            self.search.clear()  # triggers refresh
        else:
            self.refresh()
        if self.isVisible():
            self.grid.fade_in()

    def refresh(self) -> None:
        if self._editing():
            return  # the search box holds the words or text being edited
        self.tone_popup.hide()
        query = self.search.text()
        if query:
            log("search", query)
        langs = self.cfg.general.languages
        empty_msg = ""
        if self.mode != EMOJI:
            items, checked, empty_msg = self._extra_view(query)
        elif query.strip():
            boost: dict = {}
            for ch, n in self.st.scores().items():  # tone variants add up on their base emoji
                if (e := self.db.find(ch)) is not None:
                    boost[e] = boost.get(e, 0.0) + n
            results = [e for e in self.index.search(query, boost=boost, limit=600) if e.char in self.supported]
            items = [(e, self._tone(e)) for e in results]
            self.title.setText((_("1 resultado") if len(items) == 1 else _("{n} resultados")).format(n=len(items)))
            empty_msg = _("Sin resultados para «{query}»").format(query=query.strip())
            if not items:
                elsewhere = [_(self.sections[m].title) for m in (KAOMOJI, SYMBOLS) if self._section_index(m).search(query, limit=1)]
                if elsewhere:
                    empty_msg += "\n" + _("Hay resultados en {sections} (Ctrl+Tab)").format(sections=" · ".join(elsewhere))
            checked = None
        elif self.view == RECENTS:
            items = self._resolve(self.st.recents)
            self.title.setText(_("Recientes"))
            empty_msg = _("Los emojis que uses aparecerán aquí.")
            checked = RECENTS
        elif self.view == FAVORITES:
            items = self._resolve(self.st.favorites)
            self.title.setText(_("Favoritos"))
            empty_msg = _("Aún no tienes favoritos.") + "\n" + _("Ctrl+D o clic derecho sobre un emoji para añadirlo.")
            checked = FAVORITES
        else:
            gi = int(self.view) if isinstance(self.view, int) else 0
            items = [(e, self._tone(e)) for e in self.db.emojis if e.group == gi and e.char in self.supported]
            self.title.setText(self.db.groups[gi].name([i18n.current(), *langs]).capitalize())
            checked = gi
        for view, btn in self.cat_buttons.items():
            btn.setChecked(view == checked)
        self.grid.model_.locales = langs
        self.grid.set_items(items, 0)
        self.empty.setText(empty_msg)
        self.empty.setVisible(not items and bool(empty_msg))
        self._update_preview()

    def _extra_view(self, query: str) -> tuple[list[tuple[Emoji | None, str]], object, str]:
        """Items, checked category and empty-list message of the kaomoji / symbols section."""
        section = self.sections[self.mode]
        if query.strip():
            scores = self.st.scores()
            boost = {e: scores[t] for t in scores if (e := self._extra_by_text.get(t)) is not None}
            items: list[tuple[Emoji | None, str]] = [
                (e, e.char) for e in self._section_index(self.mode).search(query, boost=boost, limit=600)]
            self.title.setText((_("1 resultado") if len(items) == 1 else _("{n} resultados")).format(n=len(items)))
            return items, None, _("Sin resultados para «{query}»").format(query=query.strip())
        if self.view == RECENTS:
            self.title.setText(_("Recientes"))
            return self._extra_items(self.st.recents_extra), RECENTS, _("Lo que uses aparecerá aquí.")
        if self.view == FAVORITES:
            self.title.setText(_("Favoritos"))
            return (self._extra_items(self.st.favorites), FAVORITES,
                    _("Aún no tienes favoritos.") + "\n" + _("Ctrl+D o clic derecho sobre un emoji para añadirlo."))
        gi = int(self.view) if isinstance(self.view, int) else 0
        self.title.setText(_(section.groups[gi].title))
        empty = ""
        if self.mode == TEXTS:
            empty = (_("Guarda aquí lo que escribes a menudo: firmas, respuestas, tus propios kaomoji…") + "\n"
                     + _("Pulsa ＋ o Ctrl+N para añadir uno."))
        return [(e, e.char) for e in section.items if e.group == gi], gi, empty

    def _update_preview(self) -> None:
        if self._editing():
            return  # shows how to edit the words or text instead
        item = self.grid.model_.item(self.grid.current_row())
        langs = self.cfg.general.languages
        if not item or item[0] is None:
            self.preview_emoji.setText("")
            self.preview_name.setText("")
            self.preview_other.setText("")
            return
        e, text = item
        primary = e.name(langs)
        fav = "  ★" if text in self.st.favorites or e.char in self.st.favorites else ""
        self.preview_name.setText((primary if self.mode == TEXTS else primary.capitalize()) + fav)
        others = []
        if self.mode == KAOMOJI:
            others.append(text)  # the cell may be too narrow for all of it
        elif self.mode == TEXTS:
            pass  # the name is the text itself
        else:
            self.preview_emoji.setText(text)
        for loc in langs[1:] if self.mode != TEXTS else ():
            n = e.names.get(loc)
            if n and n != primary and n not in others:
                others.append(n)
        if e.shortcodes:
            others.append(f":{e.shortcodes[0]}:")
        if self.mode == SYMBOLS:
            others.append(extras.codepoints(text))
        words = self.st.custom_words.get(e.char)
        if words:
            others.append("✎ " + ", ".join(words))
        self.preview_other.setText(" · ".join(others))
        self.preview_name.setToolTip(primary)
        self.preview_other.setToolTip(" · ".join(others))

    # -- the user's own words for an emoji (Ctrl+T) ------------------------------

    def start_tagging(self, row: int | None = None) -> None:
        """Edit the words that find the selected item: typed in the search box, comma separated."""
        item = self.grid.model_.item(self.grid.current_row() if row is None else row)
        if not item or item[0] is None:
            return
        e, text = item
        self.tone_popup.hide()
        self._tagging = (e, text, self.search.text())
        self.search.blockSignals(True)
        self.search.setText(", ".join(self.st.custom_words.get(e.char, [])))
        self.search.blockSignals(False)
        self.search.setPlaceholderText(_("Palabras separadas por comas"))
        if self.mode not in WIDE:
            self.preview_emoji.setText(text)
        self.preview_name.setText(_("Palabras propias para {emoji}").format(emoji=text))
        self.preview_other.setText(_("Enter guarda · Esc cancela · vacío las borra"))
        self.title.setText(_("Palabras propias"))

    def _finish_tagging(self, save: bool) -> None:
        if self._tagging is None:
            return
        (e, text, query), self._tagging = self._tagging, None
        if save:
            words = list(dict.fromkeys(w.strip() for w in self.search.text().split(",") if w.strip()))
            if words:
                self.st.custom_words[e.char] = words
            else:
                self.st.custom_words.pop(e.char, None)
            log("custom words", text, words)
            self.index.set_custom(self.st.custom_words)
            self._extra_index.clear()
            self.state_changed.emit()
        self.search.setPlaceholderText(_(PLACEHOLDERS[self.mode]))
        self.search.blockSignals(True)
        self.search.setText(query)
        self.search.blockSignals(False)
        self.refresh()
        for row in range(self.grid.model_.rowCount()):
            if self.grid.model_.item(row)[1] == text:  # type: ignore[index]
                self.grid.select(row)
                break


    def _editing(self) -> bool:
        return self._tagging is not None or self._writing is not None

    def _finish_editing(self, save: bool) -> None:
        self._finish_tagging(save)
        self._finish_writing(save)

    # -- the user's own saved texts (Textos tab, Ctrl+N) ---------------------------

    def _load_texts(self) -> None:
        """(Re)build the Textos section from state; each text is found by its own words."""
        langs = list(dict.fromkeys([*self.cfg.general.languages, "en"]))
        items = [Emoji(t, 0, 0.0, i, {loc: t for loc in langs}, {}, emoticons=[t]) for i, t in enumerate(self.st.texts)]
        self.sections[TEXTS] = Section(TEXTS, N_("Textos"), [TEXTS_GROUP], items, set(self.st.texts))
        self._extra_index.pop(TEXTS, None)
        self._extra_texts = set().union(*(sec.texts for sec in self.sections.values()))
        self._extra_by_text = {e.char: e for sec in self.sections.values() for e in sec.items}

    def start_writing(self, index: int = -1) -> None:
        """Type a new text (index -1) or edit a saved one in the search box; Enter saves it."""
        self._finish_editing(False)
        if self.mode != TEXTS:
            self.set_mode(TEXTS)
        self.tone_popup.hide()
        current = self.st.texts[index] if 0 <= index < len(self.st.texts) else ""
        self._writing = (index if current else -1, self.search.text())
        self.search.blockSignals(True)
        self.search.setText(current)
        self.search.blockSignals(False)
        self.search.setPlaceholderText(_("Escribe el texto que quieres guardar"))
        self.preview_name.setText(_("Editar texto") if current else _("Nuevo texto"))
        self.preview_other.setText(_("Enter guarda · Esc cancela") + (" · " + _("vacío lo borra") if current else ""))
        self.title.setText(_("Mis textos"))

    def _finish_writing(self, save: bool) -> None:
        if self._writing is None:
            return
        (index, query), self._writing = self._writing, None
        text = self.search.text().strip()
        saved = ""
        if save:
            old = self.st.texts[index] if 0 <= index < len(self.st.texts) else ""
            if not text and old:
                self.remove_text(old, refresh=False)
            elif text and text != old and text not in self.st.texts:
                if old:
                    self.st.texts[index] = text
                    self._rename_text(old, text)
                else:
                    self.st.texts.append(text)
                saved = text
                log("saved text")
            self._load_texts()
            self.state_changed.emit()
        self.search.setPlaceholderText(_(PLACEHOLDERS[self.mode]))
        self.search.blockSignals(True)
        self.search.setText(query)
        self.search.blockSignals(False)
        if saved and not query:
            self.view = 0
        self.refresh()
        for row in range(self.grid.model_.rowCount()):
            if self.grid.model_.item(row)[1] == saved:  # type: ignore[index]
                self.grid.select(row)
                break

    def _rename_text(self, old: str, new: str) -> None:
        """An edited text keeps its place among favorites and recents, its uses and its words."""
        for lst in (self.st.favorites, self.st.recents_extra):
            if old in lst:
                lst[lst.index(old)] = new
        if old in self.st.usage:
            self.st.usage[new] = self.st.usage.pop(old)
        if old in self.st.custom_words:
            self.st.custom_words[new] = self.st.custom_words.pop(old)
            self.index.set_custom(self.st.custom_words)

    def remove_text(self, text: str, refresh: bool = True) -> None:
        if text not in self.st.texts:
            return
        self.st.texts.remove(text)
        for lst in (self.st.favorites, self.st.recents_extra):
            if text in lst:
                lst.remove(text)
        self.st.usage.pop(text, None)
        self.st.custom_words.pop(text, None)
        self._load_texts()
        self.state_changed.emit()
        if refresh:
            row = self.grid.current_row()
            self.refresh()
            self.grid.select(min(row, self.grid.model_.rowCount() - 1))

    # -- actions ----------------------------------------------------------------

    def selected_text(self) -> str | None:
        item = self.grid.model_.item(self.grid.current_row())
        return item[1] if item else None

    def hovered_text(self) -> str | None:
        """The item under the mouse pointer, if it is over the grid."""
        vp = self.grid.viewport()
        if not vp.underMouse():
            return None
        index = self.grid.indexAt(vp.mapFromGlobal(QCursor.pos()))
        item = self.grid.model_.item(index.row()) if index.isValid() else None
        return item[1] if item else None

    def copy_text(self, text: str | None = None) -> None:
        """Ctrl+C: copies the item under the mouse (or the selected one) and says so in the title row."""
        text = text or self.hovered_text() or self.selected_text()
        if not text:
            return
        self.copy.emit(text)
        before, note = self.title.text(), _("Copiado al portapapeles")
        self.title.setText(note)
        QTimer.singleShot(1400, lambda: self.title.text() == note and self.title.setText(before))

    def set_pinned(self, pinned: bool) -> None:
        self.cfg.window.pinned = pinned
        self.pin_btn.setChecked(pinned)
        self.config_changed.emit()

    def _position_menu(self, pos) -> None:
        menu = QMenu(self)
        labels = {"tray": _("Sobre la bandeja del sistema"), "center": _("Centrada"), "cursor": _("Encima del ratón")}
        for mode, label in labels.items():
            act = menu.addAction(label, lambda m=mode: self._set_position(m))
            act.setCheckable(True)
            act.setChecked(not self.cfg.window.pinned and self.cfg.window.position == mode)
        menu.addSeparator()
        act = menu.addAction(_("Fijada donde la dejes"), lambda: self.set_pinned(not self.cfg.window.pinned))
        act.setCheckable(True)
        act.setChecked(self.cfg.window.pinned)
        menu.exec(self.pin_btn.mapToGlobal(pos))

    def _set_position(self, mode: str) -> None:
        self.cfg.window.position = mode
        self.set_pinned(False)

    def set_tone(self, tone: int) -> None:
        self.cfg.general.skin_tone = tone
        self.tone_btn.setText(TONE_SWATCHES[tone])
        self.config_changed.emit()
        self.refresh()

    def toggle_favorite(self, text: str | None = None) -> None:
        text = text or self.selected_text()
        if not text:
            return
        self.st.toggle_favorite(text)
        self.grid.delegate.favorites = set(self.st.favorites)
        self.state_changed.emit()
        row = self.grid.current_row()
        if self.view == FAVORITES and not self.search.text():
            self.refresh()
            self.grid.select(min(row, self.grid.model_.rowCount() - 1))
        else:
            self.grid.viewport().update()
            self._update_preview()

    def _choose(self, modifiers: Qt.KeyboardModifier, from_key: bool, text: str | None = None) -> None:
        log("choose", "key" if from_key else "click")
        text = text or self.selected_text()
        if not text:
            return
        close = self.cfg.general.close_on_select
        if modifiers & Qt.KeyboardModifier.ShiftModifier and self.cfg.general.shift_inverts:
            close = not close
        if not close:
            self.sticky = True
        self._committing = True
        self._pending = (text, close)
        if from_key:
            return  # committed on key release (see eventFilter)
        self._flush_pending()

    def _flush_pending(self, force: bool = False) -> None:
        """Commit once Enter and the modifiers are released, so a held Enter never reaches
        the chat window and the modifiers don't mix with the simulated paste."""
        if self._pending is None:
            return
        # Only Enter matters: a held Shift is harmless (Ctrl+Shift+V also pastes).
        if self._enter_down and not force:
            if not self._release_timer.isActive():
                self._release_timer.start()
            return
        (text, close), self._pending = self._pending, None
        self._release_timer.stop()
        log("commit", text, "close" if close else "stay")
        self.insert.emit(text, close)

    def _clicked(self, row: int, modifiers: Qt.KeyboardModifier) -> None:
        if self._editing():
            self._finish_editing(False)
            return
        if self.tone_popup.isVisible():
            self.tone_popup.hide()
            return
        self._choose(modifiers, from_key=False)

    def _context_menu(self, row: int, pos) -> None:
        item = self.grid.model_.item(row)
        if not item:
            return
        self.grid.select(row)
        e, text = item
        menu = QMenu(self)
        fav = text in self.st.favorites
        menu.addAction(_("Quitar de favoritos") if fav else _("Añadir a favoritos"), lambda: self.toggle_favorite(text))
        menu.addAction(_("Insertar"), lambda: self._choose(Qt.KeyboardModifier.NoModifier, False))
        menu.addAction(_("Copiar (Ctrl+C)"), lambda: self.copy_text(text))
        if e is not None:
            menu.addAction(_("Copiar nombre"), lambda: self.copy_text(e.name(self.cfg.general.languages)))
            if self.mode != TEXTS:
                menu.addAction(_("Palabras propias… (Ctrl+T)"), lambda: self.start_tagging(row))
            if self.mode == EMOJI and len(self._tone_variants(e)) > 1:
                menu.addAction(_("Tono de piel… (Espacio)"), self._show_tones)
        if self.mode == TEXTS and text in self.st.texts:
            menu.addSeparator()
            menu.addAction(_("Editar texto…"), lambda: self.start_writing(self.st.texts.index(text)))
            menu.addAction(_("Quitar texto"), lambda: self.remove_text(text))
        recents = self.st.recents if self.mode == EMOJI else self.st.recents_extra
        if self.view == RECENTS and not self.search.text() and text in recents:
            menu.addAction(_("Quitar de recientes"), lambda: (recents.remove(text), self.state_changed.emit(),
                                                           self.refresh()))
        menu.exec(pos)

    def _cycle_mode(self, step: int) -> None:
        self.set_mode(MODES[(MODES.index(self.mode) + step) % len(MODES)])

    def _cycle_view(self, step: int) -> None:
        views = list(self.cat_buttons)
        current = self.view if not self.search.text() else RECENTS
        i = views.index(current) if current in views else 0
        self.show_view(views[(i + step) % len(views)])

    # -- keyboard ---------------------------------------------------------------

    def eventFilter(self, obj: QObject, event: QEvent) -> bool:
        if obj is self.search and event.type() == QEvent.Type.MouseButtonPress and self.passive:
            self.want_keyboard.emit()  # clicking the search box asks for the keyboard again
        if obj is self.search and event.type() == QEvent.Type.KeyPress:
            return self._key_press(event)  # type: ignore[arg-type]
        if obj is self.search and event.type() == QEvent.Type.KeyRelease:
            ev: QKeyEvent = event  # type: ignore[assignment]
            if ev.isAutoRepeat():
                return False
            if ev.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
                self._enter_down = False
                self._flush_pending()  # now, so a replayed second Enter right behind it is not dropped
            elif self._pending is not None:
                QTimer.singleShot(0, self._flush_pending)
            return False
        return super().eventFilter(obj, event)

    def keyReleaseEvent(self, event: QKeyEvent) -> None:
        if not event.isAutoRepeat() and event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self._enter_down = False
        if self._pending is not None:
            QTimer.singleShot(0, self._flush_pending)
        super().keyReleaseEvent(event)

    def _key_press(self, ev: QKeyEvent) -> bool:
        key, mods = ev.key(), ev.modifiers()
        ctrl = bool(mods & Qt.KeyboardModifier.ControlModifier)
        if self.tone_popup.isVisible():
            return self.tone_popup.handle_key(ev)
        if self._editing():
            if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
                if not ev.isAutoRepeat():
                    self._finish_editing(True)
                return True
            if key == Qt.Key.Key_Escape:
                self._finish_editing(False)
                return True
            # Up/Down/Tab would leave the item being edited; the rest is typing in the box.
            return key in (Qt.Key.Key_Up, Qt.Key.Key_Down, Qt.Key.Key_PageUp, Qt.Key.Key_PageDown,
                           Qt.Key.Key_Tab, Qt.Key.Key_Backtab)
        if ctrl and key in (Qt.Key.Key_Tab, Qt.Key.Key_Backtab):
            self._cycle_mode(-1 if key == Qt.Key.Key_Backtab or mods & Qt.KeyboardModifier.ShiftModifier else 1)
            return True
        if key in (Qt.Key.Key_Left, Qt.Key.Key_Right) and mods & Qt.KeyboardModifier.ShiftModifier:
            self._cycle_view(-1 if key == Qt.Key.Key_Left else 1)
            return True
        if key in NAV_KEYS:
            self.grid.move(key)
            return True
        if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            if not ev.isAutoRepeat() and self._pending is None:
                if self.capture_mode:
                    self._choose(mods, from_key=False)  # the chat can't see our keys: insert right away
                else:
                    self._enter_down = True
                    self._choose(mods, from_key=True)
            return True
        if key == Qt.Key.Key_Space and not self.search.text() and self.mode == EMOJI:
            self._show_tones()
            return True
        if key == Qt.Key.Key_Escape:
            if self.search.text():
                self.search.clear()
            else:
                self.dismiss()
            return True
        if key == Qt.Key.Key_Tab:
            self._cycle_view(1)
            return True
        if key == Qt.Key.Key_Backtab:
            self._cycle_view(-1)
            return True
        if ctrl and key == Qt.Key.Key_D:
            self.toggle_favorite()
            return True
        if ctrl and key == Qt.Key.Key_C and not self.search.hasSelectedText():
            self.copy_text()
            return True
        if ctrl and key == Qt.Key.Key_T:
            if self.mode != TEXTS:
                self.start_tagging()
            return True
        if ctrl and key == Qt.Key.Key_N:
            self.start_writing()
            return True
        if ctrl and key == Qt.Key.Key_Comma:
            self.open_settings.emit()
            return True
        if ctrl and Qt.Key.Key_0 <= key <= Qt.Key.Key_5:
            self.set_tone(key - Qt.Key.Key_0)
            return True
        return False

    # -- skin tone chooser (Space) ----------------------------------------------

    def _show_tones(self) -> None:
        item = self.grid.model_.item(self.grid.current_row())
        log("tones for", item[1] if item else None)
        if not item or item[0] is None or not item[0].tones:
            return
        e = item[0]
        variants = self._tone_variants(e)
        if len(variants) < 2:
            return
        rect = self.grid.visualRect(self.grid.currentIndex())
        anchor = self.grid.viewport().mapTo(self, rect.bottomLeft())
        log("tone popup", variants, "at", anchor)
        self.tone_popup.open(e, variants, item[1], anchor)

    def _tone_variants(self, e: Emoji) -> list[str]:
        variants = [e.char] + [ch for tone, ch in e.tones.items() if isinstance(tone, int) or len(set(tone)) == 1]
        return [v for v in dict.fromkeys(variants) if v in self.supported]

    def _tone_chosen(self, e: Emoji, variant: str, modifiers: Qt.KeyboardModifier, enter: bool) -> None:
        self.st.tone_pref[e.char] = variant
        self.state_changed.emit()
        row = self.grid.current_row()
        self.refresh()
        self.grid.select(row)
        from_key = enter and not self.capture_mode
        if from_key:
            self._enter_down = True  # commit when Enter is released, like a normal Enter
        self._choose(modifiers, from_key=from_key, text=variant)

    # -- moving the frameless window -------------------------------------------

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton and self.windowHandle():
            self.windowHandle().startSystemMove()
            return
        super().mousePressEvent(event)

