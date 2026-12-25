"""Welcome window: shown the first time Emojify starts, and again from the tray menu, Settings → About or
`emojify --welcome`.

It sets the few things people care about on day one, each with a visible effect: the shortcut (with a
field to try it for real: the global shortcut opens the picker and the chosen emoji lands in the
field), skin tone, theme, size, closing after a pick and starting with the session. It says what
Emojify can do on the desktop it found. Every choice is saved at once; closing the window is all it
takes. Fits 1366×768 with room for a panel.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Callable

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QCloseEvent, QColor, QFont, QKeyEvent, QKeySequence, QPaintEvent
from PySide6.QtWidgets import (QButtonGroup, QComboBox, QFrame, QGridLayout, QHBoxLayout, QKeySequenceEdit, QLabel,
                               QLineEdit, QPushButton, QScrollArea, QVBoxLayout, QWidget)

from .. import desktop, i18n
from ..desktop import WINDOWS
from ..i18n import N_, _
from . import icons, theme
from .chrome import SHADOW, CardMixin, Switch, TitleBar, lift, rgba, stylesheet
from .effects import fade_in, see_through
from .picker import TONE_NAMES

if TYPE_CHECKING:
    from ..app import EmojifyApp

THEMES = [("auto", N_("Automático")), ("system", N_("Sistema")), ("light", N_("Claro")), ("dark", N_("Oscuro"))]
SIZES = [(24, N_("Compacto")), (32, N_("Normal")), (40, N_("Grande"))]
WAVE = "\U0001F44B"  # waving hand, shown in each skin tone
PREVIEW = "\U0001F600 \U0001F389 \u2764\ufe0f \U0001F44D \U0001F525"
WIDTH = 780  # card width; with the shadow it stays well inside 1366 px
DANGER = QColor("#e5484d")


def key_names(sequence: str) -> list[str]:
    """"Meta+." → ["Super", "."] (["Win", "."] on Windows), for drawing one keycap per key."""
    text = QKeySequence(sequence).toString(QKeySequence.SequenceFormat.NativeText)
    if not text:
        return []
    meta = "Win" if WINDOWS else "Super"
    parts = text[:-2].split("+") + ["+"] if text.endswith("++") else text.split("+")
    return [meta if p == "Meta" else p for p in parts if p]


class Segmented(QWidget):
    """A row of mutually exclusive buttons (theme, size)."""

    def __init__(self, options: list[tuple[object, str]], current: object, changed: Callable[[object], None],
                 name: str) -> None:
        super().__init__()
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        self.group = QButtonGroup(self)
        for i, (value, label) in enumerate(options):
            b = QPushButton(_(label))
            b.setObjectName("segment")
            b.setCheckable(True)
            b.setChecked(value == current)
            b.setProperty("pos", "first" if i == 0 else "last" if i == len(options) - 1 else "mid")
            b.setAccessibleName(f"{name}: {_(label)}")
            b.clicked.connect(lambda _c=False, v=value: changed(v))
            self.group.addButton(b)
            lay.addWidget(b)
        lay.addStretch(1)


class WelcomeWindow(CardMixin, QWidget):
    def __init__(self, app: "EmojifyApp") -> None:
        super().__init__(None)
        self.app = app
        self.desk = desktop.current()
        self._init_card()
        self.setWindowIcon(app.icon)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self._body: QWidget | None = None
        self._tried = False  # the shortcut opened the picker while this window was in front
        self.outer = QVBoxLayout(self)
        self.outer.setContentsMargins(SHADOW + 6, SHADOW + 8, SHADOW + 6, SHADOW + 6)
        self.build()

    # -- layout -----------------------------------------------------------------------

    def build(self, scrolled: bool = False) -> None:
        """(Re)build in the current language and theme. `scrolled` is for screens too short for it all."""
        cfg = self.app.cfg
        self.colors = theme.colors(cfg.window.theme, see_through(cfg.window.blur))
        self.setWindowTitle(_("Bienvenida a Emojify"))
        if self._body is not None:
            self.outer.removeWidget(self._body)
            self._body.hide()
            self._body.deleteLater()
        body = self._body = QWidget(self)
        lay = QVBoxLayout(body)
        lay.setContentsMargins(8, 0, 8, 8)  # room for the cards' shadow
        lay.setSpacing(8)
        bar = TitleBar(_("Bienvenida a Emojify"), self.app.icon, body, self.colors, minimize=True)
        bar.close_clicked.connect(self.close)
        lay.addWidget(bar)
        lay.addLayout(self._header())

        columns = QHBoxLayout()
        columns.setSpacing(16)
        left, right = QVBoxLayout(), QVBoxLayout()
        left.setSpacing(4)
        right.setSpacing(4)
        left.addWidget(self._section(_("Tu atajo")))
        left.addWidget(lift(self._shortcut_card(), self.colors))
        left.addWidget(self._section(_("Al usarlo")))
        left.addWidget(lift(self._behavior_card(), self.colors))
        left.addStretch(1)
        right.addWidget(self._section(_("Aspecto")))
        right.addWidget(lift(self._look_card(), self.colors))
        right.addStretch(1)
        columns.addLayout(left, 1)
        columns.addLayout(right, 1)
        if scrolled:
            inner = QWidget()
            columns.setContentsMargins(0, 0, 10, 10)  # room for the cards' shadows
            inner.setLayout(columns)
            scroll = QScrollArea(body)
            scroll.setWidgetResizable(True)
            scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
            scroll.setWidget(inner)
            lay.addWidget(scroll, 1)
        else:
            lay.addLayout(columns)

        lay.addSpacing(4)
        buttons = QHBoxLayout()
        more = QPushButton(_("Más ajustes…"), body)
        more.setObjectName("flat")
        more.clicked.connect(self._more)
        buttons.addWidget(more)
        buttons.addStretch(1)
        go = QPushButton(_("Empezar"), body)
        go.setObjectName("primary")
        go.setDefault(True)
        go.clicked.connect(self.close)
        buttons.addWidget(go)
        lay.addLayout(buttons)

        self.outer.addWidget(body)
        self.setStyleSheet(stylesheet(self.colors) + self._extra_style())
        area = self.screen().availableGeometry()
        self.setFixedWidth(min(WIDTH + 2 * SHADOW, area.width()))
        self._refresh_shortcut()
        self.adjustSize()
        # Wrapped labels need more height at the final width than adjustSize() assumes.
        height = max(self.height(), self.outer.totalHeightForWidth(self.width()))
        if not scrolled and height > area.height():
            self.build(scrolled=True)
            return
        self.resize(self.width(), area.height() if scrolled else height)
        self.update()

    def _extra_style(self) -> str:
        c = self.colors
        return f"""
            QPushButton#segment {{ background: transparent; border: 1px solid {rgba(c.border)}; border-radius: 0;
                padding: 5px 14px; }}
            QPushButton#segment[pos="mid"], QPushButton#segment[pos="last"] {{ border-left: none; }}
            QPushButton#segment[pos="first"] {{ border-top-left-radius: 8px; border-bottom-left-radius: 8px; }}
            QPushButton#segment[pos="last"] {{ border-top-right-radius: 8px; border-bottom-right-radius: 8px; }}
            QPushButton#segment:hover {{ background: {rgba(c.hover)}; }}
            QPushButton#segment:checked {{ background: {rgba(c.selected)}; border-color: {rgba(c.accent)};
                border-left: 1px solid {rgba(c.accent)}; }}
            QPushButton#segment:focus {{ border: 1px solid {rgba(c.focus)}; }}
            QPushButton#swatch {{ background: transparent; border: 2px solid transparent; border-radius: 9px;
                padding: 0; }}
            QPushButton#swatch:hover {{ background: {rgba(c.hover)}; }}
            QPushButton#swatch:checked {{ background: {rgba(c.selected)}; border-color: {rgba(c.accent)}; }}
            QPushButton#swatch:focus {{ border-color: {rgba(c.focus)}; }}
            QLabel#bigcap {{ background: {rgba(c.hover)}; border: 1px solid {rgba(c.border)}; border-bottom-width: 3px;
                border-radius: 7px; padding: 0 12px; font-size: 13pt; font-weight: 600; }}
            QLabel#plus {{ color: {rgba(c.muted)}; font-size: 12pt; }}
            QLabel#warn {{ color: {rgba(self._warn_color())}; font-size: 9pt; }}
        """

    def _warn_color(self) -> QColor:
        return theme.mix(self.colors.text, DANGER, 0.7)

    def _header(self) -> QHBoxLayout:
        row = QHBoxLayout()
        row.setContentsMargins(2, 0, 2, 4)
        row.setSpacing(8)
        texts = QVBoxLayout()
        texts.setSpacing(2)
        hello = QLabel(_("Emojify está listo"))
        hello.setObjectName("pageTitle")
        texts.addWidget(hello)
        where = QLabel(_("Detectado: {desktop}.").format(desktop=self.desk.name) + " " + self._capability())
        where.setObjectName("muted")
        where.setWordWrap(True)
        texts.addWidget(where)
        row.addLayout(texts, 1)

        globe = QLabel()
        globe.setPixmap(icons.icon("language", self.colors.text, size=20, dpr=max(2.0, self.devicePixelRatioF()))
                        .pixmap(icons.icon_size(20)))
        globe.setToolTip("Language")
        lang = QComboBox()
        lang.addItem(_("Automático ({language})").format(language=i18n.UI_LANGUAGES[i18n.system_language()]), "")
        for code, name in i18n.UI_LANGUAGES.items():
            lang.addItem(name, code)
        lang.setCurrentIndex(max(0, lang.findData(self.app.cfg.general.ui_language)))
        lang.currentIndexChanged.connect(lambda _i: self._language(lang.currentData()))
        # The globe and the English word help whoever can't read the current language.
        lang.setAccessibleName(_("Idioma") + ("" if i18n.current() == "en" else " (Language)"))
        lang.setFixedHeight(32)
        lang.setMinimumWidth(210)
        row.addWidget(globe, 0, Qt.AlignmentFlag.AlignTop)
        row.addWidget(lang, 0, Qt.AlignmentFlag.AlignTop)
        return row

    def _capability(self) -> str:
        """One sentence on how the emoji reaches the chat on this desktop."""
        app = self.app
        if WINDOWS or app.capture_mode:
            return _("El emoji se escribe en la app donde estás, sin que pierda el foco.")
        if app.inserter.keyboard.available():
            return _("Eliges, el selector se cierra y el emoji se pega en la app donde estabas.")
        if hasattr(app.inserter.keyboard, "ensure"):
            return _("Eliges, el selector se cierra y el emoji se pega en la app donde estabas, con un permiso "
                     "de teclado que el sistema pide una vez.")
        return _("Aquí Emojify copia el emoji y te avisa: pégalo con Ctrl+V. Para que se pegue solo, "
                 "vuelve a ejecutar install.sh.")

    def _section(self, title: str) -> QLabel:
        label = QLabel(title)
        label.setObjectName("sectionTitle")
        return label

    def _card(self) -> tuple[QFrame, QVBoxLayout]:
        card = QFrame()
        card.setObjectName("card")
        lay = QVBoxLayout(card)
        lay.setContentsMargins(14, 12, 14, 12)
        lay.setSpacing(8)
        return card, lay

    # -- shortcut -----------------------------------------------------------------------

    def _shortcut_card(self) -> QFrame:
        card, lay = self._card()
        top_row = QWidget()
        top_row.setMinimumHeight(44)  # the keycaps are rebuilt when the shortcut changes
        top = QHBoxLayout(top_row)
        top.setContentsMargins(0, 0, 0, 0)
        top.setSpacing(6)
        self._caps = QHBoxLayout()
        self._caps.setSpacing(6)
        top.addLayout(self._caps)
        self._edit = QKeySequenceEdit()
        self._edit.setMaximumSequenceLength(1)
        self._edit.setVisible(False)
        self._edit.setAccessibleName(_("Nuevo atajo"))
        self._edit.editingFinished.connect(self._shortcut_edited)
        top.addWidget(self._edit, 1)
        top.addStretch(1)
        self._change = QPushButton(_("Cambiar"))
        self._change.setAccessibleName(_("Cambiar el atajo"))
        self._change.clicked.connect(self._start_edit)
        top.addWidget(self._change, 0, Qt.AlignmentFlag.AlignVCenter)
        lay.addWidget(top_row)

        status = QHBoxLayout()
        status.setSpacing(6)
        self._status_icon = QLabel()
        self._status = QLabel()
        self._status.setWordWrap(True)
        self._status.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        status.addWidget(self._status_icon, 0, Qt.AlignmentFlag.AlignTop)
        status.addWidget(self._status, 1)
        lay.addLayout(status)

        self._try = QLineEdit()
        self._try.setAccessibleName(_("Prueba el atajo"))
        self._try.setFixedHeight(36)
        big = self._try.font()
        big.setPointSizeF(big.pointSizeF() * 1.3)
        self._try.setFont(big)
        lay.addWidget(self._try)
        self._result = QLabel(_("Pruébalo aquí antes de usarlo en tus chats."))
        self._result.setObjectName("muted")
        self._result.setWordWrap(True)
        lay.addWidget(self._result)
        return card

    def _refresh_shortcut(self) -> None:
        seq = self.app.cfg.general.shortcut
        while self._caps.count():
            item = self._caps.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        names = key_names(seq)
        for i, name in enumerate(names):
            if i:
                plus = QLabel("+")
                plus.setObjectName("plus")
                self._caps.addWidget(plus, 0, Qt.AlignmentFlag.AlignVCenter)
            cap = QLabel(name)
            cap.setObjectName("bigcap")
            cap.setAlignment(Qt.AlignmentFlag.AlignCenter)
            cap.setMinimumWidth(40)
            cap.setFixedHeight(40)
            self._caps.addWidget(cap)
        if not names:
            none = QLabel(_("Sin atajo"))
            none.setObjectName("muted")
            self._caps.addWidget(none)
        ok, text = self._shortcut_state(seq)
        if not ok and not getattr(self, "_rechecked", False):
            # On a first start the desktop may still be saving the shortcut (GNOME's gsettings): look again.
            self._rechecked = True
            QTimer.singleShot(2000, self, self._refresh_shortcut)  # dropped if the window closes first
        self._status.setText(text)
        self._status.setObjectName("muted" if ok else "warn")
        self._status.style().unpolish(self._status)
        self._status.style().polish(self._status)
        color = self.colors.muted if ok else self._warn_color()
        self._status_icon.setPixmap(icons.icon("check" if ok else "warning", color, size=16,
                                               dpr=max(2.0, self.devicePixelRatioF())).pixmap(icons.icon_size(16)))
        self._try.setPlaceholderText(_("Pulsa {key} aquí y elige un emoji").format(key=" + ".join(names) or seq))

    def _shortcut_state(self, seq: str) -> tuple[bool, str]:
        """(works, what to tell) for the shortcut on this desktop."""
        desk = self.desk
        if WINDOWS:
            return True, _("Reemplaza al panel de emojis de Windows en cualquier app.")
        if not seq:
            return False, _("Sin atajo: abre Emojify desde el menú de aplicaciones o la bandeja.")
        if desk.conflict or desk.shortcut_kind == "manual":
            return False, desk.shortcut_help(seq)
        if desk.shortcut_kind == "compositor" and not getattr(desk, "shortcut_ok", True):
            return False, desk.shortcut_help(seq)
        if desk.shortcut_kind == "kwin":
            return True, _("Listo en cualquier app. Si otro programa lo usaba, se le quitó y se avisó.")
        return True, _("Listo en cualquier app.")

    def _start_edit(self) -> None:
        self._edit.setKeySequence(QKeySequence())
        self._edit.setVisible(True)
        self._change.setVisible(False)
        for i in range(self._caps.count()):
            w = self._caps.itemAt(i).widget()
            if w:
                w.setVisible(False)
        self._status.setText(_("Pulsa la nueva combinación…"))
        self._edit.setFocus()

    def _shortcut_edited(self) -> None:
        seq = self._edit.keySequence().toString(QKeySequence.SequenceFormat.PortableText)
        self._edit.setVisible(False)
        self._change.setVisible(True)
        if seq and seq != self.app.cfg.general.shortcut:
            self._set(lambda: setattr(self.app.cfg.general, "shortcut", seq))  # app.apply_config registers it
        self._refresh_shortcut()

    # -- trying the shortcut ---------------------------------------------------------------

    def shortcut_seen(self) -> None:
        """The app opened the picker while this window was in front: the shortcut works."""
        self._tried = True
        self._result.setText(_("El atajo funciona. Elige un emoji: aparecerá aquí."))

    def wants_insert(self) -> bool:
        return self._tried and self.isVisible()

    def receive(self, text: str) -> None:
        """The emoji chosen in the picker opened from here."""
        self._try.insert(text)
        self._result.setText(_("Funciona. Ya puedes usarlo en cualquier app."))
        QTimer.singleShot(0, self._try.setFocus)

    # -- behavior and look ------------------------------------------------------------------

    def _switch_row(self, lay: QVBoxLayout, title: str, on: bool, changed: Callable[[bool], None],
                    help_text: str = "") -> None:
        row = QHBoxLayout()
        texts = QVBoxLayout()
        texts.setSpacing(1)
        label = QLabel(title)
        label.setWordWrap(True)
        texts.addWidget(label)
        if help_text:
            hl = QLabel(help_text)
            hl.setObjectName("muted")
            hl.setWordWrap(True)
            texts.addWidget(hl)
        sw = Switch(self.colors, on)
        sw.setAccessibleName(title)
        sw.toggled.connect(changed)
        label.setBuddy(sw)
        row.addLayout(texts, 1)
        row.addWidget(sw, 0, Qt.AlignmentFlag.AlignVCenter)
        lay.addLayout(row)

    def _behavior_card(self) -> QFrame:
        cfg = self.app.cfg
        card, lay = self._card()
        self._switch_row(lay, _("Cerrar al elegir un emoji"), cfg.general.close_on_select,
                         lambda on: self._set(lambda: setattr(cfg.general, "close_on_select", on)),
                         _("Desactivado: sigue abierta para elegir varios seguidos."))
        sep = QFrame()
        sep.setObjectName("separator")
        lay.addWidget(sep)
        self._switch_row(lay, _("Abrir Emojify al iniciar sesión"), cfg.system.autostart,
                         lambda on: self._set(lambda: setattr(cfg.system, "autostart", on)))
        if hasattr(self.app.inserter.keyboard, "ensure"):
            sep = QFrame()
            sep.setObjectName("separator")
            lay.addWidget(sep)
            lay.addLayout(self._permission_row())
        return card

    def _permission_row(self) -> QHBoxLayout:
        """RemoteDesktop portal (GNOME): asks the system for keyboard access, which it remembers."""
        row = QHBoxLayout()
        texts = QVBoxLayout()
        texts.setSpacing(1)
        title = QLabel(_("Pegar solo"))
        texts.addWidget(title)
        self._perm_note = QLabel()
        self._perm_note.setObjectName("muted")
        self._perm_note.setWordWrap(True)
        texts.addWidget(self._perm_note)
        row.addLayout(texts, 1)
        self._perm_button = QPushButton(_("Permitir…"))
        self._perm_button.setAccessibleName(_("Permitir que Emojify use el teclado"))
        self._perm_button.clicked.connect(self._ask_permission)
        row.addWidget(self._perm_button, 0, Qt.AlignmentFlag.AlignVCenter)
        self._refresh_permission()
        return row

    def _ask_permission(self) -> None:
        self.app.inserter.keyboard.ensure()
        self._refresh_permission()

    def _refresh_permission(self) -> None:
        if not hasattr(self, "_perm_note"):
            return
        kb = self.app.inserter.keyboard
        if kb.available():
            note, button = _("Permitido: los emojis se pegan solos."), False
        elif getattr(kb, "_starting", False):
            note, button = _("Responde al diálogo de permiso que abrió el sistema."), False
        else:
            note = _("El sistema te pedirá una vez permiso para que Emojify use el teclado. Sin él, el emoji "
                     "se copia y lo pegas con Ctrl+V.")
            button = True
        self._perm_note.setText(note)
        self._perm_button.setVisible(button)

    def _look_card(self) -> QFrame:
        cfg = self.app.cfg
        card, lay = self._card()
        lay.addWidget(QLabel(_("Tono de piel")))
        tones = QGridLayout()
        tones.setSpacing(4)
        group = QButtonGroup(card)
        font = QFont(self.app.family)
        font.setPixelSize(26)
        for i, name in enumerate(TONE_NAMES):
            b = QPushButton(WAVE + (chr(0x1F3FA + i) if i else ""))  # skin tone modifiers U+1F3FB..U+1F3FF
            b.setObjectName("swatch")
            b.setCheckable(True)
            b.setChecked(i == cfg.general.skin_tone)
            b.setFont(font)
            b.setFixedSize(48, 48)
            b.setToolTip(_(name))
            b.setAccessibleName(_("Tono de piel") + ": " + _(name))
            b.clicked.connect(lambda _c=False, t=i: self._set(lambda: setattr(cfg.general, "skin_tone", t)))
            group.addButton(b)
            tones.addWidget(b, 0, i)
        tones.setColumnStretch(len(TONE_NAMES), 1)
        lay.addLayout(tones)

        lay.addSpacing(4)
        lay.addWidget(QLabel(_("Tema")))
        lay.addWidget(Segmented(THEMES, cfg.window.theme, self._theme, _("Tema")))
        lay.addSpacing(4)
        lay.addWidget(QLabel(_("Tamaño de los emojis")))
        current = min(SIZES, key=lambda s: abs(s[0] - cfg.window.emoji_size))[0]
        lay.addWidget(Segmented(SIZES, current, self._size, _("Tamaño de los emojis")))
        self._preview = QLabel(PREVIEW)
        self._preview.setFixedHeight(54)
        self._preview.setAccessibleName(_("Vista previa"))
        self._preview_size(cfg.window.emoji_size)
        lay.addWidget(self._preview)
        return card

    def _preview_size(self, px: int) -> None:
        font = QFont(self.app.family)
        font.setPixelSize(px)
        self._preview.setFont(font)

    # -- saving -------------------------------------------------------------------------

    def _set(self, change) -> None:
        change()
        self.app.cfg.validate()
        self.app.save_config()

    def _language(self, code: str) -> None:
        self._set(lambda: setattr(self.app.cfg.general, "ui_language", code))
        i18n.set_language(code)  # the app rebuilds its windows on the next turn; this one now
        self.build()

    def _theme(self, value: str) -> None:
        self._set(lambda: setattr(self.app.cfg.window, "theme", value))
        self.build()

    def _size(self, px: int) -> None:
        self._set(lambda: setattr(self.app.cfg.window, "emoji_size", px))
        self._preview_size(px)

    def _more(self) -> None:
        self.close()
        self.app.show_settings()

    # -- window -------------------------------------------------------------------------

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self.apply_blur(self.app.cfg.window.blur)
        if not event.spontaneous():
            fade_in(self, 160)

    def paintEvent(self, event: QPaintEvent) -> None:
        self.paint_card()

    def mousePressEvent(self, event) -> None:
        """The window moves from any empty spot, not only the title bar."""
        handle = self.windowHandle()
        if event.button() == Qt.MouseButton.LeftButton and handle is not None:
            handle.startSystemMove()
            return
        super().mousePressEvent(event)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() == Qt.Key.Key_Escape and not self._edit.isVisible():
            self.close()
            return
        super().keyPressEvent(event)

    def closeEvent(self, event: QCloseEvent) -> None:
        self.app.welcome_closed()
        super().closeEvent(event)
